# Самолёты в воздушном пространстве 10 стран

Курсовая работа по Python и PostgreSQL. Программа загружает текущий снимок OpenSky,
отбирает находящиеся в воздухе борта и строит пять отчётов по данным из базы.

В выборку входят Австрия, Бельгия, Венгрия, Германия, Польша, Словакия, Словения,
Хорватия, Чехия и Швейцария. Список задан в `borders.py`.

## Быстрый старт

Нужны Python 3.10+, запущенный PostgreSQL и интернет для загрузки снимка.
Команды ниже рассчитаны на PowerShell из корня проекта.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PGHOST = "localhost"
$env:PGPORT = "5432"
$env:PGUSER = "postgres"
$env:PGDATABASE = "aircraft_tracker"
$env:PGPASSWORD = (Get-Credential -UserName $env:PGUSER -Message "Пароль PostgreSQL").GetNetworkCredential().Password
createdb -U $env:PGUSER aircraft_tracker
.\.venv\Scripts\python.exe tracker.py refresh
```

Команда `createdb` нужна только один раз. Если она недоступна, создайте пустую
базу `aircraft_tracker` в pgAdmin. При необходимости измените параметры подключения
на свои. Используйте отдельную базу для проекта. Программа сама создаёт таблицы
по `schema.sql`. Команда `refresh` заменяет содержимое обеих таблиц одним снимком.
В конце сеанса можно удалить пароль из окружения командой `Remove-Item Env:PGPASSWORD`.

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
Пример вызова из Python с заданными выше переменными окружения после загрузки данных

```python
from db_manager import DBManager

db = DBManager()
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

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:TEST_DATABASE_DSN = "dbname=aircraft_tracker"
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

OpenSky можно использовать без входа. Для OAuth можно задать переменные окружения `OPENSKY_CLIENT_ID` и `OPENSKY_CLIENT_SECRET` в настройках запуска PyCharm.

## Источники

- Границы стран — © OpenStreetMap contributors. Программа обращается к Nominatim по запросу пользователя. При использовании публичного сервера соблюдайте предел в один запрос в секунду. Другой сервер можно указать в переменной `NOMINATIM_URL`. [Документация Nominatim](https://nominatim.org/release-docs/latest/api/Search/) · [Правила использования](https://operations.osmfoundation.org/policies/nominatim/) · [Атрибуция OpenStreetMap](https://www.openstreetmap.org/copyright)
- Сведения о самолётах — OpenSky Network. [Документация OpenSky REST API](https://openskynetwork.github.io/opensky-api/rest.html)
