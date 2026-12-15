"""Model: PostgreSQL transactions, safe identifiers, CRUD, SQL generation and search."""
from pathlib import Path
from time import perf_counter

import psycopg
from psycopg import sql
from psycopg.rows import dict_row


TABLES = ("pharmacy_chain", "pharmacy", "category", "manufacturer", "product", "inventory")
ROOT = Path(__file__).resolve().parent


class AppError(Exception):
    """A message safe to display to the user."""


def friendly_error(error):
    code = error.sqlstate or ""
    messages = {
        "23503": "Порушення зовнішнього ключа: батьківського запису немає або на запис посилаються інші таблиці.",
        "23505": "Запис із таким унікальним значенням або первинним ключем уже існує.",
        "23502": "Обов’язкове поле не може бути порожнім (NOT NULL).",
        "23514": "Значення порушує CHECK: кількість і ціна не можуть бути від’ємними.",
        "22001": "Текст перевищує дозволену довжину.",
        "22003": "Число виходить за дозволені межі типу даних.",
        "22P02": "Неправильний формат значення.",
        "22007": "Неправильний формат дати.",
        "22008": "Некоректна дата.",
        "42501": "Недостатньо прав для цієї операції.",
        "42P01": "Таблицю не знайдено. Перевірте назву БД і виконайте schema.sql.",
        "40001": "Конфлікт одночасних транзакцій. Повторіть операцію.",
        "40P01": "Конфлікт блокувань. Повторіть операцію.",
    }
    return messages.get(code, "Операцію не виконано. Перевірте підключення та структуру БД.")


class PharmacyModel:
    def __init__(self, settings):
        try:
            self.connection = psycopg.connect(**settings, autocommit=True, row_factory=dict_row)
        except psycopg.Error:
            raise AppError("Не вдалося підключитися до PostgreSQL. Перевірте сервер, БД, користувача і пароль.") from None

    def close(self):
        self.connection.close()

    def execute(self, query, params=()):
        start = perf_counter()
        try:
            with self.connection.transaction():
                with self.connection.cursor() as cur:
                    cur.execute(query, params)
                    rows = cur.fetchall() if cur.description else []
                    count = cur.rowcount
            return rows, (perf_counter() - start) * 1000, count
        except psycopg.Error as error:
            raise AppError(friendly_error(error)) from None

    def metadata(self, table):
        if table not in TABLES:
            raise AppError("Невідома таблиця.")
        rows, _, _ = self.execute("""
            SELECT c.column_name AS name, c.data_type AS type,
                   c.is_nullable = 'YES' AS nullable,
                   c.is_identity = 'YES' AS identity,
                   c.column_default AS default_value,
                   c.character_maximum_length AS max_length,
                   EXISTS (
                     SELECT 1 FROM information_schema.table_constraints tc
                     JOIN information_schema.key_column_usage k
                       ON k.constraint_name=tc.constraint_name
                      AND k.constraint_schema=tc.constraint_schema
                      AND k.table_name=tc.table_name
                     WHERE tc.table_schema=c.table_schema AND tc.table_name=c.table_name
                       AND tc.constraint_type='PRIMARY KEY' AND k.column_name=c.column_name
                   ) AS pk
            FROM information_schema.columns c
            WHERE c.table_schema='public' AND c.table_name=%s
            ORDER BY c.ordinal_position
        """, (table,))
        if not rows:
            raise AppError("Таблицю не знайдено. Виконайте schema.sql у потрібній БД.")
        return rows

    def _validated(self, table, values):
        fields = self.metadata(table)
        if not values or not set(values).issubset({f["name"] for f in fields}):
            raise AppError("Порожній набір або невідомі поля.")
        return fields

    def _key(self, table, key):
        fields = self._validated(table, key)
        if set(key) != {f["name"] for f in fields if f["pk"]}:
            raise AppError("Потрібно вказати всі складові первинного ключа.")
        return sql.SQL(" AND ").join(
            sql.SQL("{} = %s").format(sql.Identifier(name)) for name in key
        )

    def browse(self, table, page=1, size=20):
        fields = self.metadata(table)
        if page < 1 or not 1 <= size <= 100:
            raise AppError("Неправильні параметри сторінки.")
        order = sql.SQL(", ").join(sql.Identifier(f["name"]) for f in fields if f["pk"])
        return self.execute(
            sql.SQL("SELECT * FROM public.{} ORDER BY {} LIMIT %s OFFSET %s").format(
                sql.Identifier(table), order), (size, (page - 1) * size))

    def insert(self, table, values):
        self._validated(table, values)
        query = sql.SQL("INSERT INTO public.{} ({}) VALUES ({}) RETURNING *").format(
            sql.Identifier(table),
            sql.SQL(", ").join(map(sql.Identifier, values)),
            sql.SQL(", ").join(sql.Placeholder() for _ in values))
        return self.execute(query, tuple(values.values()))

    def update(self, table, key, values):
        self._validated(table, values)
        condition = self._key(table, key)
        assignments = sql.SQL(", ").join(
            sql.SQL("{} = %s").format(sql.Identifier(name)) for name in values)
        return self.execute(
            sql.SQL("UPDATE public.{} SET {} WHERE {} RETURNING *").format(
                sql.Identifier(table), assignments, condition),
            tuple(values.values()) + tuple(key.values()))

    def delete(self, table, key):
        condition = self._key(table, key)
        return self.execute(
            sql.SQL("DELETE FROM public.{} WHERE {} RETURNING *").format(
                sql.Identifier(table), condition), tuple(key.values()))

    def generate(self, count):
        if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= 1_000_000:
            raise AppError("Кількість має бути цілим числом від 1 до 1 000 000.")
        rows, _, _ = self.execute("""
            SELECT EXISTS(SELECT 1 FROM category) AS categories,
                   EXISTS(SELECT 1 FROM manufacturer) AS manufacturers,
                   EXISTS(SELECT 1 FROM pharmacy) AS pharmacies
        """)
        if not all(rows[0].values()):
            raise AppError("Спочатку додайте хоча б одну категорію, виробника й аптеку.")
        return self.execute((ROOT / "sql/generate.sql").read_text(encoding="utf-8"), (count,))

    def search(self, number, params):
        if number not in (1, 2, 3):
            raise AppError("Невідомий пошуковий запит.")
        query = (ROOT / f"sql/search_{number}.sql").read_text(encoding="utf-8")
        return self.execute(query, params)
