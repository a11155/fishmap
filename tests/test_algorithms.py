from datetime import date

from pipeline.build import recency_weight
from pipeline.geo import Matcher, point_in_ring
from pipeline.search import SearchIndex, levenshtein, tokenize
from pipeline.tpwd import expand

SQUARE = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]


def test_point_in_ring():
    assert point_in_ring(0.5, 0.5, SQUARE)
    assert not point_in_ring(1.5, 0.5, SQUARE)


def test_matcher_prefers_inside_then_near():
    lake = {"id": "a", "kind": "lake", "outer": [SQUARE], "inner": [], "area_km2": 1}
    river = {"id": "b", "kind": "river", "lines": [[(2, 0), (2, 1)]]}
    matcher = Matcher([lake, river])
    assert matcher.match(0.5, 0.5)[0]["id"] == "a"
    assert matcher.match(2.001, 0.5)[0]["id"] == "b"  # ~100 m from the river
    assert matcher.match(3, 0.5) == (None, None)


def test_levenshtein():
    assert levenshtein("catfsh", "catfish") == 1
    assert levenshtein("bass", "bass") == 0


def test_tokenize():
    assert tokenize("Largemouth Basses") == ["largemouth", "basse"]
    assert tokenize("Bass") == ["bass"]


def test_bm25_and_typos():
    index = SearchIndex({1: "Largemouth Bass", 2: "White Bass", 3: "Bluegill"})
    assert index.search("largemouth bass")[1][0][0] == 1
    assert index.search("blugill")[1][0][0] == 3


def test_bm25_empty_index():
    assert SearchIndex({}).search("bluegill") == (["bluegill"], [])


def test_recency_weight_halves():
    today = date(2026, 7, 1)
    assert recency_weight("2026-07-01", today) == 1
    assert abs(recency_weight("2016-07-01", today) - 0.5) < 1e-9


def test_expand_tpwd_names():
    assert expand("Channel, blue & flathead catfish") == ["channel catfish", "blue catfish", "flathead catfish"]
    assert expand("Largemouth bass") == ["largemouth bass"]
