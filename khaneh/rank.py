"""Comparison logic: comparable cost, probable duplicates, fair price, warnings."""
import re
import time
from statistics import median

from .kilid import parse_time
from .text import NUMBER_WORDS, normalize

STALE_DAYS = 45


def cost_of(listing, rate):
    """One comparable number: the sale price, or deposit and rent as a monthly amount."""
    return listing["price"] if "price" in listing else listing["deposit"] * rate + listing["rent"]


def is_unusual_sale(listing):
    """Pre-sales, land shares and similar offers are not ordinary home sales."""
    return "price" in listing and bool(re.search("قدرالسهم|پیش ?فروش|سهام|مشارکت|حواله", normalize(listing["title"])))


def _same_home(a, b, rate):
    if b["rooms"] is None or normalize(a["hood"]) != normalize(b["hood"]) or a["area"] != b["area"] or a["rooms"] != b["rooms"]:
        return False
    gap = abs(cost_of(a, rate) - cost_of(b, rate)) / cost_of(a, rate)
    # Divar's list has no building year, so a match across sites needs a nearly identical price instead.
    if a["year"] and b["year"]:
        return a["year"] == b["year"] and gap <= 0.15
    return a["source"] != b["source"] and gap <= 0.02


def group_duplicates(listings, rate):
    groups = []
    for listing in listings:
        group = next((g for g in groups if _same_home(g[0], listing, rate)), None)
        if group:
            group.append(listing)
        else:
            groups.append([listing])
    return [sorted(group, key=lambda x: cost_of(x, rate)) for group in groups]


def fair_price(listing, market, rate, own_ids):
    near = [m for m in market if m["id"] not in own_ids and m["region"] and m["region"] == listing["region"]
            and abs(m["area"] - listing["area"]) <= listing["area"] * 0.25]
    same_age = [m for m in near if listing["year"] and m["year"] and abs(m["year"] - listing["year"]) <= 7]
    peers = same_age if len(same_age) >= 5 else near
    if len(peers) < 5:
        return None
    typical = median(cost_of(m, rate) / m["area"] for m in peers) * listing["area"]
    return {"typical": typical, "count": len(peers), "diff": cost_of(listing, rate) / typical - 1}


def warnings(listing, fair):
    found, title = [], normalize(listing["title"])
    area = re.search(r"(?<!\d)(\d{2,4})\s*متر", title)
    if area and abs(int(area[1]) - listing["area"]) > listing["area"] * 0.1:
        found.append(f"عنوان می‌گوید {area[1]} متر، مشخصات می‌گوید {listing['area']} متر")
    rooms = re.search(r"(?<!\w)(\d|یک|تک|دو|سه|چهار|پنج)\s*خواب", title)
    if rooms and listing["rooms"] is not None and (NUMBER_WORDS.get(rooms[1]) or int(rooms[1])) != listing["rooms"]:
        found.append("تعداد خواب در عنوان و مشخصات یکی نیست")
    if fair and fair["diff"] < -0.35:
        found.append("خیلی ارزان‌تر از مشابه‌ها؛ قبل از بازدید دلیلش را بپرس")
    if is_unusual_sale(listing):
        found.append("به نظر پیش‌فروش، قدرالسهم یا سهام است، نه فروش معمولی خانه")
    return found


def _fit(listing, cost, query, budget):
    deposit, rent = query["maxDeposit"], query["maxRent"]
    if query.get("maxPrice") is not None:
        return "no" if cost > budget * 1.1 else "over" if cost > budget else "ok"
    if deposit is not None and rent is not None:
        if cost > budget * 1.15:
            return "no"
        if cost > budget:
            return "over"
        return "convert" if listing["deposit"] > deposit or listing["rent"] > rent else "ok"
    too_much = (deposit is not None and listing["deposit"] > deposit) or (rent is not None and listing["rent"] > rent)
    return "no" if too_much else "ok"


def rank(listings, market, query, rate, now=None):
    now = now or time.time()
    budget = query.get("maxPrice")
    if budget is None and query["maxDeposit"] is not None and query["maxRent"] is not None:
        budget = query["maxDeposit"] * rate + query["maxRent"]
    cards = []
    for group in group_duplicates(listings, rate):
        best = group[0]
        cost = cost_of(best, rate)
        fit = _fit(best, cost, query, budget)
        if fit == "no":
            continue
        fair = fair_price(best, market, rate, {x["id"] for x in group})
        # Old when even the newest copy is old; an unknown date is not held against it.
        newest = max(parse_time(x["published"]) or 0 for x in group)
        cards.append({**best, "cost": cost, "fair": fair, "fit": fit, "warnings": warnings(best, fair),
                      "stale": 0 < newest < now - STALE_DAYS * 86400,
                      "others": [{**x, "cost": cost_of(x, rate)} for x in group[1:]]})
    # Nearby areas last; doubtful items below clean ones; then old listings; then budget fit; then price against peers.
    cards.sort(key=lambda c: (c["nearby"], bool(c["warnings"]), c["stale"], ("ok", "convert", "over").index(c["fit"]),
                              c["fair"]["diff"] if c["fair"] else 0, c["cost"]))
    return {"budget": budget, "cards": cards}
