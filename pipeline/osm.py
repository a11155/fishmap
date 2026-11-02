from .config import BBOX
from .fetch import get_json, save

OVERPASS = "https://overpass-api.de/api/interpreter"
QUERY = """
[out:json][timeout:300];
(
  way["natural"="water"]["name"]({s},{w},{n},{e});
  relation["natural"="water"]["name"]({s},{w},{n},{e});
  way["waterway"~"^(river|stream)$"]["name"]({s},{w},{n},{e});
);
out geom;
"""
NOT_LAKES = {"river", "stream", "canal", "basin", "pool", "wastewater"}


def fetch_elements():
    west, south, east, north = BBOX
    elements = {}
    lon = west
    while lon < east:
        query = QUERY.format(s=south, w=lon, n=north, e=min(lon + 1, east))
        for element in get_json(OVERPASS, {"data": query}, method="POST", delay=5)["elements"]:
            elements[(element["type"], element["id"])] = element
        lon += 1
    return list(elements.values())


def points(geometry):
    return [(p["lon"], p["lat"]) for p in geometry]


def join_ways(ways):
    """Glue relation member ways end to end until each ring closes."""
    ways = [list(way) for way in ways]
    rings = []
    while ways:
        ring = ways.pop(0)
        while ring[0] != ring[-1]:
            for i, way in enumerate(ways):
                if way[0] == ring[-1]:
                    ring += way[1:]
                elif way[-1] == ring[-1]:
                    ring += way[::-1][1:]
                else:
                    continue
                ways.pop(i)
                break
            else:
                break
        if ring[0] == ring[-1] and len(ring) >= 4:
            rings.append(ring)
    return rings


def build_lakes(elements):
    lakes = []
    for el in elements:
        tags = el.get("tags", {})
        if tags.get("natural") != "water" or tags.get("water") in NOT_LAKES:
            continue
        if el["type"] == "way":
            ring = points(el["geometry"])
            if ring[0] != ring[-1]:
                continue
            outer, inner = [ring], []
        else:
            members = [m for m in el["members"] if m["type"] == "way" and "geometry" in m]
            outer = join_ways(points(m["geometry"]) for m in members if m["role"] != "inner")
            inner = join_ways(points(m["geometry"]) for m in members if m["role"] == "inner")
            if not outer:
                continue
        lakes.append({"id": f"{el['type'][0]}{el['id']}", "name": tags["name"], "kind": "lake",
                      "outer": outer, "inner": inner})
    return lakes


def build_rivers(elements):
    ways = [el for el in elements if el["type"] == "way" and "waterway" in el.get("tags", {})]

    # union-find: ways with the same name that share an end node are one river
    parent = list(range(len(ways)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen = {}
    for i, way in enumerate(ways):
        for node in (way["nodes"][0], way["nodes"][-1]):
            key = (way["tags"]["name"], node)
            if key in seen:
                parent[find(i)] = find(seen[key])
            else:
                seen[key] = i

    groups = {}
    for i, way in enumerate(ways):
        groups.setdefault(find(i), []).append(way)
    return [{"id": f"r{min(w['id'] for w in group)}", "name": group[0]["tags"]["name"], "kind": "river",
             "lines": [points(w["geometry"]) for w in group]}
            for group in groups.values()]


def main():
    elements = fetch_elements()
    lakes, rivers = build_lakes(elements), build_rivers(elements)
    save("waterbodies.json", lakes + rivers)
    print(f"{len(lakes)} lakes, {len(rivers)} rivers")


if __name__ == "__main__":
    main()
