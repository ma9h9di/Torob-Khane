"""Builds khaneh/places.json: neighbourhood names, districts and kilid.com addresses (no listings).

Each district's price page lists exactly the neighbourhoods of that district. Run: python3 tools/build_places.py
"""
import html
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from khaneh.text import normalize  # noqa: E402

# Kilid files Narmak under district 4; it is district 8, like Haft Hoz at its centre.
CORRECT = {"region8-narmak": 8}
ALIASES = {"آریاشهر": "صادقیه", "انقلاب": "میدان انقلاب"}


def read_district(region):
    for attempt in range(4):
        try:
            with urlopen(f"https://kilid.com/house-prices/tehran-region{region}", timeout=20) as response:
                page = response.read().decode("utf-8")
            break
        except HTTPError as error:
            if error.code < 500 or attempt == 3:
                raise
            time.sleep(1)
    found = []
    for slug, inner in re.findall(r'<a\b[^>]*href="/house-prices/tehran-([\w-]+)"[^>]*>(.*?)</a>', page, re.S):
        name = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", inner))).strip()
        if name and not re.fullmatch(r"region\d+", slug) and not name.startswith("قیمت مسکن") and "تومان" not in name:
            found.append((CORRECT.get(slug, region), name, slug))
    if not found:
        raise RuntimeError(f"district {region}: no neighbourhoods")
    return found


def main():
    with ThreadPoolExecutor(max_workers=4) as pool:
        found = [row for rows in pool.map(read_district, range(1, 23)) for row in rows]
    if len(found) < 150:
        sys.exit(f"Not saved: only {len(found)} neighbourhoods")
    places = {}

    def add(name, part):
        if len(normalize(name)) < 3:
            return
        place = places.setdefault(normalize(name), {"name": name.strip(), "parts": []})
        if all(p["slug"] != part["slug"] for p in place["parts"]):
            place["parts"].append(part)

    for region, name, slug in sorted(found, key=lambda row: row[0]):
        main_name, extra = re.fullmatch(r"(.*?)\s*(?:\((.*)\))?", name).groups()
        add(main_name, {"slug": slug, "region": region})
        if extra and "منطقه" not in extra:
            add(extra, {"slug": slug, "region": region})  # "گیشا (کوی نصر)" has two names
    # "تهرانپارس" alone should search its eastern and western parts together.
    exact = set(places)
    for place in list(places.values()):
        base = re.fullmatch("(.+?)[\\s\u200c]+(?:شمالی|جنوبی|شرقی|غربی|مرکزی)", place["name"])
        if base and normalize(base[1]) not in exact:
            for part in place["parts"]:
                add(base[1], part)
    for alias, name in ALIASES.items():
        for part in places.get(normalize(name), {"parts": []})["parts"]:
            add(alias, part)
    (ROOT / "khaneh" / "places.json").write_text(json.dumps(list(places.values()), ensure_ascii=False, indent=1), "utf-8")
    print(len(places), "places")


if __name__ == "__main__":
    main()
