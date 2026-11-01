from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DB_PATH = DATA / "fishmap.db"

# west, south, east, north (Central Texas)
BBOX = (-98.7, 29.5, -95.5, 31.4)

# GBIF order keys for freshwater fish. Ray-finned fish have no class in the
# GBIF backbone, so we can't just ask for "Actinopterygii".
FISH_ORDERS = [587, 1153, 547, 708, 538, 1167, 496, 537, 1310, 1313, 495, 548, 1067]

MAX_UNCERTAINTY_M = 2000
LAKE_TOLERANCE_M = 100
RIVER_TOLERANCE_M = 300
HALF_LIFE_YEARS = 10
