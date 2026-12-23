from collections.abc import Iterable

from aircraft_tracker.clients.api import APIError, AircraftAPI, OpenSkyAircraftAPI
from aircraft_tracker.config import ROOT, load_environment
from aircraft_tracker.domain.models import Aircraft
from aircraft_tracker.storage.json_storage import AircraftStorage, JsonAircraftStorage, StorageError

DATA_FILE = ROOT / "data" / "aircraft.json"


def top_by_altitude(planes: Iterable[Aircraft], count: int) -> list[Aircraft]:
    """Выбирает самые высоко летящие борта с известной высотой."""
    if count <= 0:
        raise ValueError("Количество самолётов должно быть больше нуля.")
    ranked = [(plane.altitude, plane) for plane in planes if plane.altitude is not None]
    ranked.sort(key=lambda entry: entry[0], reverse=True)
    return [plane for _, plane in ranked[:count]]


def _read_count() -> int:
    """Запрашивает положительное число строк рейтинга."""
    while True:
        try:
            count = int(input("Сколько самолётов показать в топе по высоте? "))
            if count > 0:
                return count
        except ValueError:
            pass
        print("Введите целое число больше нуля.")


def _print_planes(planes: list[Aircraft]) -> None:
    """Печатает характеристики выбранных самолётов."""
    if not planes:
        print("Подходящих самолётов нет.")
    for plane in planes:
        altitude = f"{plane.altitude:.0f} м" if plane.altitude is not None else "нет данных"
        speed = f"{plane.speed:.1f} м/с" if plane.speed is not None else "нет данных"
        callsign = plane.callsign or "нет позывного"
        status = "на земле" if plane.on_ground else "в воздухе"
        print(f"{callsign} ({plane.icao24}) | {plane.origin_country} | "
              f"{status} | высота: {altitude} | скорость: {speed}")


def user_interaction(api: AircraftAPI, storage: AircraftStorage) -> int:
    """Проводит интерактивный поиск и сохраняет результаты в хранилище."""
    print("Источники данных: © OpenStreetMap contributors (Nominatim), OpenSky Network.")
    try:
        country = input("Введите название страны для поиска самолётов: ").strip()
        while not country:
            country = input("Название не может быть пустым. Введите страну: ").strip()
        count = _read_count()
        planes = api.get_aircraft(country)
        storage.add_aircraft(planes)
        print(f"\nПолучено и сохранено записей: {len(planes)}.")
        print(f"\nТоп {count} по высоте в области «{country}»")
        _print_planes(top_by_altitude(planes, count))

        countries = sorted({plane.origin_country for plane in planes})
        if countries:
            print("\nСтраны регистрации в текущей выборке: " + ", ".join(countries))
        registration = input("Введите страну регистрации для фильтрации или нажмите Enter: ").strip()
        if registration:
            current_ids = {plane.icao24 for plane in planes}
            matches = storage.get_aircraft(origin_country=registration)
            _print_planes([plane for plane in matches if plane.icao24 in current_ids])
        return 0
    except (APIError, StorageError) as error:
        print(f"Ошибка: {error}")
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nРабота завершена.")
        return 130


def main() -> int:
    """Загружает настройки внешних сервисов и запускает поиск без PostgreSQL."""
    load_environment()
    return user_interaction(OpenSkyAircraftAPI(), JsonAircraftStorage(DATA_FILE))
