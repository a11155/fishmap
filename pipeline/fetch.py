import hashlib
import json
import time

import requests

from .config import DATA

CACHE = DATA / "cache"
HEADERS = {"User-Agent": "FishMap student project (TAMU CSCE 670)"}
last_request = 0.0


def get(url, params=None, method="GET", delay=1.0):
    key = hashlib.sha1(f"{method} {url} {json.dumps(params, sort_keys=True)}".encode()).hexdigest()
    path = CACHE / key
    if path.exists():
        return path.read_text(encoding="utf-8")

    global last_request
    for attempt in range(5):
        time.sleep(max(0, last_request + delay - time.time()))
        try:
            if method == "POST":
                response = requests.post(url, data=params, headers=HEADERS, timeout=400)
            else:
                response = requests.get(url, params=params, headers=HEADERS, timeout=60)
        except requests.ConnectionError as error:
            print(f"  {error.__class__.__name__}, retrying...")
            time.sleep(15 * (attempt + 1))
            continue
        last_request = time.time()
        if response.status_code not in (429, 500, 502, 503, 504):
            break
        print(f"  got {response.status_code}, retrying...")
        time.sleep(15 * (attempt + 1))
    response.raise_for_status()

    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(response.text, encoding="utf-8")
    return response.text


def get_json(url, params=None, **kwargs):
    return json.loads(get(url, params, **kwargs))


def save(name, data):
    DATA.mkdir(exist_ok=True)
    (DATA / name).write_text(json.dumps(data), encoding="utf-8")


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))
