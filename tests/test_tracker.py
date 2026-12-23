"""Проверки географии, актуальности выборки, CLI и запросов на PostgreSQL."""

import os
from argparse import Namespace
from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import Mock
from uuid import uuid4

import psycopg2
import pytest
from psycopg2 import sql
from shapely.geometry import Polygon, box, mapping

from aircraft_tracker.cli.tracker import run
from aircraft_tracker.clients.api import APIError, BoundingBox
from aircraft_tracker.clients.borders import COUNTRIES, Country, load_countries, parse_country
from aircraft_tracker.config import load_environment
from aircraft_tracker.domain.snapshot import collect, locate_aircraft
from aircraft_tracker.storage.db_manager import DBManager

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
WEST = Country("aa", "Alpha", BoundingBox(0, 5, 0, 5),
               Polygon([(0, 0), (5, 0), (0, 5)]))
EAST = Country("bb", "Beta", BoundingBox(0, 5, 4, 9), box(4, 0, 9, 5))


def state(icao="abc123", callsign=" ACA123 ", speed=200, lon=1, lat=2):
    """Формирует тестовый вектор в порядке полей OpenSky."""
    return [icao, callsign, "Canada", 100, 101, lon, lat, 9000, False, speed,
            250, -3, None, 9100, "0042", False, 0, 4]


def test_borders_cached_and_rate_limited(tmp_path, monkeypatch):
    """Десять уникальных границ кэшируются и не запрашиваются повторно."""
    item = {"boundingbox": [0, 5, 4, 9], "geojson": mapping(EAST.border)}
    request = Mock(return_value=[item])
    sleep = Mock()
    monkeypatch.setattr("aircraft_tracker.clients.borders.request_json", request)
    monkeypatch.setattr("aircraft_tracker.clients.borders.time.sleep", sleep)
    first = load_countries(tmp_path)
    assert first == load_countries(tmp_path)
    assert len({c.code for c in first}) == len(COUNTRIES) == 10
    assert request.call_count == sleep.call_count == 10
    assert all(call.args[0] >= 1 for call in sleep.call_args_list)
    assert {call.kwargs["params"]["countrycodes"] for call in request.call_args_list} == set(COUNTRIES)
    with pytest.raises(APIError):
        parse_country("aa", "Alpha", [])


def test_one_snapshot_uses_borders_and_skips_ground():
    """Проверяет порядок координат, соседнюю страну, пропуски и дубли."""
    ground = state("000001")
    ground[8] = True
    latest = state(speed=240)
    latest[4] = 105
    states = [state(), ground, state("000002", lon=None), state("000003", lon=4.5, lat=4),
              state("000004", lon=3, lat=4), latest]
    api = Mock()
    api.get_snapshot.return_value = {"time": int(NOW.timestamp()), "states": states}
    stamp, rows = collect(api, [WEST, EAST])
    api.get_snapshot.assert_called_once_with(BoundingBox(0, 5, 0, 9))
    assert stamp == NOW
    assert [(r.plane.icao24, r.country_code) for r in rows] == [("abc123", "aa"), ("000003", "bb")]
    assert rows[0].plane.speed == 240
    assert rows[0].squawk == "0042"
    assert locate_aircraft([state()[:-1]], [WEST])[0].category is None


@pytest.mark.parametrize("states", [[[]], [state(lat=95)], [state(lon="1")]])
def test_invalid_snapshot(states):
    """Ошибочный ответ не должен заменять сохранённый снимок."""
    with pytest.raises(APIError):
        locate_aircraft(states, [WEST])


def test_cli_refresh_then_read(monkeypatch, capsys):
    """Отчёты используют сохранённые результаты, а обновление обращается к API."""
    db = Mock(spec=DBManager)
    db.get_countries_and_aeroplanes_count.return_value = [("Alpha", 1)]
    db.get_avg_speed.return_value = 200
    monkeypatch.setattr("aircraft_tracker.cli.tracker.load_countries", lambda _: [WEST])
    fetch = Mock(return_value=(NOW, []))
    monkeypatch.setattr("aircraft_tracker.cli.tracker.collect", fetch)
    run(Namespace(command="refresh"), db)
    db.replace_snapshot.assert_called_once_with([WEST], NOW, [])
    run(Namespace(command="summary"), db)
    for command, method in [("all", db.get_all_aeroplanes),
                            ("fast", db.get_aeroplanes_with_higher_speed),
                            ("search", db.get_aeroplanes_with_keyword)]:
        method.return_value = []
        run(Namespace(command=command, keyword="ACA"), db)
        method.assert_called_once()
    fetch.assert_called_once()
    assert "200.00 м/с" in capsys.readouterr().out


@pytest.fixture
def db():
    """Создаёт изолированную схему PostgreSQL только в явно указанной тестовой БД."""
    load_environment()
    dsn = os.getenv("TEST_DATABASE_DSN")
    if not dsn:
        pytest.skip("Для интеграционных тестов задайте TEST_DATABASE_DSN")
    schema = "test_" + uuid4().hex
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        manager = DBManager(dsn, options=f"-c search_path={schema}")
        manager.initialize()
        yield manager
    finally:
        with conn.cursor() as cur:
            cur.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
        conn.close()


def test_db_reports_and_replacement(db):
    """Проверяет все пять отчётов, строгий порог, NULL и повторную загрузку."""
    states = [state("000001", " XACA2 ", 100), state("000002", None, 200),
              state("000003", "ACB", 300), state("000004", "A_C%", None)]
    rows = locate_aircraft(states, [WEST, EAST])
    db.replace_snapshot([WEST, EAST], NOW, rows)
    db.initialize()
    assert db.get_countries_and_aeroplanes_count() == [("Alpha", 4), ("Beta", 0)]
    planes = db.get_all_aeroplanes()
    assert len(planes) == 4
    assert planes[0].observed_at == NOW
    assert (planes[0].airspace, planes[0].origin_country) == ("Alpha", "Canada")
    assert db.get_avg_speed() == 200
    assert db.get_aeroplanes_with_higher_speed() == [planes[2]]
    assert db.get_aeroplanes_with_keyword("aca") == [planes[0]]
    assert db.get_aeroplanes_with_keyword("%") == [planes[3]]
    assert db.get_aeroplanes_with_keyword("_") == [planes[3]]
    assert db.get_aeroplanes_with_keyword("' OR TRUE --") == []
    with pytest.raises(ValueError):
        db.get_aeroplanes_with_keyword(" ")
    db.replace_snapshot([WEST, EAST], NOW, [])
    assert db.get_all_aeroplanes() == []
    assert db.get_avg_speed() is None
    assert db.get_aeroplanes_with_higher_speed() == []


def test_rollback_on_foreign_key_failure(db):
    """Нарушение внешнего ключа откатывает изменения в обеих таблицах."""
    rows = locate_aircraft([state()], [WEST])
    db.replace_snapshot([WEST], NOW, rows)
    with pytest.raises(psycopg2.errors.ForeignKeyViolation):
        db.replace_snapshot([EAST], NOW, [replace(rows[0], country_code="xx")])
    assert db.get_countries_and_aeroplanes_count() == [("Alpha", 1)]
    assert db.get_all_aeroplanes()[0].callsign == "ACA123"
