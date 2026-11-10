import json
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import date

from .config import BBOX, DB_PATH, HALF_LIFE_YEARS
from .fetch import load
from .geo import Matcher, area_km2

SCHEMA = """
CREATE TABLE species (key INTEGER PRIMARY KEY, scientific TEXT, common TEXT, family TEXT,
                      photo TEXT, photo_credit TEXT, url TEXT, n_records INTEGER);
CREATE TABLE waterbodies (id TEXT PRIMARY KEY, name TEXT, kind TEXT, area_km2 REAL, geometry TEXT,
                          n_species INTEGER, n_records INTEGER, tpwd_slug TEXT);
CREATE TABLE postings (species_key INTEGER, waterbody_id TEXT, n_records INTEGER, last_date TEXT,
                       recency REAL, sources TEXT, tpwd_listed INTEGER, PRIMARY KEY (species_key, waterbody_id));
"""


def recency_weight(record_date, today):
    """A record counts 1 today, 0.5 after HALF_LIFE_YEARS, 0.25 after twice that..."""
    if not record_date:
        return 0.5 ** (50 / HALF_LIFE_YEARS)
    year = int(record_date[:4])
    month = int(record_date[5:7]) if len(record_date) >= 7 else 7
    age = today.year - year + (today.month - month) / 12
    return 0.5 ** (max(age, 0) / HALF_LIFE_YEARS)


def simplify(line, min_step=0.0005):
    # drop points closer than ~50 m to the previous kept one; keeps the map light
    kept = [line[0]]
    for p in line[1:-1]:
        if abs(p[0] - kept[-1][0]) + abs(p[1] - kept[-1][1]) > min_step:
            kept.append(p)
    kept.append(line[-1])
    return [[round(x, 5), round(y, 5)] for x, y in kept]


def geometry(waterbody):
    if waterbody["kind"] == "lake":
        return {"type": "MultiPolygon", "coordinates": [[simplify(r)] for r in waterbody["outer"]]}
    return {"type": "MultiLineString", "coordinates": [simplify(line) for line in waterbody["lines"]]}


def lake_key(name):
    name = re.sub(r"\b(lake|reservoir)\b", "", name.lower())
    return re.sub(r"[^a-z]", "", name)


def match_tpwd(tpwd_lakes, waterbodies):
    lakes = defaultdict(list)
    for w in waterbodies:
        if w["kind"] == "lake" and w["area_km2"] > 0.5:
            lakes[lake_key(w["name"])].append(w)
    matched = {}
    for lake in tpwd_lakes:
        candidates = lakes.get(lake_key(lake["name"]))
        if candidates:
            matched[lake["slug"]] = max(candidates, key=lambda w: w["area_km2"])
    return matched


def tpwd_species_keys(name, species):
    """TPWD writes 'catfish' or 'sunfish' for whole groups, so fall back to suffix matches."""
    exact = [key for key, s in species.items() if (s.get("common") or "").lower() == name]
    return exact or [key for key, s in species.items() if (s.get("common") or "").lower().endswith(" " + name)]


def main():
    records = load("records.json")
    waterbodies = load("waterbodies.json")
    species = {int(key): s for key, s in load("species.json").items()}
    tpwd_lakes = load("tpwd.json")
    today = date.today()

    for w in waterbodies:
        if w["kind"] == "lake":
            w["area_km2"] = sum(area_km2(r) for r in w["outer"]) - sum(area_km2(r) for r in w["inner"])

    print("matching records to water bodies...")
    matcher = Matcher(waterbodies)
    by_location = {}
    postings = defaultdict(list)
    methods = Counter()
    west, south, east, north = BBOX
    for record in records:
        if not (west <= record["lon"] <= east and south <= record["lat"] <= north):
            continue
        location = (record["lon"], record["lat"])
        if location not in by_location:
            by_location[location] = matcher.match(*location)
        waterbody, method = by_location[location]
        methods[method] += 1
        if waterbody:
            postings[(record["species_key"], waterbody["id"])].append(record)
    print(f"  {dict(methods)}")

    listed = set()
    tpwd_slugs = {}
    for slug, waterbody in match_tpwd(tpwd_lakes, waterbodies).items():
        tpwd_slugs[waterbody["id"]] = slug
        lake = next(l for l in tpwd_lakes if l["slug"] == slug)
        for name in lake["species"]:
            for key in tpwd_species_keys(name, species):
                listed.add((key, waterbody["id"]))
                postings.setdefault((key, waterbody["id"]), [])
    print(f"  {len(tpwd_slugs)} TPWD lakes matched")

    DB_PATH.unlink(missing_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)

    for (key, wb_id), recs in postings.items():
        dates = [r["date"] for r in recs if r["date"]]
        db.execute("INSERT INTO postings VALUES (?, ?, ?, ?, ?, ?, ?)", (
            key, wb_id, len(recs), max(dates) if dates else None,
            sum(recency_weight(r["date"], today) for r in recs),
            json.dumps(Counter(r["source"] for r in recs).most_common()),
            (key, wb_id) in listed))

    species_records, waterbody_records, waterbody_species = Counter(), Counter(), Counter()
    for (key, wb_id), recs in postings.items():
        species_records[key] += len(recs)
        waterbody_records[wb_id] += len(recs)
        waterbody_species[wb_id] += 1

    for key, s in species.items():
        if key in species_records:
            db.execute("INSERT INTO species VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                key, s["scientific"], s.get("common"), s.get("family"),
                s.get("photo"), s.get("photo_credit"), s.get("url"), species_records[key]))

    for w in waterbodies:
        if w["id"] in waterbody_species:
            db.execute("INSERT INTO waterbodies VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                w["id"], w["name"], w["kind"], w.get("area_km2"), json.dumps(geometry(w)),
                waterbody_species[w["id"]], waterbody_records[w["id"]], tpwd_slugs.get(w["id"])))

    db.commit()
    print(f"wrote {DB_PATH}: {len(postings)} postings, {len(species_records)} species, "
          f"{len(waterbody_species)} water bodies")


if __name__ == "__main__":
    main()
