"""Запись текущего снимка и аналитические запросы PostgreSQL."""

from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

import psycopg2
from psycopg2.extras import NamedTupleCursor, execute_values

from aircraft_tracker.clients.borders import Country
from aircraft_tracker.domain.snapshot import Observation

SCHEMA_FILE = Path(__file__).with_name("schema.sql")
PLANES = """
    SELECT a.*, c.name AS airspace, c.observed_at
    FROM aeroplanes AS a JOIN countries AS c ON c.code = a.country_code
"""


class DBManager:
    """Работает с отдельной базой проекта через короткие транзакции psycopg2."""

    def __init__(self, dsn: str = "", **kwargs):
        """Принимает DSN, параметры psycopg2 или настройки PG* из окружения."""
        self.dsn = dsn
        self.options = {"connect_timeout": 10, **kwargs}

    @contextmanager
    def _cursor(self):
        """Фиксирует успешную операцию, при ошибке откатывает её и закрывает соединение."""
        with closing(psycopg2.connect(self.dsn, **self.options)) as conn:
            with conn, conn.cursor(cursor_factory=NamedTupleCursor) as cursor:
                yield cursor

    def initialize(self) -> None:
        """Создаёт недостающие таблицы и индекс, сохраняя загруженные данные."""
        with self._cursor() as cur:
            cur.execute(SCHEMA_FILE.read_text(encoding="utf-8"))

    def replace_snapshot(self, countries: list[Country], observed_at: datetime,
                         observations: list[Observation]) -> None:
        """Заменяет обе таблицы в одной транзакции после успешного получения данных."""
        if not countries:
            raise ValueError("Список стран пуст.")
        with self._cursor() as cur:
            cur.execute("LOCK TABLE countries, aeroplanes IN SHARE ROW EXCLUSIVE MODE")
            cur.execute("DELETE FROM aeroplanes")
            cur.execute("DELETE FROM countries")
            execute_values(cur, """
                INSERT INTO countries (code, name, south, north, west, east, observed_at)
                VALUES %s
            """, [(c.code, c.name, *c.bounds, observed_at) for c in countries])
            rows = []
            for item in observations:
                p = item.plane
                rows.append((
                    p.icao24, item.country_code, p.callsign, p.origin_country,
                    item.longitude, item.latitude, p.speed, p.altitude, p.on_ground,
                    item.time_position, item.last_contact, item.true_track, item.vertical_rate,
                    item.sensors, item.geo_altitude, item.squawk, item.spi,
                    item.position_source, item.category,
                ))
            execute_values(cur, """
                INSERT INTO aeroplanes (
                    icao24, country_code, callsign, origin_country, longitude, latitude,
                    speed, baro_altitude, on_ground, time_position, last_contact, true_track,
                    vertical_rate, sensors, geo_altitude, squawk, spi, position_source, category
                ) VALUES %s
            """, rows)

    def _query(self, sql: str, params: tuple = ()) -> list:
        """Выполняет параметризованный SELECT и возвращает именованные кортежи."""
        with self._cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()

    def get_countries_and_aeroplanes_count(self) -> list:
        """Возвращает пары (страна, число бортов), включая страны без самолётов."""
        return self._query("""
            SELECT c.name, COUNT(a.icao24) AS total
            FROM countries AS c LEFT JOIN aeroplanes AS a ON a.country_code = c.code
            GROUP BY c.code, c.name ORDER BY c.name
        """)

    def get_all_aeroplanes(self) -> list:
        """Возвращает все сведения о бортах вместе со страной и временем наблюдения."""
        return self._query(PLANES + " ORDER BY a.icao24")

    def get_avg_speed(self) -> float | None:
        """Вычисляет среднюю скорость в м/с или None, если все скорости неизвестны."""
        return self._query("SELECT AVG(speed) AS average FROM aeroplanes")[0].average

    def get_aeroplanes_with_higher_speed(self) -> list:
        """Отбирает самолёты со скоростью строго выше общей средней."""
        return self._query(PLANES + """
            WHERE a.speed > (SELECT AVG(speed) FROM aeroplanes)
            ORDER BY a.speed DESC, a.icao24
        """)

    def get_aeroplanes_with_keyword(self, keyword: str) -> list:
        """Ищет буквальную подстроку в позывном без учёта регистра."""
        keyword = keyword.strip()
        if not keyword:
            raise ValueError("Введите непустую часть позывного.")
        return self._query(PLANES + """
            WHERE strpos(upper(a.callsign), upper(%s)) > 0
            ORDER BY a.icao24
        """, (keyword,))
