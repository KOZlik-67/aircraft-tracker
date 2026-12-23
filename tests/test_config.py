"""Проверки загрузки .env и передачи настроек в PostgreSQL."""

import os
from unittest.mock import Mock, patch

import pytest

from aircraft_tracker import config
from aircraft_tracker.cli import interactive, tracker

SETTINGS = """PGHOST=db.example.test
PGPORT=55432
PGDATABASE=flights
PGUSER=pilot
PGPASSWORD='test # ${literal}'
OPENSKY_CLIENT_ID=demo
OPENSKY_CLIENT_SECRET=demo-secret
NOMINATIM_URL=https://example.test/search
"""


@pytest.fixture
def env_file(tmp_path, monkeypatch):
    """Изолирует переменные теста от пользовательского файла и окружения."""
    path = tmp_path / ".env"
    monkeypatch.setattr(config, "ENV_FILE", path)
    with patch.dict(os.environ, clear=True):
        yield path


def test_main_passes_all_settings_to_postgres(env_file, monkeypatch, tmp_path):
    """Проверяет вызов psycopg2.connect при запуске из другого каталога."""
    env_file.write_text(SETTINGS, encoding="utf-8-sig")
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.chdir(other)
    monkeypatch.setattr("sys.argv", ["tracker.py", "summary"])
    with patch("aircraft_tracker.storage.db_manager.psycopg2.connect") as connect:
        cursor = connect.return_value.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = []
        assert tracker.main() == 0
        assert connect.called
        for call in connect.call_args_list:
            assert call.kwargs == {
                "host": "db.example.test", "port": 55432, "dbname": "flights",
                "user": "pilot", "password": "test # ${literal}", "connect_timeout": 10,
            }


def test_environment_takes_priority(env_file):
    """Существующие переменные процесса имеют приоритет над .env."""
    env_file.write_text(SETTINGS, encoding="utf-8")
    os.environ["PGPORT"] = "5433"
    assert config.database_config()["port"] == 5433


@pytest.mark.parametrize("port", ["0", "65536", "abc"])
def test_invalid_port(env_file, port):
    """Некорректный порт отклоняется до соединения с сервером."""
    env_file.write_text(SETTINGS.replace("55432", port), encoding="utf-8")
    with pytest.raises(ValueError, match="PGPORT"):
        config.database_config()


def test_template_requires_password(env_file, monkeypatch, capsys):
    """Подсказывает, что заполнить в шаблоне, без попыток подключения."""
    env_file.write_bytes((config.ROOT / ".env.example").read_bytes())
    monkeypatch.setattr("sys.argv", ["tracker.py", "summary"])
    with patch.object(tracker, "DBManager") as manager:
        assert tracker.main() == 1
        manager.assert_not_called()
    assert "PGPASSWORD" in capsys.readouterr().err


def test_interactive_mode_loads_api_settings_without_database(env_file, monkeypatch):
    """Интерактивному режиму достаточно переменных API."""
    env_file.write_text("OPENSKY_CLIENT_ID=demo\nOPENSKY_CLIENT_SECRET=demo-secret\n"
                        "NOMINATIM_URL=https://example.test/search\n", encoding="utf-8")
    monkeypatch.setattr(interactive, "user_interaction", Mock(return_value=0))
    assert interactive.main() == 0
    assert os.environ["OPENSKY_CLIENT_ID"] == "demo"
    assert os.environ["OPENSKY_CLIENT_SECRET"] == "demo-secret"
    assert os.environ["NOMINATIM_URL"] == "https://example.test/search"
