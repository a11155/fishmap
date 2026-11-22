import math
import sqlite3

import pytest

from pipeline.similarity import SimilarityIndex, build_similarity_indexes


def test_identical_profiles_exclude_self_and_disjoint_items():
    index = SimilarityIndex({1: ["a", "b"], 2: ["b", "a", "a"], 3: ["c"], 4: []})
    assert index.similar(1) == [(2, pytest.approx(1), 2)]
    assert index.similar(2) == [(1, pytest.approx(1), 2)]
    assert index.similar(3) == []


@pytest.mark.parametrize("items, key", [({}, 1), ({1: []}, 1), ({1: ["a"]}, 999)])
def test_missing_or_empty_profiles(items, key):
    assert SimilarityIndex(items).similar(key) == []


def test_rare_overlap_has_more_weight_and_scores_match_cosine():
    index = SimilarityIndex({1: ["common", "rare"], 2: ["common"], 3: ["rare"],
                             4: ["common"], 5: ["other"]})
    common, rare = 1 + math.log(6 / 4), 1 + math.log(6 / 3)
    norm = math.sqrt(common ** 2 + rare ** 2)
    results = index.similar(1)
    assert [key for key, _, _ in results] == [3, 2, 4]
    assert results[0][1] == pytest.approx(rare / norm)
    assert results[1][1] == pytest.approx(common / norm)
    assert all(0 < score <= 1 and shared == 1 for _, score, shared in results)


def test_limit_and_ties_are_stable_across_input_order():
    items = {key: ["b", "a", "c"] for key in range(8)}
    first = SimilarityIndex(items)
    second = SimilarityIndex({key: list(reversed(items[key])) for key in reversed(items)})
    assert [key for key, _, _ in first.similar(7)] == [0, 1, 2, 3, 4]
    assert first.similar(7, limit=2) == second.similar(7, limit=2)
    assert first.similar(7, limit=0) == first.similar(7, limit=-1) == []


def test_database_presence_uses_lakes_and_tpwd_but_river_index_excludes_lakes(example_database):
    with sqlite3.connect(example_database) as db:
        fish, rivers = build_similarity_indexes(db)
    # Counts differ drastically, but presence profiles are identical.
    assert fish.similar(1)[0] == (2, pytest.approx(1), 3)
    # Curated lake-only presence can still connect this fish to the others.
    assert {key for key, _, _ in fish.similar(4)} == {1, 2}
    assert fish.similar(3) == []
    assert rivers.similar("r1") == [("r2", pytest.approx(1), 2)]
    assert rivers.similar("l1") == rivers.similar("r4") == []
    assert 99 not in fish.vectors
    assert "missing" not in fish.vectors[1]
