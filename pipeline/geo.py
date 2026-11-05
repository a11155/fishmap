import math
from collections import defaultdict

from .config import LAKE_TOLERANCE_M, RIVER_TOLERANCE_M


def point_in_ring(lon, lat, ring):
    # ray casting: count how many edges a ray going east crosses
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def in_lake(lon, lat, lake):
    return (any(point_in_ring(lon, lat, ring) for ring in lake["outer"])
            and not any(point_in_ring(lon, lat, ring) for ring in lake["inner"]))


def distance_to_segment_m(lon, lat, a, b):
    # flat-earth approximation, good enough over a few hundred metres
    kx, ky = 111_320 * math.cos(math.radians(lat)), 110_574
    ax, ay = (a[0] - lon) * kx, (a[1] - lat) * ky
    bx, by = (b[0] - lon) * kx, (b[1] - lat) * ky
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    t = 0 if length_sq == 0 else max(0, min(1, -(ax * dx + ay * dy) / length_sq))
    return math.hypot(ax + t * dx, ay + t * dy)


def area_km2(ring):
    lat = sum(p[1] for p in ring) / len(ring)
    shoelace = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:])) / 2
    return abs(shoelace) * 111_320 * math.cos(math.radians(lat)) * 110_574 / 1e6


def bbox(lines):
    xs = [p[0] for line in lines for p in line]
    ys = [p[1] for line in lines for p in line]
    return min(xs), min(ys), max(xs), max(ys)


def lines_of(waterbody):
    return waterbody["outer"] + waterbody["inner"] if waterbody["kind"] == "lake" else waterbody["lines"]


class Matcher:
    CELL = 0.01  # degrees, ~1 km, bigger than both tolerances

    def __init__(self, waterbodies):
        self.lakes = [(bbox(w["outer"]), w) for w in waterbodies if w["kind"] == "lake"]
        self.grid = defaultdict(list)
        for w in waterbodies:
            for line in lines_of(w):
                for a, b in zip(line, line[1:]):
                    for cell in self.cells(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])):
                        self.grid[cell].append((w, a, b))

    def cells(self, x1, y1, x2, y2):
        for i in range(int(x1 // self.CELL), int(x2 // self.CELL) + 1):
            for j in range(int(y1 // self.CELL), int(y2 // self.CELL) + 1):
                yield i, j

    def match(self, lon, lat):
        """Smallest lake containing the point, else the closest shore or river within tolerance."""
        containing = [w for (x1, y1, x2, y2), w in self.lakes
                      if x1 <= lon <= x2 and y1 <= lat <= y2 and in_lake(lon, lat, w)]
        if containing:
            return min(containing, key=lambda w: w["area_km2"]), "inside"

        best, best_distance = None, None
        for cell in self.cells(lon - self.CELL, lat - self.CELL, lon + self.CELL, lat + self.CELL):
            for w, a, b in self.grid.get(cell, []):
                tolerance = LAKE_TOLERANCE_M if w["kind"] == "lake" else RIVER_TOLERANCE_M
                d = distance_to_segment_m(lon, lat, a, b)
                if d <= tolerance and (best is None or d < best_distance):
                    best, best_distance = w, d
        return (best, "near") if best else (None, None)
