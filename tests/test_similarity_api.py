import importlib.util
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pipeline import config


@pytest.fixture
def server(example_database, monkeypatch, request):
    if getattr(request, "param", False):
        with sqlite3.connect(example_database) as db:
            for table in ("postings", "species", "waterbodies"):
                db.execute(f"DELETE FROM {table}")
    monkeypatch.setattr(config, "DB_PATH", example_database)
    spec = importlib.util.spec_from_file_location("similarity_test_server", Path(__file__).parents[1] / "web/server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        with TestClient(module.app) as client:
            yield client
    finally:
        module.db.close()


def test_species_details_recommend_fish_with_different_names(server):
    response = server.get("/api/species/1")
    assert response.status_code == 200
    result = response.json()
    assert result["key"] == 1 and result["waterbodies"]
    first = result["similar_species"][0]
    assert (first["key"], first["common"], first["similarity"], first["shared_waterbodies"]) == (2, "Bluegill", 1, 3)
    assert all(item["key"] != 1 for item in result["similar_species"])


def test_river_details_recommend_only_other_rivers_and_preserve_ranking(server):
    result = server.get("/api/waterbodies/r1").json()
    assert result["species"]
    assert [(w["id"], w["kind"], w["shared_species"]) for w in result["similar_rivers"]] == [("r2", "river", 2)]
    assert result["similar_rivers"][0]["similarity"] == 1
    assert server.get("/api/waterbodies/r1?ranking=count").json()["similar_rivers"] == result["similar_rivers"]


def test_search_returns_recommendations_separately_from_bm25_matches(server):
    result = server.get("/api/search", params={"q": "largemouth bass"}).json()
    assert [s["key"] for s in result["species"]] == [1]
    fish = result["recommendations"]["fish"]
    assert fish["seed"]["key"] == 1
    assert fish["items"][0]["key"] == 2
    assert result["recommendations"]["rivers"] is None


def test_search_seeds_from_first_river_even_when_a_lake_ranks_first(server):
    result = server.get("/api/search", params={"q": "cedar"}).json()
    assert result["waterbodies"][0]["kind"] == "lake"
    rivers = result["recommendations"]["rivers"]
    assert rivers["seed"]["id"] == "r1"
    assert [w["id"] for w in rivers["items"]] == ["r2"]


@pytest.mark.parametrize("path, field", [
    ("/api/species/3", "similar_species"),
    ("/api/waterbodies/r3", "similar_rivers"),
    ("/api/waterbodies/r4", "similar_rivers"),
    ("/api/waterbodies/l1", "similar_rivers"),
])
def test_no_overlap_and_lakes_have_no_river_recommendations(server, path, field):
    response = server.get(path)
    assert response.status_code == 200
    assert response.json()[field] == []


@pytest.mark.parametrize("path", ["/api/species/999", "/api/waterbodies/missing"])
def test_unknown_items_still_return_404(server, path):
    assert server.get(path).status_code == 404


def test_unmatched_search_has_no_recommendation_seed(server):
    result = server.get("/api/search", params={"q": "zzzzzzzzzzzz"}).json()
    assert result["species"] == result["waterbodies"] == []
    assert result["recommendations"] == {"fish": None, "rivers": None}


@pytest.mark.parametrize("server", [True], indirect=True)
def test_empty_database_can_search_and_serve_map(server):
    response = server.get("/api/search", params={"q": "bluegill"})
    assert response.status_code == 200
    assert response.json()["recommendations"] == {"fish": None, "rivers": None}
    assert server.get("/api/map").json()["features"] == []


def test_app_assets_are_served(server):
    assert "Similar fish" in server.get("/app.js").text
    assert "Similar rivers" in server.get("/app.js").text
    assert 'aria-label="Search fish, lakes, or a five-digit ZIP code"' in server.get("/").text
