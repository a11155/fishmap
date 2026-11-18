import json
import sqlite3

import pytest

from pipeline.build import SCHEMA


def create_example_database(path):
    """Small, deliberately uneven observation counts for recommendation tests."""
    with sqlite3.connect(path) as db:
        db.executescript(SCHEMA)
        db.executemany("INSERT INTO species VALUES (?, ?, ?, ?, NULL, NULL, NULL, ?)", [
            (1, "Micropterus salmoides", "Largemouth Bass", "Centrarchidae", 103),
            (2, "Lepomis macrochirus", "Bluegill", "Centrarchidae", 44),
            (3, "Ictalurus punctatus", "Channel Catfish", "Ictaluridae", 9),
            (4, "Listed species", "Listed Fish", "Test", 0),
        ])
        for i, (wb_id, name) in enumerate([
            ("r1", "Cedar River"), ("r2", "Willow River"),
            ("r3", "Distant River"), ("r4", "Empty River"),
        ]):
            geometry = {"type": "MultiLineString", "coordinates": [
                [[-97.8 + i * 0.2, 30.2], [-97.7 + i * 0.2, 30.5]]
            ]}
            db.execute("INSERT INTO waterbodies VALUES (?, ?, 'river', NULL, ?, 2, 50, NULL)",
                       (wb_id, name, json.dumps(geometry)))
        geometry = {"type": "MultiPolygon", "coordinates": [[[
            [-97.8, 30.1], [-97.7, 30.1], [-97.7, 30.15], [-97.8, 30.15], [-97.8, 30.1]
        ]]]}
        db.execute("INSERT INTO waterbodies VALUES ('l1', 'Cedar', 'lake', 1, ?, 3, 5, 'cedar')",
                   (json.dumps(geometry),))
        db.executemany("INSERT INTO postings VALUES (?, ?, ?, '2026-01-01', ?, '[]', ?)", [
            (1, "r1", 100, 50, 0), (2, "r1", 1, 1, 0),
            (1, "r2", 1, 1, 0), (2, "r2", 40, 20, 0),
            (3, "r3", 9, 4, 0),
            (1, "l1", 2, 1, 0), (2, "l1", 3, 2, 0), (4, "l1", 0, 0, 1),
            # Neither observation nor curated listing: this is not presence.
            (3, "r1", 0, 0, 0),
            # Dangling postings must not produce unresolvable recommendations.
            (99, "r1", 1, 1, 0), (1, "missing", 1, 1, 0),
        ])


@pytest.fixture
def example_database(tmp_path):
    path = tmp_path / "fishmap.db"
    create_example_database(path)
    return path
