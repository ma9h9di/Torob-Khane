"""Divar as a second source, for a local demo only.

Divar's terms do not allow automated use, so a public version needs their permission. This reads first pages at the
moment of a search: no phone numbers, no text search, and a pause whenever Divar limits us.
"""
import json
import re
import time
from urllib.parse import quote, urlencode

from .kilid import clean_listing, forget, is_cached, load_page, parse_time
from .places import divar_ids
from .text import normalize

ROOMS = ["بدون اتاق", "یک", "دو", "سه", "چهار", "بیشتر"]
KEEP = PAUSE = 600  # seconds to reuse a page, and to leave Divar alone after it stops answering
_paused_until = 0


def _filtered_url(query, limits):
    params = {name: f"-{limits[name]}" for name in ("price", "credit", "rent") if limits.get(name) is not None}
    low, high = query["minArea"], query["maxArea"]
    if low is not None or high is not None:
        params["size"] = f"{'' if low is None else low}-{'' if high is None else high}"
    if query["rooms"] is not None:
        start = min(query["rooms"], len(ROOMS) - 1)
        params["rooms"] = ",".join(ROOMS[start:] if query["roomsOrMore"] else [ROOMS[start]])
    params.update({theirs: "true" for ours, theirs in
                   (("parking", "parking"), ("storage", "warehouse"), ("elevator", "elevator")) if query[ours]})
    ids = divar_ids(query)
    if ids:
        params["districts"] = ",".join(ids)
    kind = "buy" if query["deal"] == "buy" else "rent"
    return f"https://divar.ir/s/tehran/{kind}-apartment" + ("?" + urlencode(params) if params else "")


def divar_url(query):
    """A link that opens the same search on Divar in the visitor's own browser."""
    if query["deal"] == "buy":
        return _filtered_url(query, {"price": query["maxPrice"]})
    # A side we only assumed to be zero is left open: Divar cannot convert, so a zero there would hide everything.
    given = {name: None if query["assumedZero"] == name else query[name] for name in ("maxDeposit", "maxRent")}
    limits = {"credit": given["maxDeposit"], "rent": given["maxRent"]}
    return _filtered_url(query, limits)


def extract_divar(html):
    # Divar sends an empty shell instead of listings when it limits a visitor: that is "no answer", not "no homes".
    at = html.find("window.__PRELOADED_STATE__")
    if at < 0 or '"RENDER_MODE":"csr"' in html:
        return None
    try:
        state, _ = json.JSONDecoder().raw_decode(html, html.index("{", at))
    except ValueError:
        return None
    # Size and rooms are only in the page's schema.org block, matched by the token at the end of each address.
    facts = {}
    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", html, re.S):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for entry in data if isinstance(data, list) else []:
            if entry.get("url"):
                facts[entry["url"].split("/")[-1]] = entry
    items = []

    def walk(node):
        if isinstance(node, list):
            for child in node:
                walk(child)
        elif isinstance(node, dict):
            row = node.get("data")
            if node.get("widget_type") == "POST_ROW" and isinstance(row, dict) and row.get("token"):
                info = ((node.get("action_log") or {}).get("server_side_info") or {}).get("info") or {}
                items.append({**row, "sortDate": info.get("sort_date"), "facts": facts.get(row["token"])})
                return
            for child in node.values():
                walk(child)
    walk(state)
    return {"items": items}


def _amount(text):
    text = normalize(text)
    if "رایگان" in text:
        return 0
    number = re.search(r"\d{3,}", text.replace(",", ""))
    return int(number[0]) if number else None


def clean_divar(item, deal):
    title = normalize(item.get("title"))
    lines = [item.get("top_description_text") or "", item.get("middle_description_text") or ""]
    if re.search("هم ?خون|هم ?خان|هم ?اتاق|پانسیون|خوابگاه|روزانه|کوتاه مدت|دو روزه|(خانه|خونه) ندارم", title):
        return None, "shared"
    find = lambda label: next((line for line in lines if normalize(line).startswith(label)), None)
    price = _amount(lines[1] or lines[0]) if deal == "buy" else _amount(find("ودیعه"))
    rent_line = find("اجاره")
    rent = _amount(rent_line) if rent_line else 0 if any("رهن کامل" in normalize(line) for line in lines) else None
    facts = item.get("facts") or {}
    try:
        area = float((facts.get("floorSize") or {}).get("value") or 0)
    except ValueError:
        area = 0
    if not area:
        written = re.search(r"(?<!\d)(\d{2,3})\s*متر", title)
        area = int(written[1]) if written else None
    web = ((item.get("action") or {}).get("payload") or {}).get("web_info") or {}
    listing, reason = clean_listing({
        "id": f"divar-{item['token']}", "title": item.get("title"), "listingType": "BUY" if deal == "buy" else "RENT",
        "agreedPrice": price is None or (deal != "buy" and rent is None), "priceToman": price, "rentToman": rent,
        "areaM2": int(area) if area and area == int(area) else area, "location": {"label": web.get("district_persian")},
        "rooms": ROOMS.index(facts["numberOfRooms"]) if facts.get("numberOfRooms") in ROOMS else None}, deal)
    if not listing:
        return None, reason
    seller = re.match(r"(.*\S)\s+در\s", item.get("bottom_description_text") or "")
    seller = seller[1] if seller else ""
    image = item.get("image_url") or ""
    listing.update(
        source="divar", url=f"https://divar.ir/v/{quote(item['token'], safe='')}",
        agency="" if re.search("پیش$|^دیروز|^پریروز|^لحظاتی", seller) else seller,
        # A paid bump resets the date, so the real age of a bumped listing is unknown.
        published=None if item.get("red_text") or not parse_time(item.get("sortDate")) else item["sortDate"],
        image=image if re.match(r"https://[a-z0-9-]+\.divarcdn\.com/", image) else None)
    return listing, None


def search_divar(query, limits):
    """Returns raw items from the first page, or raises when Divar cannot be read."""
    global _paused_until
    if (query["hood"] or query["region"]) and not divar_ids(query):
        return []  # Divar has no such neighbourhood; an unfiltered page would show other places
    url = _filtered_url(query, limits)
    # During a pause only a page we already hold is used.
    if time.time() < _paused_until and not is_cached(url, KEEP):
        raise RuntimeError("divar.ir is paused after limiting us")
    try:
        return load_page(url, extract_divar, KEEP).result()["items"]
    except Exception:
        forget(url)
        _paused_until = time.time() + PAUSE
        raise
