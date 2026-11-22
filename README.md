# FishMap

An interactive map of the lakes and rivers of Central Texas. Click a water body to see which fish have been
reported there, or search for a fish to see where it lives.
Enter a five-digit ZIP code (e.g. `78701`) in the same search box to find the five closest rivers
with fish data, approximate distances, and their fish lists.
Search results and fish/river detail panels also suggest similar fish and rivers
based on their recorded occurrence profiles.

CSCE 670 course project — Andrii Kryvenko, Yuting Shen.

## Layout

```
pipeline/   data ingestion and the IR parts
  gbif.py      fish occurrence records from GBIF
  osm.py       lakes and rivers from OpenStreetMap
  tpwd.py      "predominant fish species" lists from Texas Parks & Wildlife
  species.py   common names and photos from iNaturalist
  geo.py       point-in-polygon + distance matching of records to water bodies
  search.py    tokenizer, inverted index, BM25, Levenshtein typo correction
  similarity.py  fish-to-fish and river-to-river recommendations from occurrence overlap
  build.py     matches everything and writes data/fishmap.db
  evaluate.py  count vs recency ranking against TPWD lists, search accuracy
web/        API server and the map
  server.py    FastAPI app over the SQLite database
  static/      Leaflet map, search box and info panels
```

## Running

```
pip install -r requirements.txt

python -m pipeline.gbif
python -m pipeline.osm
python -m pipeline.tpwd
python -m pipeline.species
python -m pipeline.build
python -m pipeline.evaluate

python -m web.server        # http://localhost:8001
```

All downloads are cached in `data/cache/`, so re-running a step is fast.

## How it works

- **Matching**: each GBIF record goes to the smallest lake polygon that contains it (ray casting). If it is
  not inside a lake, it goes to the closest lake shore within 100 m or river within 300 m. Segments are kept in a
  1 km grid so we only check the ones nearby.
- **Index**: records are grouped into postings (species, water body) with the number of records, the latest
  date and a recency score.
- **Ranking**: every record counts `0.5 ^ (age / 10 years)`, so recent records weigh more. The baseline just
  counts records. You can switch between the two in the UI.
- **Search**: BM25 over fish names (common + scientific + family) and water body names. Unknown words are
  replaced by the closest word in the vocabulary (1 edit for short words, 2 for long ones).
- **ZIP search**: [Zippopotam.us](https://api.zippopotam.us/) supplies the ZIP location (internet required,
  no API key). Rivers are ordered by approximate straight-line distance to their nearest segment, not
  driving distance. Only ZIP locations within the Central Texas region are supported.
- **Similar fish**: each fish is represented by the lakes and rivers where it has been recorded.
  Fish with overlapping water body profiles are recommended, including species with completely different names.
- **Similar rivers**: each river is represented by its recorded fish species. Only other rivers are candidates;
  lakes contribute to fish similarity but are excluded from river recommendations.
- **Similarity scoring**: binary presence vectors use `idf = 1 + ln((1 + N) / (1 + df))`, followed by cosine
  similarity. Here `N` is the number of fish (or rivers), and `df` counts items containing a water body
  (or species). This reduces the influence of ubiquitous features and avoids letting repeated observations
  inflate similarity. A posting establishes presence when `n_records > 0` or `tpwd_listed = 1`.
  The five highest positive scores are returned, excluding the selected item, with shared water body/species
  counts explaining each suggestion. Ties use shared feature counts, then stable IDs.
- **Recommendations in the app**: searches show suggestions based on the highest BM25 fish match and the
  highest matching river. Opening a fish or river shows its own recommendations; each suggestion opens that
  item's details. Scores are displayed as percentages of cosine similarity. These are occurrence-based
  recommendations; user personalization would require additional interaction data.

Similarity indexes are built in memory when the server starts, using the existing `data/fishmap.db` schema.
No new downloads or database migration are required. Restart the server after rebuilding the database.

## Tests

```
python -m pytest -q
```

Tests include independently calculated similarity scores, stable rankings, sparse/empty profiles, TPWD-only
presence, and API integration using a temporary database. They do not require downloaded project data.

## Results

Ranking vs TPWD "predominant species" lists (20 lakes):

| method  | P@5   | P@10  | MAP   |
|---------|-------|-------|-------|
| count   | 0.500 | 0.385 | 0.373 |
| recency | 0.390 | 0.385 | 0.335 |

Search (15 test queries, 6 with typos): S@1 0.667 with plain BM25, 0.933 with typo correction.

## Limitations

- Only lakes and rivers with at least one fish record are shown.
- Long rivers are drawn past the edge of the region (only records inside the region are matched).
- TPWD group names ("sunfish") are matched by suffix, so some groups are incomplete.
- Records republished by TPWD itself are not separated, which makes the TPWD comparison a bit optimistic.
