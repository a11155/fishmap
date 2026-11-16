import importlib.util
import json
import sqlite3
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from pipeline import config
from pipeline.build import SCHEMA


@pytest.fixture
def server(tmp_path, monkeypatch):
    db_path = tmp_path / "fishmap.db"
    with sqlite3.connect(db_path) as db:
        db.executescript(SCHEMA)
        db.execute("INSERT INTO species VALUES (1, 'Test fish', 'Bass', 'Test', NULL, NULL, NULL, 7)")
        for i in range(7):
            lines = [[[-97.7 + i * 0.02, 30.2], [-97.7 + i * 0.02, 30.4]]]
            if i == 0:  # closest segment is in the second line, far from its endpoints
                lines = [[[-98.6, 31.0], [-98.5, 31.0]], [[-98.4, 30.3], [-97.0, 30.3]]]
            geometry = json.dumps({"type": "MultiLineString", "coordinates": lines})
            db.execute("INSERT INTO waterbodies VALUES (?, ?, 'river', NULL, ?, 1, 1, NULL)",
                       (f"r{i}", f"River {i}", geometry))
            db.execute("INSERT INTO postings VALUES (1, ?, 1, '2026-01-01', 1, '[]', 0)", (f"r{i}",))
        db.execute("INSERT INTO waterbodies VALUES ('lake', 'Lake', 'lake', 1, ?, 1, 1, NULL)",
                   (json.dumps({"type": "MultiPolygon", "coordinates": []}),))
    monkeypatch.setattr(config, "DB_PATH", db_path)
    spec = importlib.util.spec_from_file_location("zip_test_server", Path(__file__).parents[1] / "web/server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    yield module
    module.db.close()


def mock_lookup(monkeypatch, **place):
    response = Mock(status_code=200)
    response.json.return_value = {"places": [{"longitude": "-97.7", "latitude": "30.3", **place}]}
    get = Mock(return_value=response)
    monkeypatch.setattr(requests, "get", get)
    return get, response


def test_nearby_rivers_include_fish_and_use_nearest_segment(server, monkeypatch):
    get, _ = mock_lookup(monkeypatch)
    result = server.nearby(" 78701 ")
    rivers = result["waterbodies"]
    assert (result["zip_code"], result["lon"], result["lat"]) == ("78701", -97.7, 30.3)
    assert [w["id"] for w in rivers] == [f"r{i}" for i in range(5)]
    assert rivers[0]["distance_km"] == 0
    assert 1.9 < rivers[1]["distance_km"] < 2.0
    assert [w["distance_km"] for w in rivers] == sorted(w["distance_km"] for w in rivers)
    assert all(w["species"][0]["common"] == "Bass" for w in rivers)
    server.nearby("78701")
    get.assert_called_once_with("https://api.zippopotam.us/us/78701", timeout=5)


@pytest.mark.parametrize("zip_code", ["", "7870", "787001", "abcde", "78701-1234", "７８７０１"])
def test_invalid_zip_skips_lookup(server, monkeypatch, zip_code):
    get, _ = mock_lookup(monkeypatch)
    with pytest.raises(server.HTTPException) as error:
        server.nearby(zip_code)
    assert error.value.status_code == 400
    get.assert_not_called()


def test_unknown_zip(server, monkeypatch):
    _, response = mock_lookup(monkeypatch)
    response.status_code = 404
    with pytest.raises(server.HTTPException) as error:
        server.nearby("00000")
    assert error.value.status_code == 404


def test_zip_outside_coverage(server, monkeypatch):
    mock_lookup(monkeypatch, longitude="-118.4", latitude="34.1")
    with pytest.raises(server.HTTPException, match="Central Texas") as error:
        server.nearby("90210")
    assert error.value.status_code == 400


@pytest.mark.parametrize("failure", ["timeout", "http", "json", "empty", "coordinates"])
def test_lookup_failure_can_be_retried(server, monkeypatch, failure):
    get, response = mock_lookup(monkeypatch)
    if failure == "timeout":
        get.side_effect = requests.Timeout()
    elif failure == "http":
        response.raise_for_status.side_effect = requests.HTTPError()
    elif failure == "json":
        response.json.side_effect = ValueError()
    elif failure == "empty":
        response.json.return_value = {"places": []}
    else:
        response.json.return_value = {"places": [{"longitude": "nan", "latitude": "30"}]}
    with pytest.raises(server.HTTPException) as error:
        server.nearby("78701")
    assert error.value.status_code == 503
    mock_lookup(monkeypatch)
    assert server.nearby("78701")["waterbodies"]


def test_no_rivers_and_existing_name_search(server, monkeypatch):
    mock_lookup(monkeypatch)
    server.features[:] = [f for f in server.features if f["properties"]["kind"] == "lake"]
    assert server.nearby("78701")["waterbodies"] == []
    assert server.search("bass")["species"][0]["key"] == 1
    assert server.search("River")["waterbodies"][0]["kind"] == "river"
