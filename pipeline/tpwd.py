import html
import re

from .fetch import get, save

LAKES_URL = "https://tpwd.texas.gov/fishboat/fish/recreational/lakes/"


def strip_tags(text):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())


def expand(item):
    """'Channel, blue & flathead catfish' -> channel catfish, blue catfish, flathead catfish"""
    parts = [p.strip().lower() for p in re.split(r",|&|\band\b|/", item) if p.strip()]
    last_word = parts[-1].split()[-1]
    return [p if " " in p or p == last_word else f"{p} {last_word}" for p in parts]


def parse_species(page):
    block = re.search(r"Predominant Fish Species</h\d>\s*<ul>(.*?)</ul>", page, re.S)
    if not block:
        return []
    items = [strip_tags(li) for li in re.findall(r"<li>(.*?)</li>", block.group(1), re.S)]
    return sorted({name for item in items for name in expand(item)})


def main():
    lake_list = get(LAKES_URL + "lakelist.phtml")
    lakes = []
    for slug, name in re.findall(r'<li>\s*<a href="([a-z_]+)/?">([^<]+)</a>', lake_list):
        page = get(LAKES_URL + slug + "/")
        lakes.append({"slug": slug, "name": html.unescape(name).strip(), "species": parse_species(page)})
    save("tpwd.json", lakes)
    print(f"{len(lakes)} TPWD lakes")


if __name__ == "__main__":
    main()
