import json
from dataclasses import replace
from unittest.mock import Mock

import pytest
import requests

from aircraft_tracker.cli.interactive import top_by_altitude, user_interaction
from aircraft_tracker.clients.api import APIError, AircraftAPI, OpenSkyAircraftAPI
from aircraft_tracker.domain.models import Aircraft
from aircraft_tracker.storage.json_storage import AircraftStorage, JsonAircraftStorage, StorageError


@pytest.fixture
def plane():
    return Aircraft("ABC123", "United Kingdom", " TEST123 ", 200.0, 9000.0, False)


@pytest.fixture
def request_mock(monkeypatch):
    monkeypatch.delenv("OPENSKY_CLIENT_ID", raising=False)
    monkeypatch.delenv("OPENSKY_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("NOMINATIM_URL", raising=False)
    mocked = Mock()
    monkeypatch.setattr("aircraft_tracker.clients.api.requests.request", mocked)
    return mocked


def response(payload):
    result = Mock()
    result.json.return_value = payload
    return result


def test_abstract_classes_cannot_be_instantiated():
    for abstract in (AircraftAPI, AircraftStorage):
        with pytest.raises(TypeError):
            abstract()


def test_model_comparisons_and_normalization(plane):
    other = replace(plane, speed=210, altitude=8500)
    missing = replace(plane, speed=None, altitude=None, callsign=" ")
    below_sea_level = replace(plane, altitude=-20)
    assert plane.icao24 == "abc123"
    assert plane.callsign == "TEST123"
    assert plane.compare_speed(other) == -1
    assert plane.compare_altitude(other) == 1
    assert plane.compare_speed(plane) == 0
    assert missing.compare_altitude(missing) == 0
    assert missing.compare_speed(plane) == -1
    assert below_sea_level.compare_altitude(missing) == 1
    assert missing.callsign is None


@pytest.mark.parametrize("changes", [
    {"icao24": "n123"}, {"origin_country": " "}, {"callsign": 123},
    {"on_ground": 0}, {"speed": -1}, {"speed": True}, {"altitude": float("inf")},
])
def test_rejects_invalid_aircraft(plane, changes):
    with pytest.raises(ValueError):
        replace(plane, **changes)


def test_json_storage_lifecycle(tmp_path, plane):
    path = tmp_path / "data" / "aircraft.json"
    storage = JsonAircraftStorage(path)
    assert storage.get_aircraft() == []
    storage.add_aircraft([plane, replace(plane, icao24="123abc", origin_country="España")])
    updated = replace(plane, altitude=10000)
    storage.add_aircraft([updated])
    assert len(json.loads(path.read_text(encoding="utf-8"))) == 2
    assert storage.get_aircraft(origin_country=" UNITED KINGDOM ") == [updated]
    assert storage.delete_aircraft(" ABC123 ") is True
    assert storage.delete_aircraft("abc123") is False
    assert [item.origin_country for item in storage.get_aircraft()] == ["España"]


@pytest.mark.parametrize("invalid", ["invalid json", "{}", "[{}]"])
def test_invalid_storage_is_preserved(tmp_path, plane, invalid):
    path = tmp_path / "aircraft.json"
    path.write_text(invalid, encoding="utf-8")
    with pytest.raises(StorageError):
        JsonAircraftStorage(path).add_aircraft([plane])
    assert path.read_text(encoding="utf-8") == invalid


def test_altitude_ranking(plane):
    low = replace(plane, altitude=450)
    high = replace(plane, altitude=11000)
    unknown = replace(plane, altitude=None)
    assert top_by_altitude([low, unknown, high, plane], 2) == [high, plane]
    assert top_by_altitude([unknown, plane], 5) == [plane]
    with pytest.raises(ValueError):
        top_by_altitude([plane], 0)


def test_api_maps_coordinates_and_aircraft(request_mock, plane):
    state = ["abc123", "TEST123 ", "United Kingdom", 0, 0, 2, 45, 9000, False, 200]
    request_mock.side_effect = [
        response([{"boundingbox": ["40", "50", "0", "10"]}]),
        response({"states": [state]}),
    ]
    assert OpenSkyAircraftAPI().get_aircraft(" Spain ") == [plane]
    nominatim, opensky = request_mock.call_args_list
    assert nominatim.kwargs["params"]["country"] == "Spain"
    assert nominatim.kwargs["headers"]["User-Agent"].startswith("AircraftTracker")
    assert opensky.kwargs["params"] == {"lamin": 40, "lamax": 50, "lomin": 0, "lomax": 10}


def test_api_oauth_and_empty_snapshot(request_mock, monkeypatch):
    monkeypatch.setenv("OPENSKY_CLIENT_ID", "test-id")
    monkeypatch.setenv("OPENSKY_CLIENT_SECRET", "test-secret")
    request_mock.side_effect = [
        response([{"boundingbox": ["40", "50", "0", "10"]}]),
        response({"access_token": "test-token"}),
        response({"states": None}),
    ]
    assert OpenSkyAircraftAPI().get_aircraft("Spain") == []
    assert request_mock.call_args_list[1].args[0] == "POST"
    assert request_mock.call_args.kwargs["headers"] == {"Authorization": "Bearer test-token"}


@pytest.mark.parametrize("payload", [[], {}, [{"boundingbox": [0, 1, 7]}],
                                     [{"boundingbox": [40, 100, 0, 10]}]])
def test_bad_country_response(request_mock, payload):
    request_mock.return_value = response(payload)
    with pytest.raises(APIError, match="Nominatim"):
        OpenSkyAircraftAPI().get_country_bounds("Spain")


@pytest.mark.parametrize("payload", [{}, {"states": {}}, {"states": [["bad"]]}])
def test_bad_aircraft_response(request_mock, payload):
    request_mock.side_effect = [response([{"boundingbox": [40, 50, 0, 10]}]), response(payload)]
    with pytest.raises(APIError, match="OpenSky"):
        OpenSkyAircraftAPI().get_aircraft("Spain")


def test_api_http_and_connection_errors(request_mock):
    failed_response = requests.Response()
    failed_response.status_code = 429
    request_mock.return_value = failed_response
    with pytest.raises(APIError, match="HTTP 429"):
        OpenSkyAircraftAPI().get_country_bounds("Spain")
    request_mock.side_effect = requests.Timeout()
    with pytest.raises(APIError, match="связаться"):
        OpenSkyAircraftAPI().get_country_bounds("Spain")


def test_cli_saves_sorts_and_filters(monkeypatch, capsys, tmp_path, plane):
    higher = replace(plane, icao24="def123", origin_country="France", callsign="TOP", altitude=12000)
    api = Mock(spec=AircraftAPI)
    api.get_aircraft.return_value = [plane, higher]
    storage = JsonAircraftStorage(tmp_path / "aircraft.json")
    answers = iter([" ", "Spain", "no", "0", "1", "united kingdom"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))

    assert user_interaction(api, storage) == 0
    api.get_aircraft.assert_called_once_with("Spain")
    assert storage.get_aircraft() == [plane, higher]
    output = capsys.readouterr().out
    assert "Введите целое число" in output
    assert output.index("TOP (def123)") < output.index("TEST123 (abc123)")


def test_cli_handles_api_error(monkeypatch, capsys, tmp_path):
    api = Mock(spec=AircraftAPI)
    api.get_aircraft.side_effect = APIError("OpenSky недоступен")
    answers = iter(["Spain", "2"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    storage = JsonAircraftStorage(tmp_path / "aircraft.json")
    assert user_interaction(api, storage) == 1
    assert "OpenSky недоступен" in capsys.readouterr().out
    assert storage.get_aircraft() == []
