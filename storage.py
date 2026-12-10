import json
import os
from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile

from models import Aircraft


class StorageError(RuntimeError):
    pass


class AircraftStorage(ABC):
    @abstractmethod
    def add_aircraft(self, aircraft: Iterable[Aircraft]) -> None:
        ...

    @abstractmethod
    def get_aircraft(self, *, origin_country: str | None = None) -> list[Aircraft]:
        ...

    @abstractmethod
    def delete_aircraft(self, icao24: str) -> bool:
        ...


class JsonAircraftStorage(AircraftStorage):
    def __init__(self, path: Path) -> None:
        self._path = path

    def _read(self) -> dict[str, Aircraft]:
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
        records = self._read()
        records.update((plane.icao24, plane) for plane in aircraft)
        self._write(records)

    def get_aircraft(self, *, origin_country: str | None = None) -> list[Aircraft]:
        planes = list(self._read().values())
        if origin_country is None:
            return planes
        country = origin_country.strip().casefold()
        return [plane for plane in planes if plane.origin_country.casefold() == country]

    def delete_aircraft(self, icao24: str) -> bool:
        records = self._read()
        if records.pop(icao24.strip().lower(), None) is None:
            return False
        self._write(records)
        return True
