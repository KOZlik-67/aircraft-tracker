"""Привязка бортов к странам по координатам одного снимка OpenSky."""

from dataclasses import dataclass
from datetime import datetime, timezone

from shapely import intersects_xy

from aircraft_tracker.clients.api import APIError, BoundingBox, OpenSkyAircraftAPI, parse_aircraft
from aircraft_tracker.clients.borders import Country
from aircraft_tracker.domain.models import Aircraft


@dataclass(frozen=True)
class Observation:
    """Самолёт в воздушном пространстве страны и его данные из OpenSky."""

    country_code: str
    plane: Aircraft
    longitude: float
    latitude: float
    time_position: int | None
    last_contact: int
    true_track: float | None
    vertical_rate: float | None
    sensors: list[int] | None
    geo_altitude: float | None
    squawk: str | None
    spi: bool
    position_source: int
    category: int | None


def locate_aircraft(states: list, countries: list[Country]) -> list[Observation]:
    """Отбирает борта в воздухе, учитывая каждый ICAO24 только один раз."""
    found = {}
    for state in states:
        if not isinstance(state, list) or len(state) < 17:
            raise APIError("OpenSky: неполный вектор состояния.")
        lon, lat = state[5:7]
        if state[8] is True or lon is None or lat is None:
            continue
        if not (type(lon) in (float, int) and -180 <= lon <= 180 and
                type(lat) in (float, int) and -90 <= lat <= 90):
            raise APIError("OpenSky: неверные координаты борта.")
        for country in countries:
            if intersects_xy(country.border, lon, lat):
                plane = parse_aircraft(state)
                observation = Observation(
                    country.code, plane, lon, lat, state[3], state[4],
                    *state[10:17], state[17] if len(state) > 17 else None,
                )
                previous = found.get(plane.icao24)
                if previous is None or previous.last_contact < observation.last_contact:
                    found[plane.icao24] = observation
                break
    return list(found.values())


def collect(api: OpenSkyAircraftAPI, countries: list[Country]) -> tuple[datetime, list[Observation]]:
    """Запрашивает общую область один раз, чтобы у всех стран было одно время наблюдения."""
    bounds = BoundingBox(
        min(c.bounds.south for c in countries), max(c.bounds.north for c in countries),
        min(c.bounds.west for c in countries), max(c.bounds.east for c in countries),
    )
    payload = api.get_snapshot(bounds)
    if type(payload.get("time")) is not int:
        raise APIError("OpenSky: отсутствует время снимка.")
    observed_at = datetime.fromtimestamp(payload["time"], tz=timezone.utc)
    return observed_at, locate_aircraft(payload["states"], countries)
