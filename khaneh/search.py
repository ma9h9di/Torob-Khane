"""One search: understand the text, read the sources live, clean, compare and rank."""
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from .divar import clean_divar, divar_url, search_divar
from .kilid import clean_listing, search
from .parse import parse_query
from .rank import is_unusual_sale, rank
from .places import HOODS, REGION_OF
from .text import normalize

SOURCES = ("kilid", "divar")
MIN_RATE, MAX_RATE = 0.02, 0.04
# Approximate map of which Tehran districts touch each other.
NEAR = {1: [3, 4, 2], 2: [5, 6, 3, 9, 10], 3: [1, 2, 4, 6, 7], 4: [1, 3, 7, 8, 13], 5: [2, 9, 21, 22], 6: [2, 3, 7, 11, 12],
        7: [3, 4, 6, 8, 12, 13], 8: [4, 7, 13], 9: [2, 5, 10, 18, 21], 10: [2, 9, 11, 17], 11: [6, 10, 12, 16, 17],
        12: [6, 7, 11, 13, 14, 15, 16], 13: [4, 7, 8, 12, 14], 14: [12, 13, 15], 15: [12, 14, 16, 20],
        16: [11, 12, 15, 17, 19, 20], 17: [10, 11, 16, 18, 19], 18: [9, 17, 19, 21], 19: [16, 17, 18, 20],
        20: [15, 16, 19], 21: [5, 9, 18, 22], 22: [5, 21]}


def _limits(query):
    """Price limits sent to the sites: (deposit or price, rent)."""
    deposit, rent = query["maxDeposit"], query["maxRent"]
    if query["deal"] == "buy":
        return (math.ceil(query["maxPrice"] * 1.1) if query["maxPrice"] else None), None
    if deposit is not None and rent is not None:
        # With both known, ask widely enough to include homes that fit after converting deposit to rent.
        return math.ceil((deposit + rent / MIN_RATE) * 1.15), math.ceil((deposit * MAX_RATE + rent) * 1.15)
    return deposit, rent


def run_search(text, rate, deal="rent", force=False, sources=SOURCES):
    started, query = time.time(), parse_query(text, HOODS, deal, force)
    deal, hood = query["deal"], query["hood"]
    targets = hood["parts"] if hood else [{"slug": f"region{query['region']}" if query["region"] else "", "region": query["region"]}]
    regions = list(dict.fromkeys(p["region"] for p in targets if p["region"]))
    region = regions[0] if regions else None
    first_limit, rent_limit = _limits(query)
    rooms = {"numBeds_GE" if query["roomsOrMore"] else "numBeds": query["rooms"]}
    filters = {**rooms, "floorArea_GE": query["minArea"], "floorArea_LE": query["maxArea"], "elevator": query["elevator"],
               "warehouse": query["storage"], "numParkings_GE": 1 if query["parking"] else None, "newBuild": query["newBuild"],
               "priceOrDeposit_LE": first_limit, "unitPriceOrRent_LE": rent_limit}
    stats = dict.fromkeys(("read", "kilid", "divar", "negotiable", "placeholder", "shared", "other"), 0)
    seen, failed, expanded, listings, market = set(), [], [], [], []

    def with_region(listing, known):
        return {**listing, "region": known or REGION_OF.get(normalize(listing["hood"]))}

    def add(items, known, nearby, source="kilid"):
        for item in items:
            item_id = item.get("id") or item.get("token")
            if item_id in seen:
                continue
            seen.add(item_id)
            stats["read"] += 1
            stats[source] += 1
            listing, reason = (clean_divar if source == "divar" else clean_listing)(item, deal)
            if listing:
                listings.append({**with_region(listing, known), "nearby": nearby})
            else:
                stats[reason] += 1

    def add_market(items, known):
        # The market sample ignores the budget, so "typical price" is not skewed towards cheap homes.
        for item in items:
            listing, _ = clean_listing(item, deal)
            if listing and not is_unusual_sale(listing):
                market.append(with_region(listing, known))

    def quiet(future):
        try:
            return future.result()
        except Exception:
            return []

    with ThreadPoolExecutor(max_workers=12) as pool:
        def widen(around):
            jobs = [(n, pool.submit(search, deal, f"region{n}", filters), pool.submit(search, deal, f"region{n}", rooms, 2)) for n in around]
            for n, found, prices in jobs:
                if found.exception():
                    continue
                expanded.append(n)
                add(found.result(), n, True)
                if n not in regions:
                    add_market(quiet(prices), n)

        use_kilid = "kilid" in sources
        main = [pool.submit(search, deal, p["slug"], filters, 2 if len(targets) > 1 else 3) for p in targets] if use_kilid else []
        limits = {"price": first_limit} if deal == "buy" else {"credit": first_limit, "rent": rent_limit}
        divar = pool.submit(search_divar, query, limits) if "divar" in sources else None
        samples = [(n, pool.submit(search, deal, f"region{n}" if n else "", rooms, 3)) for n in regions or [None]]

        # One site being down should not hide the other's results.
        errors = {"kilid": next((f.exception() for f in main if f.exception()), None), "divar": divar.exception() if divar else None}
        for name, error in errors.items():
            if error:
                print(error, file=sys.stderr)
                failed.append(name)
        if len(failed) == len(sources):
            raise RuntimeError("no source could be read")
        if not errors["kilid"]:
            for target, job in zip(targets, main):
                add(job.result(), target["region"], False)
        if divar and not errors["divar"]:
            add(divar.result(), region if len(regions) == 1 else None, False, "divar")
        for n, job in samples:
            add_market(quiet(job), n)

        too_few = lambda: use_kilid and region and len(rank(listings, market, query, rate)["cards"]) < 5
        # Few results: first the rest of the same district, then the districts next to it.
        if hood and too_few():
            widen(regions)
        if too_few():
            widen([n for n in NEAR[region] if n not in regions][:4])
    return {"divarUrl": divar_url(query), "query": {**query, "region": region}, "rate": rate, "expanded": expanded, "stats": stats,
            "sources": list(sources), "failed": failed, "ms": round((time.time() - started) * 1000), **rank(listings, market, query, rate)}
