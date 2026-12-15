"""Run with: python main.py"""
from config import connection_settings
from controller import PharmacyController
from model import AppError, PharmacyModel
from view import ConsoleView


def main():
    view = ConsoleView()
    try:
        model = PharmacyModel(connection_settings())
    except AppError as error:
        view.show(str(error))
        return 1
    except (OSError, ValueError, EOFError, KeyboardInterrupt):
        view.show("Не вдалося прочитати налаштування або введення скасовано.")
        return 1
    try:
        PharmacyController(model, view).run()
    finally:
        model.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
