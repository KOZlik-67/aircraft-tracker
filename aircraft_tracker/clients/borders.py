"""Загрузка и локальное кэширование границ стран из Nominatim."""

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from shapely import prepare
from shapely.errors import GEOSException
from shapely.geometry import MultiPolygon, Polygon, shape

from aircraft_tracker.clients.api import APIError, BoundingBox, request_json

COUNTRIES = {
    "at": "Австрия", "be": "Бельгия", "de": "Германия", "hu": "Венгрия",
    "pl": "Польша", "sk": "Словакия", "si": "Словения", "hr": "Хорватия",
    "cz": "Чехия", "ch": "Швейцария",
}


@dataclass(frozen=True)
class Country:
    """Страна с кодом ISO 3166-1, координатами и границей из OpenStreetMap."""

    code: str
    name: str
    bounds: BoundingBox
    border: Polygon | MultiPolygon


def parse_country(code: str, name: str, results: list) -> Country:
    """Проверяет, что Nominatim вернул корректный полигон и координаты."""
    try:
        item = results[0]
        bounds = BoundingBox.from_result(item)
        border = shape(item["geojson"])
        if not isinstance(border, (Polygon, MultiPolygon)) or border.is_empty or not border.is_valid:
            raise ValueError("Ожидается непустая граница страны.")
        prepare(border)
        return Country(code, name, bounds, border)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, GEOSException) as error:
        raise APIError(f"Nominatim: не удалось прочитать границу страны «{name}».") from error


def load_countries(cache: Path) -> list[Country]:
    """Загружает недостающие границы последовательно, соблюдая лимит Nominatim."""
    cache.mkdir(exist_ok=True, parents=True)
    countries = []
    url = os.getenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")
    for code, name in COUNTRIES.items():
        path = cache / f"{code}.json"
        if path.exists():
            results = json.loads(path.read_text(encoding="utf-8"))
            country = parse_country(code, name, results)
        else:
            time.sleep(1.1)
            results = request_json(
                "Nominatim", "GET", url,
                params={"country": name, "countrycodes": code, "format": "jsonv2",
                        "featureType": "country", "polygon_geojson": 1,
                        "polygon_threshold": 0.0001, "limit": 1},
                headers={"User-Agent": "AircraftTracker/2.0 (+https://github.com/KOZlik-67/aircraft-tracker)"},
            )
            country = parse_country(code, name, results)
            path.write_text(json.dumps(results), encoding="utf-8")
        countries.append(country)
    return countries
