# Самолёты в воздушном пространстве 10 стран

Курсовая работа по Python и PostgreSQL. Программа загружает текущий снимок OpenSky,
отбирает находящиеся в воздухе борта и строит пять отчётов по данным из базы.

В выборку входят Австрия, Бельгия, Венгрия, Германия, Польша, Словакия, Словения,
Хорватия, Чехия и Швейцария. Список задан в [`borders.py`](aircraft_tracker/clients/borders.py).

## Быстрый старт

Нужны Python 3.10+, запущенный PostgreSQL и интернет для загрузки снимка.
Команды для PowerShell выполняются из корня проекта.

1. Установите зависимости и создайте `.env` из шаблона. Если файл уже есть, команда сохранит его.

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   ```

2. Откройте `.env` и заполните все пять параметров PostgreSQL.

   | Переменная | Что указать |
   | --- | --- |
   | `PGHOST` | Адрес сервера, например `localhost` |
   | `PGPORT` | Порт сервера, обычно `5432` |
   | `PGDATABASE` | Имя отдельной базы проекта, например `aircraft_tracker` |
   | `PGUSER` | Роль PostgreSQL с правом создавать таблицы в этой базе |
   | `PGPASSWORD` | Пароль этой роли. Если есть пробелы или символ `#`, заключите значение в одинарные кавычки |

   Модуль `aircraft_tracker/config.py` читает `.env` через `python-dotenv` по пути
   от корня проекта. Уже заданные переменные процесса имеют приоритет. Git игнорирует
   `.env`. Публикуйте только шаблон `.env.example` без паролей и токенов.

3. Один раз создайте базу в pgAdmin или утилитой `createdb` с параметрами своего
   сервера. Пример для значений из шаблона приведён ниже. Утилита сама запросит
   пароль, файл `.env` она не читает.

   ```powershell
   createdb -h localhost -p 5432 -U postgres -W aircraft_tracker
   ```

4. Проверьте подключение командой `summary`, затем загрузите первый снимок.

   ```powershell
   .\.venv\Scripts\python.exe tracker.py summary
   .\.venv\Scripts\python.exe tracker.py refresh
   ```

При первом запуске программа создаёт таблицы по
[`schema.sql`](aircraft_tracker/storage/schema.sql). До первой загрузки сводка
предложит запустить `refresh`. Каждое обновление заменяет содержимое обеих таблиц.

## Структура проекта

| Пакет | Назначение |
| --- | --- |
| [`aircraft_tracker/clients`](aircraft_tracker/clients) | Запросы к OpenSky и Nominatim, кэширование границ |
| [`aircraft_tracker/domain`](aircraft_tracker/domain) | Модель самолёта, проверка координат и формирование снимка |
| [`aircraft_tracker/storage`](aircraft_tracker/storage) | Схема PostgreSQL, `DBManager` и хранение JSON |
| [`aircraft_tracker/cli`](aircraft_tracker/cli) | Консольные команды и интерактивный режим |

В корне остались два скрипта запуска. `tracker.py` работает с PostgreSQL,
`main.py` запускает дополнительный режим с JSON.

## Отчёты

Повторное обращение к API нужно только для `refresh`. Остальные команды
читают последний сохранённый снимок. Примеры для активного виртуального окружения
или терминала PyCharm с выбранным интерпретатором проекта.

| Команда | Метод класса `DBManager` | Результат |
| --- | --- | --- |
| `python tracker.py summary` | `get_countries_and_aeroplanes_count()` | Число бортов по каждой стране, включая нули |
| `python tracker.py summary` | `get_avg_speed()` | Средняя путевая скорость в м/с по известным значениям |
| `python tracker.py all` | `get_all_aeroplanes()` | Все борта текущего снимка |
| `python tracker.py fast` | `get_aeroplanes_with_higher_speed()` | Только борта со скоростью строго выше средней |
| `python tracker.py search ACA` | `get_aeroplanes_with_keyword("ACA")` | Позывные с подстрокой ACA без учёта регистра |

Методы выборки бортов возвращают все сохранённые поля в именованных кортежах.
В консоли показаны ICAO24, позывной, страна наблюдения, скорость, координаты
и страна регистрации. Если нет ни одной известной скорости, среднее равно `None`.
После загрузки снимка можно выполнить поиск из Python.

```python
from aircraft_tracker.config import database_config
from aircraft_tracker.storage.db_manager import DBManager

db = DBManager(**database_config())
for plane in db.get_aeroplanes_with_keyword("ACA"):
    print(plane.callsign, plane.airspace, plane.speed, plane.observed_at)
```

## Как устроена загрузка

1. `borders.py` запрашивает у Nominatim прямоугольники и контуры стран в GeoJSON.
   Запросы выполняются последовательно с паузой 1,1 секунды. При повторном запуске
   границы берутся из `data/borders/`. Для обновления границы удалите её файл из кэша.
2. `api.py` через `requests` получает один снимок для общей области. `snapshot.py`
   исключает записи на земле и без координат. Shapely проверяет попадание точки
   в полигон страны. На общей границе учитывается первая страна в списке.
   Контуры упрощены с допуском 0,0001 градуса. Результат зависит от покрытия OpenSky
   и служит для учебного анализа.
3. `db_manager.py` использует `psycopg2` из пакета `psycopg2-binary`.
   В `countries` хранятся код, название, границы прямоугольника и время снимка UTC.
   В `aeroplanes` первичный ключ — ICAO24, внешний ключ `country_code` ссылается
   на `countries.code`. Поле `origin_country` определяется по адресу транспондера.
   Высоты даны в метрах, время последнего контакта и позиции — в секундах Unix.
4. После получения данных обе таблицы обновляются в одной транзакции.
   При ошибке запроса к API или записи в БД предыдущий снимок сохраняется.

## Проверка

Для интеграционных тестов создайте отдельную базу `aircraft_tracker_test` и
раскомментируйте в `.env` строку `TEST_DATABASE_DSN=dbname=aircraft_tracker_test`.
Остальные параметры подключения берутся из тех же переменных `PG*`.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Тесты подставляют ответы API. Интеграционные проверки создают и удаляют собственные
схемы в тестовой базе. Пользователю нужно право создавать схемы. Без переменной
`TEST_DATABASE_DSN` две проверки PostgreSQL пропускаются.

## Дополнительный режим с JSON

Сохранён предыдущий интерактивный режим для одной страны. Запустите
`python main.py`, введите, например, `Spain`, укажите размер рейтинга по высоте
и при желании страну регистрации. Этот режим сохраняет записи в `data/aircraft.json`
и работает с прямоугольной областью, которая может включать соседние страны.
В PostgreSQL он ничего не записывает.

OpenSky можно использовать без входа. Для OAuth можно задать переменные окружения `OPENSKY_CLIENT_ID` и `OPENSKY_CLIENT_SECRET` в файле `.env` в корне проекта.

## Источники

- Границы стран — © OpenStreetMap contributors. Программа обращается к Nominatim по запросу пользователя. При использовании публичного сервера соблюдайте предел в один запрос в секунду. Другой сервер можно указать в переменной `NOMINATIM_URL`. [Документация Nominatim](https://nominatim.org/release-docs/latest/api/Search/) · [Правила использования](https://operations.osmfoundation.org/policies/nominatim/) · [Атрибуция OpenStreetMap](https://www.openstreetmap.org/copyright)
- Сведения о самолётах — OpenSky Network. [Документация OpenSky REST API](https://openskynetwork.github.io/opensky-api/rest.html)
