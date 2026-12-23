import os
from abc import ABC, abstractmethod
from typing import NamedTuple

import requests

from aircraft_tracker.domain.models import Aircraft


class APIError(RuntimeError):
    """Ошибка обращения к внешнему API или разбора его ответа."""
    pass


class BoundingBox(NamedTuple):
    """Крайние широты и долготы области в градусах WGS84."""
    south: float
    north: float
    west: float
    east: float

    @classmethod
    def from_result(cls, item: dict) -> "BoundingBox":
        """Проверяет координаты прямоугольника из результата поиска."""
        try:
            if not isinstance(item, dict):
                raise TypeError("Ожидается объект.")
            bounds = cls(*map(float, item["boundingbox"]))
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            raise APIError("Nominatim: не удалось прочитать координаты страны.") from error
        if not (-90 <= bounds.south < bounds.north <= 90 and
                -180 <= bounds.west < bounds.east <= 180):
            raise APIError("Nominatim: получены недопустимые границы страны.")
        return bounds


class AircraftAPI(ABC):
    """Интерфейс получения границ и самолётов по названию страны."""
    @abstractmethod
    def get_country_bounds(self, country: str) -> BoundingBox:
        """Возвращает ограничивающий прямоугольник указанной страны."""
        ...

    @abstractmethod
    def get_aircraft(self, country: str) -> list[Aircraft]:
        """Возвращает список бортов в прямоугольнике выбранной страны."""
        ...


def request_json(service: str, method: str, url: str, **kwargs):
    """Выполняет HTTP-запрос и преобразует ошибки сервиса в APIError."""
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


class OpenSkyAircraftAPI(AircraftAPI):
    """Получает границы из Nominatim и состояния бортов из OpenSky."""
    STATES_URL = "https://opensky-network.org/api/states/all"
    TOKEN_URL = (
        "https://auth.opensky-network.org/auth/realms/opensky-network"
        "/protocol/openid-connect/token"
    )

    def get_country_bounds(self, country: str) -> BoundingBox:
        """Возвращает ограничивающий прямоугольник указанной страны."""
        country = country.strip()
        if not country:
            raise ValueError("Введите название страны.")
        results = request_json(
            "Nominatim",
            "GET",
            os.getenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search"),
            params={"country": country, "format": "jsonv2", "limit": 1},
            headers={"User-Agent": "AircraftTracker-CourseProject/1.0"},
        )
        if results == []:
            raise APIError(f"Nominatim: страна «{country}» не найдена.")
        if not isinstance(results, list):
            raise APIError("Nominatim: ожидается список стран.")
        return BoundingBox.from_result(results[0])

    def _authorization(self) -> dict[str, str]:
        """Формирует заголовок авторизации, если настроен OAuth."""
        client_id = os.getenv("OPENSKY_CLIENT_ID")
        client_secret = os.getenv("OPENSKY_CLIENT_SECRET")
        if not client_id and not client_secret:
            return {}
        if not client_id or not client_secret:
            raise APIError("OpenSky: задайте обе переменные для OAuth или уберите обе.")
        data = request_json(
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
        """Возвращает список бортов в прямоугольнике выбранной страны."""
        bounds = self.get_country_bounds(country)
        return [parse_aircraft(state) for state in self.get_snapshot(bounds)["states"]]

    def get_snapshot(self, bounds: BoundingBox) -> dict:
        """Получает один снимок OpenSky в общем прямоугольнике наблюдения."""
        payload = request_json(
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
            payload["states"] = []
            return payload
        if not isinstance(states, list):
            raise APIError("OpenSky: поле states должно содержать список.")

        return payload


def parse_aircraft(state: list) -> Aircraft:
    """Извлекает основные характеристики из позиционного массива OpenSky."""
    try:
        if not isinstance(state, list):
            raise TypeError("Ожидается вектор состояния.")
        return Aircraft(
            icao24=state[0], callsign=state[1], origin_country=state[2],
            altitude=state[7], on_ground=state[8], speed=state[9],
        )
    except (IndexError, TypeError, ValueError, OverflowError) as error:
        raise APIError("OpenSky: получена некорректная запись о самолёте.") from error
