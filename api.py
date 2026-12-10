import os
from abc import ABC, abstractmethod
from typing import NamedTuple

import requests

from models import Aircraft


class APIError(RuntimeError):
    pass


class BoundingBox(NamedTuple):
    south: float
    north: float
    west: float
    east: float


class AircraftAPI(ABC):
    @abstractmethod
    def get_country_bounds(self, country: str) -> BoundingBox:
        ...

    @abstractmethod
    def get_aircraft(self, country: str) -> list[Aircraft]:
        ...


class OpenSkyAircraftAPI(AircraftAPI):
    STATES_URL = "https://opensky-network.org/api/states/all"
    TOKEN_URL = (
        "https://auth.opensky-network.org/auth/realms/opensky-network"
        "/protocol/openid-connect/token"
    )

    def _request_json(self, service: str, method: str, url: str, **kwargs):
        try:
            response = requests.request(method, url, timeout=20, **kwargs)
            response.raise_for_status()
            return response.json()
        except requests.HTTPError as error:
            status = error.response.status_code
            messages = {
                401: "проверьте учётные данные API",
                403: "сервер отказал в доступе",
                429: "исчерпан лимит запросов, попробуйте позже",
            }
            detail = messages.get(status, "сервер не выполнил запрос")
            raise APIError(f"{service}: HTTP {status}, {detail}.") from error
        except requests.exceptions.JSONDecodeError as error:
            raise APIError(f"{service}: ответ не содержит корректный JSON.") from error
        except requests.RequestException as error:
            raise APIError(f"{service}: не удалось связаться с сервером.") from error

    def get_country_bounds(self, country: str) -> BoundingBox:
        country = country.strip()
        if not country:
            raise ValueError("Введите название страны.")
        results = self._request_json(
            "Nominatim",
            "GET",
            os.getenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search"),
            params={"country": country, "format": "jsonv2", "limit": 1},
            headers={"User-Agent": "AircraftTracker-CourseProject/1.0"},
        )
        if results == []:
            raise APIError(f"Nominatim: страна «{country}» не найдена.")
        try:
            if not isinstance(results, list):
                raise TypeError("Ожидается список результатов.")
            bounds = BoundingBox(*map(float, results[0]["boundingbox"]))
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            raise APIError("Nominatim: не удалось прочитать координаты страны.") from error
        if not (-90 <= bounds.south < bounds.north <= 90 and
                -180 <= bounds.west < bounds.east <= 180):
            raise APIError("Nominatim: получены недопустимые границы страны.")
        return bounds

    def _authorization(self) -> dict[str, str]:
        client_id = os.getenv("OPENSKY_CLIENT_ID")
        client_secret = os.getenv("OPENSKY_CLIENT_SECRET")
        if not client_id and not client_secret:
            return {}
        if not client_id or not client_secret:
            raise APIError("OpenSky: задайте обе переменные для OAuth или уберите обе.")
        data = self._request_json(
            "OpenSky OAuth",
            "POST",
            self.TOKEN_URL,
            data={"grant_type": "client_credentials", "client_id": client_id,
                  "client_secret": client_secret},
        )
        token = data.get("access_token") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            raise APIError("OpenSky: сервер не вернул токен доступа.")
        return {"Authorization": f"Bearer {token}"}

    def get_aircraft(self, country: str) -> list[Aircraft]:
        bounds = self.get_country_bounds(country)
        payload = self._request_json(
            "OpenSky",
            "GET",
            self.STATES_URL,
            params={"lamin": bounds.south, "lamax": bounds.north,
                    "lomin": bounds.west, "lomax": bounds.east},
            headers=self._authorization(),
        )
        if not isinstance(payload, dict) or "states" not in payload:
            raise APIError("OpenSky: в ответе отсутствует поле states.")
        states = payload["states"]
        if states is None:
            return []
        if not isinstance(states, list):
            raise APIError("OpenSky: поле states должно содержать список.")

        aircraft = []
        for state in states:
            try:
                if not isinstance(state, list):
                    raise TypeError("Ожидается вектор состояния.")
                aircraft.append(Aircraft(
                    icao24=state[0], callsign=state[1], origin_country=state[2],
                    altitude=state[7], on_ground=state[8], speed=state[9],
                ))
            except (IndexError, TypeError, ValueError, OverflowError) as error:
                raise APIError("OpenSky: получена некорректная запись о самолёте.") from error
        return aircraft
