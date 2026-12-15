"""Integration checks and reproducible evidence on a fresh, dedicated test database.

Usage: python verify.py --config PATH
The JSON must contain connection settings for database pharmacy_rgr_test.
It must NOT point to the user's laboratory database.
"""
import argparse
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
import io
import json
from pathlib import Path
import platform

import psycopg
from controller import convert, PharmacyController
from model import AppError, PharmacyModel, ROOT, TABLES
from view import ConsoleView


def verify(settings):
    if settings["dbname"] != "pharmacy_rgr_test":
        raise RuntimeError("Use only a fresh database named pharmacy_rgr_test.")
    model = PharmacyModel(settings)
    evidence = ROOT / "evidence"
    evidence.mkdir(exist_ok=True)
    summary = {"python": platform.python_version(), "psycopg": psycopg.__version__}
    try:
        summary["postgresql"] = model.execute("SELECT version() AS version")[0][0]["version"]
        # Never drop or truncate existing data. A second run on the same schema fails here.
        with model.connection.transaction():
            model.connection.execute((ROOT / "sql/schema.sql").read_text(encoding="utf-8"), prepare=False)

        def capture(name, callback):
            stream = io.StringIO()
            with redirect_stdout(stream):
                callback()
            (evidence / f"{name}.txt").write_text(stream.getvalue(), encoding="utf-8")

        view = ConsoleView()

        def expected_failure(callback, fragment):
            try:
                callback()
            except AppError as error:
                assert fragment in str(error), error
                print(f"Помилка БД: {error}")
            else:
                raise AssertionError("Expected constraint rejection")
            # The connection must remain usable after a failed transaction.
            assert model.execute("SELECT 1 AS ok")[0][0]["ok"] == 1

        def crud():
            print("Фактичний запуск: CRUD / pharmacy_chain")
            print("INSERT: назва = Демонстраційна мережа; місто = Київ")
            result = model.insert("pharmacy_chain", {"chain_name": "Демонстраційна мережа", "headquarters_city": "Київ"})
            view.result(result)
            key = {"chain_id": result[0][0]["chain_id"]}
            print("\nUPDATE: місто = Львів")
            view.result(model.update("pharmacy_chain", key, {"headquarters_city": "Львів"}))
            print("\nDELETE: видалення тієї самої мережі")
            view.result(model.delete("pharmacy_chain", key))
            assert model.delete("pharmacy_chain", key)[2] == 0
        capture("01_crud", crud)

        def errors():
            print("Фактичний запуск: обробка помилок цілісності")
            print("\nDELETE pharmacy_chain, chain_id=1: є дочірні аптеки")
            expected_failure(lambda: model.delete("pharmacy_chain", {"chain_id": 1}), "зовнішнього ключа")
            print("\nINSERT product: category_id=-999, manufacturer_id=1")
            expected_failure(lambda: model.insert("product", {
                "category_id": -999, "manufacturer_id": 1, "product_name": "Некоректний",
                "dosage_form": "таблетки", "prescription_required": False}), "зовнішнього ключа")
            print("\nUPDATE inventory: quantity=-1")
            key = {"pharmacy_id": 1, "product_id": 1, "expiry_date": date(2027, 12, 31)}
            expected_failure(lambda: model.update("inventory", key, {"quantity": -1}), "CHECK")
            print("\nINSERT category: повторення назви Знеболювальні")
            expected_failure(lambda: model.insert("category", {"category_name": "Знеболювальні"}), "унікальним")
            print("\nINSERT manufacturer: country=NULL")
            expected_failure(lambda: model.insert("manufacturer", {
                "manufacturer_name": "NULL demo", "country": None}), "NOT NULL")
            print("\nПісля всіх відхилених транзакцій SELECT працює.")
        capture("02_errors", errors)

        # CRUD coverage for all tables, including editing a composite primary key.
        with model.connection.transaction(force_rollback=True):
            values = {
                "category": {"category_name": "CRUD category", "description": None},
                "manufacturer": {"manufacturer_name": "CRUD manufacturer", "country": "Україна"},
                "pharmacy": {"chain_id": 1, "pharmacy_name": "CRUD pharmacy", "city": "Київ",
                             "street_address": "Тестова 1", "phone": "+380000000099"},
                "product": {"category_id": 1, "manufacturer_id": 1, "product_name": "CRUD product",
                            "dosage_form": "капсули", "prescription_required": True},
                "inventory": {"pharmacy_id": 1, "product_id": 1, "expiry_date": date(2040, 1, 1),
                              "quantity": 10, "retail_price": Decimal("12.50")},
            }
            for table, data in values.items():
                row = model.insert(table, data)[0][0]
                key = {f["name"]: row[f["name"]] for f in model.metadata(table) if f["pk"]}
                changes = dict(data)
                if table == "inventory":
                    changes["expiry_date"] = date(2040, 1, 2)
                updated = model.update(table, key, changes)[0][0]
                key = {name: updated[name] for name in key}
                assert model.delete(table, key)[2] == 1
                assert model.browse(table)[0]
            # Parameters must be treated as literal values, never executable SQL.
            attack = "'; DROP TABLE product; --"
            row = model.insert("category", {"category_name": attack})[0][0]
            assert row["category_name"] == attack
            assert model.search(1, (attack, False))[0] == []
            assert model.browse("product")[0]
            for bad in ("NaN", "Infinity", "-Infinity"):
                try:
                    convert(bad, {"type": "numeric"})
                except ValueError:
                    pass
                else:
                    raise AssertionError("Non-finite number accepted")

        def generate():
            print("Фактичний запуск: SQL-генерація")
            print("Вхідний параметр count = 100000")
            result = model.generate(100000)
            assert result[0][0] == {"products_added": 100000, "inventory_added": 100000}
            summary["generation_ms"] = result[1]
            view.result(result)
            print("\nПеревірка кількості записів:")
            counts = model.execute("""SELECT (SELECT count(*) FROM product) AS products,
                                           (SELECT count(*) FROM inventory) AS inventory""")
            summary["counts"] = counts[0][0]
            view.result(counts)
            print("\nФрагмент згенерованих товарів:")
            view.result(model.execute("""
                SELECT product_id, product_name, category_id, manufacturer_id, prescription_required
                FROM product WHERE product_name LIKE %s ORDER BY product_id LIMIT 5
            """, ("Тестовий товар #%",)))
            print("\nФрагмент залишків:")
            view.result(model.execute("SELECT * FROM inventory ORDER BY product_id DESC LIMIT 5"))
        capture("03_generation", generate)
        model.execute("ANALYZE product")
        model.execute("ANALYZE inventory")

        searches = [
            (1, ("%Тестовий товар%", True)),
            (2, ("Київ", Decimal("100"), Decimal("500"), date(2027, 1, 1), date(2029, 12, 31))),
            (3, ("%", 0, 500, 1000)),
        ]
        summary["searches"] = []
        for number, params in searches:
            def search(number=number, params=params):
                print(f"Фактичний запуск: пошуковий запит {number}")
                print("Параметри:", ", ".join(map(str, params)))
                result = model.search(number, params)
                assert result[0], "Expected nonempty search result"
                view.result(result)
                summary["searches"].append({"number": number, "params": list(map(str, params)),
                                            "ms": result[1], "rows": result[2]})
            capture(f"0{number + 3}_search_{number}", search)

        # Verify repeated generation really adds the requested amount and stays atomic.
        with model.connection.transaction(force_rollback=True):
            assert model.generate(7)[0][0]["products_added"] == 7
            assert model.generate(9)[0][0]["inventory_added"] == 9
        assert model.execute("SELECT count(*) AS n FROM product")[0][0]["n"] == 100005

        # Run the actual interactive controller through a scripted View.
        class ScriptedView(ConsoleView):
            def __init__(self, answers):
                self.answers = iter(answers)

            def ask(self, message):
                answer = next(self.answers)
                print(message + answer)
                return answer
        def console():
            print("Консольний сценарій: помилкове введення, перегляд, пошук і вихід")
            controller = PharmacyController(model, ScriptedView([
                "oops", "1", "1", "1", "6", "%Тестовий товар%", "True", "0"]))
            controller.run()
        capture("07_console", console)
        summary["checks"] = [
            "CRUD for all six tables", "Composite primary key update and delete",
            "FK insert and delete violations", "UNIQUE, NOT NULL, CHECK violations",
            "Connection recovery after rollback", "SQL injection literal handling",
            "100000 products + 100000 inventory rows", "Repeated batch generation",
            "Three searches on large dataset", "Console invalid input and menu",
        ]
        (evidence / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"PASS: {len(summary['checks'])} integration groups. Evidence saved.")
    finally:
        model.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    args = parser.parse_args()
    verify(json.loads(args.config.read_text(encoding="utf-8")))
