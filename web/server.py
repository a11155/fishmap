import json
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from pipeline.config import BBOX, DB_PATH
from pipeline.geo import Matcher, bbox, distance_to_segment_m
from pipeline.search import SearchIndex
from pipeline.similarity import build_similarity_indexes

db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
app = FastAPI()
app.add_middleware(GZipMiddleware, minimum_size=1000)

species_rows = db.execute("SELECT key, common, scientific, family, photo, n_records FROM species").fetchall()
species_index = SearchIndex({r["key"]: f"{r['common'] or ''} {r['scientific']} {r['family']}" for r in species_rows},
                            {r["key"]: r["n_records"] for r in species_rows})
waterbody_rows = db.execute("SELECT id, name, kind, n_species, n_records FROM waterbodies").fetchall()
waterbody_index = SearchIndex({r["id"]: r["name"] for r in waterbody_rows},
                              {r["id"]: r["n_records"] for r in waterbody_rows})

species_by_key = {r["key"]: dict(r) for r in species_rows}
waterbodies_by_id = {r["id"]: dict(r) for r in waterbody_rows}
fish_similarity, river_similarity = build_similarity_indexes(db)

features = [{"type": "Feature", "id": r["id"], "geometry": json.loads(r["geometry"]),
             "properties": {"name": r["name"], "kind": r["kind"], "area_km2": r["area_km2"],
                            "n_species": r["n_species"], "n_records": r["n_records"]}}
            for r in db.execute("SELECT id, name, kind, area_km2, geometry, n_species, n_records FROM waterbodies")]
map_layer = json.dumps({"type": "FeatureCollection", "bbox": BBOX, "features": features})


def feature_lines(feature):
    coordinates = feature["geometry"]["coordinates"]
    return [polygon[0] for polygon in coordinates] if feature["properties"]["kind"] == "lake" else coordinates


# the same matcher the pipeline uses, so a map click follows the same rules as the fish records
locate_matcher = Matcher([
    {"id": f["id"], "kind": "lake", "outer": feature_lines(f), "inner": [], "area_km2": f["properties"]["area_km2"] or 0}
    if f["properties"]["kind"] == "lake" else {"id": f["id"], "kind": "river", "lines": feature_lines(f)}
    for f in features if feature_lines(f)])
feature_boxes = [(bbox(feature_lines(f)), f) for f in features if feature_lines(f)]


def similar_species(key):
    return [{**species_by_key[other], "similarity": round(score, 6), "shared_waterbodies": shared}
            for other, score, shared in fish_similarity.similar(key)]


def similar_rivers(wb_id):
    return [{**waterbodies_by_id[other], "similarity": round(score, 6), "shared_species": shared}
            for other, score, shared in river_similarity.similar(wb_id)]


@app.get("/api/map")
def get_map():
    return Response(map_layer, media_type="application/json")


@app.get("/api/search")
def search(q: str):
    species_terms, species_hits = species_index.search(q, limit=8)
    waterbody_terms, waterbody_hits = waterbody_index.search(q, limit=8)
    fish_seed = species_by_key[species_hits[0][0]] if species_hits else None
    # A lake can rank above a river in BM25. Seed river recommendations from the
    # highest ranked river, rather than treating that lake as a river.
    river_seed = next((waterbodies_by_id[wb_id] for wb_id, _ in waterbody_hits
                       if waterbodies_by_id[wb_id]["kind"] == "river"), None)
    return {
        "species_query": " ".join(species_terms),
        "waterbody_query": " ".join(waterbody_terms),
        "species": [species_by_key[key] for key, _ in species_hits],
        "waterbodies": [waterbodies_by_id[wb_id] for wb_id, _ in waterbody_hits],
        "recommendations": {
            "fish": {"seed": fish_seed, "items": similar_species(fish_seed["key"])} if fish_seed else None,
            "rivers": {"seed": river_seed, "items": similar_rivers(river_seed["id"])} if river_seed else None,
        },
    }


@app.get("/api/waterbodies/{wb_id}")
def waterbody(wb_id: str, ranking: str = "recency"):
    row = db.execute("SELECT id, name, kind, area_km2, n_species, n_records, tpwd_slug FROM waterbodies WHERE id = ?",
                     (wb_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown water body")
    order = "recency DESC" if ranking == "recency" else "p.n_records DESC"
    fish = db.execute(f"""
        SELECT s.key, s.common, s.scientific, s.photo, p.n_records, p.last_date, p.recency, p.sources, p.tpwd_listed
        FROM postings p JOIN species s ON s.key = p.species_key
        WHERE p.waterbody_id = ? ORDER BY p.n_records = 0, {order}""", (wb_id,)).fetchall()
    return {**dict(row), "species": [{**dict(f), "sources": json.loads(f["sources"])} for f in fish],
            "similar_rivers": similar_rivers(wb_id)}


@lru_cache(maxsize=256)
def zip_location(zip_code):
    try:
        response = requests.get(f"https://api.zippopotam.us/us/{zip_code}", timeout=5)
        if response.status_code == 404:
            raise HTTPException(404, "ZIP code not found.")
        response.raise_for_status()
        place = response.json()["places"][0]
        lon, lat = float(place["longitude"]), float(place["latitude"])
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError("Invalid coordinates")
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        raise HTTPException(503, "ZIP lookup is unavailable. Please try again.")
    return lon, lat


@app.get("/api/nearby")
def nearby(zip_code: str):
    zip_code = zip_code.strip()
    if not re.fullmatch(r"[0-9]{5}", zip_code):
        raise HTTPException(400, "Enter a five-digit US ZIP code.")
    lon, lat = zip_location(zip_code)
    west, south, east, north = BBOX
    if not (west <= lon <= east and south <= lat <= north):
        raise HTTPException(400, "This ZIP code is outside our Central Texas coverage.")

    rivers = []
    for feature in features:
        if feature["properties"]["kind"] != "river":
            continue
        distance = min(distance_to_segment_m(lon, lat, a, b)
                       for line in feature["geometry"]["coordinates"] for a, b in zip(line, line[1:]))
        rivers.append((distance, feature["id"]))
    return {"zip_code": zip_code, "lat": lat, "lon": lon,
            "waterbodies": [{**waterbody(wb_id), "distance_km": round(distance / 1000, 2)}
                            for distance, wb_id in sorted(rivers)[:5]]}


@app.get("/api/locate")
def locate(lat: float, lon: float):
    match, method = locate_matcher.match(lon, lat)
    if match:
        return {"match": {**waterbodies_by_id[match["id"]], "method": method}, "nearby": []}

    pad = 0.03  # about 3 km, a bit more than the 2 km search radius
    nearby = []
    for (x1, y1, x2, y2), feature in feature_boxes:
        if x1 - pad <= lon <= x2 + pad and y1 - pad <= lat <= y2 + pad:
            distance = min(distance_to_segment_m(lon, lat, a, b)
                           for line in feature_lines(feature) for a, b in zip(line, line[1:]))
            if distance <= 2000:
                nearby.append((distance, feature["id"]))
    return {"match": None,
            "nearby": [{**waterbodies_by_id[wb_id], "distance_m": round(distance)} for distance, wb_id in sorted(nearby)[:5]]}


@app.get("/api/species/{key}")
def species(key: int):
    row = db.execute("SELECT * FROM species WHERE key = ?", (key,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown species")
    places = db.execute("""
        SELECT w.id, w.name, w.kind, p.n_records, p.last_date, p.tpwd_listed
        FROM postings p JOIN waterbodies w ON w.id = p.waterbody_id
        WHERE p.species_key = ? ORDER BY p.recency DESC""", (key,)).fetchall()
    return {**dict(row), "waterbodies": [dict(p) for p in places], "similar_species": similar_species(key)}


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, port=8001)
