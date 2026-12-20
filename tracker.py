"""Командная строка для загрузки снимка и просмотра отчётов PostgreSQL."""

import argparse
import os
import sys
from pathlib import Path

import psycopg2

from api import APIError, OpenSkyAircraftAPI
from borders import load_countries
from db_manager import DBManager
from snapshot import collect

CACHE = Path(__file__).resolve().parent / "data" / "borders"


def summary(db: DBManager) -> None:
    """Печатает число самолётов по странам и среднюю скорость по всем бортам."""
    counts = db.get_countries_and_aeroplanes_count()
    if not counts:
        print("Сначала загрузите снимок командой python tracker.py refresh")
        return
    for name, count in counts:
        print(f"{name:<16} {count:>5}")
    print(f"Всего самолётов  {sum(count for _, count in counts):>5}")
    average = db.get_avg_speed()
    print("Средняя скорость", f"{average:.2f} м/с" if average is not None else "неизвестна")


def run(args: argparse.Namespace, db: DBManager) -> None:
    """Выполняет выбранную команду и обращается к API только при обновлении."""
    db.initialize()
    if args.command == "refresh":
        countries = load_countries(CACHE)
        observed_at, planes = collect(OpenSkyAircraftAPI(), countries)
        db.replace_snapshot(countries, observed_at, planes)
        print(f"Снимок OpenSky от {observed_at:%d.%m.%Y %H:%M:%S UTC}")
    if args.command in ("refresh", "summary"):
        summary(db)
        return
    if args.command == "search":
        planes = db.get_aeroplanes_with_keyword(args.keyword)
    elif args.command == "fast":
        planes = db.get_aeroplanes_with_higher_speed()
    else:
        planes = db.get_all_aeroplanes()
    print(f"Найдено самолётов — {len(planes)}")
    for p in planes:
        speed = "—" if p.speed is None else f"{p.speed:.1f} м/с"
        print(f"{p.icao24} | {p.callsign or '—':8} | {p.airspace:12} | {speed:12} | "
              f"{p.latitude:.4f}, {p.longitude:.4f} | {p.origin_country}")


def main() -> int:
    """Разбирает параметры запуска и сообщает о сбоях API и базы данных."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("refresh", help="Загрузить снимок и показать сводку")
    commands.add_parser("summary", help="Показать сводку по сохранённому снимку")
    commands.add_parser("all", help="Вывести все борта")
    commands.add_parser("fast", help="Вывести борта со скоростью выше средней")
    search = commands.add_parser("search", help="Найти борта по части позывного")
    search.add_argument("keyword")
    args = parser.parse_args()
    print("Источники данных — © OpenStreetMap contributors и OpenSky Network")
    try:
        db = DBManager(dbname=os.getenv("PGDATABASE", "aircraft_tracker"))
        run(args, db)
    except (APIError, psycopg2.Error, OSError, ValueError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
