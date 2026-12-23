import json
import os
from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile

from aircraft_tracker.domain.models import Aircraft


class StorageError(RuntimeError):
    """Ошибка чтения или записи локального хранилища."""
    pass


class AircraftStorage(ABC):
    """Интерфейс сохранения бортов для режима поиска по одной стране."""
    @abstractmethod
    def add_aircraft(self, aircraft: Iterable[Aircraft]) -> None:
        """Добавляет борта и обновляет существующие записи по ICAO24."""
        ...

    @abstractmethod
    def get_aircraft(self, *, origin_country: str | None = None) -> list[Aircraft]:
        """Читает борта с необязательным фильтром по стране регистрации."""
        ...

    @abstractmethod
    def delete_aircraft(self, icao24: str) -> bool:
        """Удаляет запись по ICAO24 и сообщает, была ли она найдена."""
        ...


class JsonAircraftStorage(AircraftStorage):
    """Хранит сведения о самолётах в локальном JSON-файле."""
    def __init__(self, path: Path) -> None:
        """Запоминает путь к файлу данных."""
        self._path = path

    def _read(self) -> dict[str, Aircraft]:
        """Читает данные и индексирует их по ICAO24."""
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                raise ValueError("В JSON ожидается список самолётов.")
            aircraft = [Aircraft(**item) for item in data]
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, TypeError, OverflowError) as error:
            raise StorageError(f"Не удалось прочитать {self._path}: {error}") from error
        return {plane.icao24: plane for plane in aircraft}

    def _write(self, records: dict[str, Aircraft]) -> None:
        """Записывает результат через временный файл."""
        temporary_path = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self._path.parent, delete=False
            ) as temporary:
                temporary_path = Path(temporary.name)
                json.dump([asdict(plane) for plane in records.values()], temporary,
                          ensure_ascii=False, indent=2, allow_nan=False)
                temporary.write("\n")
            os.replace(temporary_path, self._path)
        except OSError as error:
            raise StorageError(f"Не удалось записать {self._path}: {error}") from error
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def add_aircraft(self, aircraft: Iterable[Aircraft]) -> None:
        """Добавляет борта и обновляет существующие записи по ICAO24."""
        records = self._read()
        records.update((plane.icao24, plane) for plane in aircraft)
        self._write(records)

    def get_aircraft(self, *, origin_country: str | None = None) -> list[Aircraft]:
        """Читает борта с необязательным фильтром по стране регистрации."""
        planes = list(self._read().values())
        if origin_country is None:
            return planes
        country = origin_country.strip().casefold()
        return [plane for plane in planes if plane.origin_country.casefold() == country]

    def delete_aircraft(self, icao24: str) -> bool:
        """Удаляет запись по ICAO24 и сообщает, была ли она найдена."""
        records = self._read()
        if records.pop(icao24.strip().lower(), None) is None:
            return False
        self._write(records)
        return True
