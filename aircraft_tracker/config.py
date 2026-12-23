"""Загрузка настроек приложения из файла .env в корне проекта."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"


def load_environment() -> None:
    """Читает .env, сохраняя приоритет переменных окружения процесса."""
    load_dotenv(dotenv_path=ENV_FILE, override=False, encoding="utf-8-sig", interpolate=False)


def database_config() -> dict[str, str | int]:
    """Загружает и проверяет пять параметров соединения для psycopg2."""
    load_environment()
    required = ("PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD")
    missing = [key for key in required if not os.getenv(key, "").strip()]
    if missing:
        raise ValueError(
            "Создайте .env по образцу .env.example и заполните " + ", ".join(missing)
        )
    port = os.environ["PGPORT"].strip()
    if not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("PGPORT должен быть целым числом от 1 до 65535.")
    return {
        "host": os.environ["PGHOST"].strip(),
        "port": int(port),
        "dbname": os.environ["PGDATABASE"].strip(),
        "user": os.environ["PGUSER"].strip(),
        "password": os.environ["PGPASSWORD"],
    }
