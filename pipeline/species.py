from .fetch import get_json, load, save

INAT = "https://api.inaturalist.org/v1/taxa"

# iNaturalist split largemouth bass and now calls M. salmoides "Florida Bass"; GBIF and TPWD don't
COMMON_NAME_FIXES = {"Micropterus salmoides": "Largemouth Bass"}


def lookup(scientific_name):
    results = get_json(INAT, {"q": scientific_name, "rank": "species", "per_page": 5})["results"]
    if not results:
        return {}
    taxon = next((t for t in results if t["name"] == scientific_name), results[0])
    photo = taxon.get("default_photo") or {}
    return {
        "common": (taxon.get("preferred_common_name") or "").title() or None,
        "photo": photo.get("medium_url"),
        "photo_credit": photo.get("attribution"),
        "url": f"https://www.inaturalist.org/taxa/{taxon['id']}",
    }


def main():
    species = {}
    for record in load("records.json"):
        species.setdefault(record["species_key"], {"scientific": record["species"], "family": record["family"]})
    for i, info in enumerate(species.values()):
        info.update(lookup(info["scientific"]))
        info["common"] = COMMON_NAME_FIXES.get(info["scientific"], info.get("common"))
        if i % 25 == 0:
            print(f"  {i}/{len(species)} {info['scientific']}")
    save("species.json", species)
    print(f"{len(species)} species")


if __name__ == "__main__":
    main()
