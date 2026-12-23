import math
import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Aircraft:
    """Проверенные характеристики борта с нормализованным позывным и ICAO24."""
    icao24: str
    origin_country: str
    callsign: str | None
    speed: float | None
    altitude: float | None
    on_ground: bool

    def __post_init__(self) -> None:
        """Проверяет значения полей и убирает пробелы из строк."""
        if not isinstance(self.icao24, str) or not re.fullmatch(r"[0-9a-fA-F]{6}", self.icao24):
            raise ValueError("ICAO24 должен содержать шесть шестнадцатеричных символов.")
        if not isinstance(self.origin_country, str) or not self.origin_country.strip():
            raise ValueError("Укажите страну регистрации самолёта.")
        if self.callsign is not None and not isinstance(self.callsign, str):
            raise ValueError("Позывной должен быть строкой или None.")
        if not isinstance(self.on_ground, bool):
            raise ValueError("Признак нахождения на земле должен быть логическим.")
        for label, value in (("Скорость", self.speed), ("Высота", self.altitude)):
            if value is not None and (
                type(value) not in (int, float) or not math.isfinite(value)
            ):
                raise ValueError(f"{label}: ожидается конечное число или None.")
        if self.speed is not None and self.speed < 0:
            raise ValueError("Скорость не может быть отрицательной.")

        object.__setattr__(self, "icao24", self.icao24.lower())
        object.__setattr__(self, "origin_country", self.origin_country.strip())
        object.__setattr__(self, "callsign", (self.callsign or "").strip() or None)

    def compare_speed(self, other: "Aircraft") -> int:
        """Сравнивает скорости двух бортов, считая неизвестную скорость меньшей."""
        return self._compare(self.speed, other.speed)

    def compare_altitude(self, other: "Aircraft") -> int:
        """Сравнивает высоты двух бортов, считая неизвестную высоту меньшей."""
        return self._compare(self.altitude, other.altitude)

    @staticmethod
    def _compare(left: float | None, right: float | None) -> int:
        """Возвращает -1, 0 или 1 в зависимости от порядка значений."""
        left_key = (left is not None, left)
        right_key = (right is not None, right)
        return (left_key > right_key) - (left_key < right_key)
