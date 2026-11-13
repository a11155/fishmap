import json
import sqlite3
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from pipeline.config import DB_PATH
from pipeline.search import SearchIndex

db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
app = FastAPI()
app.add_middleware(GZipMiddleware, minimum_size=1000)

species_rows = db.execute("SELECT key, common, scientific, family, n_records FROM species").fetchall()
species_index = SearchIndex({r["key"]: f"{r['common'] or ''} {r['scientific']} {r['family']}" for r in species_rows},
                            {r["key"]: r["n_records"] for r in species_rows})
waterbody_rows = db.execute("SELECT id, name, kind, n_species, n_records FROM waterbodies").fetchall()
waterbody_index = SearchIndex({r["id"]: r["name"] for r in waterbody_rows},
                              {r["id"]: r["n_records"] for r in waterbody_rows})

species_by_key = {r["key"]: dict(r) for r in species_rows}
waterbodies_by_id = {r["id"]: dict(r) for r in waterbody_rows}

features = [{"type": "Feature", "id": r["id"], "geometry": json.loads(r["geometry"]),
             "properties": {"name": r["name"], "kind": r["kind"], "n_species": r["n_species"], "n_records": r["n_records"]}}
            for r in db.execute("SELECT id, name, kind, geometry, n_species, n_records FROM waterbodies")]
map_layer = json.dumps({"type": "FeatureCollection", "features": features})


@app.get("/api/map")
def get_map():
    return Response(map_layer, media_type="application/json")


@app.get("/api/search")
def search(q: str):
    species_terms, species_hits = species_index.search(q, limit=8)
    waterbody_terms, waterbody_hits = waterbody_index.search(q, limit=8)
    return {
        "species_query": " ".join(species_terms),
        "waterbody_query": " ".join(waterbody_terms),
        "species": [species_by_key[key] for key, _ in species_hits],
        "waterbodies": [waterbodies_by_id[wb_id] for wb_id, _ in waterbody_hits],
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
    return {**dict(row), "species": [{**dict(f), "sources": json.loads(f["sources"])} for f in fish]}


@app.get("/api/species/{key}")
def species(key: int):
    row = db.execute("SELECT * FROM species WHERE key = ?", (key,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown species")
    places = db.execute("""
        SELECT w.id, w.name, w.kind, p.n_records, p.last_date, p.tpwd_listed
        FROM postings p JOIN waterbodies w ON w.id = p.waterbody_id
        WHERE p.species_key = ? ORDER BY p.recency DESC""", (key,)).fetchall()
    return {**dict(row), "waterbodies": [dict(p) for p in places]}


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, port=8001)
