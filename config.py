"""Connection parameters; passwords are entered locally, never committed."""
import json
import os
from getpass import getpass
from pathlib import Path


def connection_settings():
    path = Path(__file__).with_name("config.local.json")
    settings = {"host": "localhost", "port": 5432,
                "dbname": "pharmacy_network", "user": "postgres"}
    if path.exists():
        settings.update(json.loads(path.read_text(encoding="utf-8")))
    for field, env in (("host", "PGHOST"), ("port", "PGPORT"),
                       ("dbname", "PGDATABASE"), ("user", "PGUSER")):
        if env in os.environ:
            settings[field] = os.environ[env]
    settings["connect_timeout"] = 5
    settings["password"] = os.environ.get("PGPASSWORD")
    if settings["password"] is None:
        settings["password"] = getpass("Пароль PostgreSQL (не відображається): ")
    return settings
