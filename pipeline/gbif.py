from .config import BBOX, FISH_ORDERS, MAX_UNCERTAINTY_M
from .fetch import get_json, save

API = "https://api.gbif.org/v1/occurrence/search"
PAGE = 300


def fetch_all():
    west, south, east, north = BBOX
    params = {
        "taxonKey": FISH_ORDERS,
        "decimalLongitude": f"{west},{east}",
        "decimalLatitude": f"{south},{north}",
        "hasCoordinate": "true",
        "hasGeospatialIssue": "false",
        "occurrenceStatus": "PRESENT",
        "limit": PAGE,
    }
    offset = 0
    while True:
        page = get_json(API, {**params, "offset": offset}, delay=0.2)
        if offset == 0:
            print(f"{page['count']} records on GBIF")
        yield from page["results"]
        offset += PAGE
        if page["endOfRecords"] or offset >= 100_000:
            break
        if offset % 6000 == 0:
            print(f"  {offset} fetched")


def clean(record):
    if "speciesKey" not in record or record.get("basisOfRecord") in ("FOSSIL_SPECIMEN", "LIVING_SPECIMEN"):
        return None
    uncertainty = record.get("coordinateUncertaintyInMeters")
    if uncertainty and uncertainty > MAX_UNCERTAINTY_M:
        return None
    return {
        "id": record["key"],
        "species_key": record["speciesKey"],
        "species": record["species"],
        "family": record.get("family"),
        "lat": record["decimalLatitude"],
        "lon": record["decimalLongitude"],
        "date": (record.get("eventDate") or "")[:10] or None,
        "source": record.get("datasetName") or record.get("institutionCode") or "Unknown",
    }


def main():
    records = {}
    for raw in fetch_all():
        record = clean(raw)
        if record is None:
            continue
        # the same fish is often published by several datasets; ~100 m and same day = duplicate
        key = (record["species_key"], record["date"], round(record["lat"], 3), round(record["lon"], 3))
        records.setdefault(key, record)
    save("records.json", list(records.values()))
    print(f"kept {len(records)} records")


if __name__ == "__main__":
    main()
