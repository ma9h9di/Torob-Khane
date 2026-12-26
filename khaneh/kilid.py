"""Reads public rent and sale results from kilid.com at the moment of the search."""
import gzip
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

BASE = "https://kilid.com"
TTL = 120
_cache, _lock = {}, threading.Lock()
_pool = ThreadPoolExecutor(max_workers=12)  # only downloads run here, so it can never wait on itself


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def parse_time(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError):
        return None


def extract_listings(html):
    flight = ""
    for chunk in re.findall(r"self\.__next_f\.push\((\[.*?\])\)</script>", html, re.S):
        try:
            data = json.loads(chunk)
        except ValueError:
            continue
        if len(data) > 1 and isinstance(data[1], str):
            flight += data[1]
    at = flight.find('{"initial":[')
    if at < 0:
        # Kilid omits the list when nothing matches; only its visible message proves that, anything else is an error.
        return {"items": [], "more": False} if re.search(">\\s*آگهی\u200cای پیدا نشد\\s*<", html) else None
    items, end = json.JSONDecoder().raw_decode(flight, at + len('{"initial":'))
    return {"items": items, "more": '"hasNextPage":true' in flight[end:end + 1600]}


def _describe(item):
    text = lambda value: value.strip() if isinstance(value, str) else ""
    image = (item.get("coverImage") or {}).get("url") if isinstance(item.get("coverImage"), dict) else None
    agency = item.get("agency") if isinstance(item.get("agency"), dict) else {}
    location = item.get("location") if isinstance(item.get("location"), dict) else {}
    return {
        "source": "kilid", "id": str(item["id"]), "url": f"{BASE}/detail/{quote(str(item['id']), safe='')}",
        "title": text(item.get("title")), "hood": re.sub(r"^تهران\s*-\s*", "", text(location.get("label"))),
        "area": item["areaM2"], "rooms": item.get("rooms") if is_number(item.get("rooms")) else None,
        "year": item.get("yearBuilt") if is_number(item.get("yearBuilt")) else None, "agency": text(agency.get("name")),
        "published": item.get("publishedAt") if parse_time(item.get("publishedAt")) else None,
        "image": image if isinstance(image, str) and image.startswith("https://cdn.kilid.com/") else None,
    }


def clean_listing(item, deal="rent"):
    """Returns (listing, None), or (None, reason) when there is no usable price or size."""
    if item.get("listingType") != ("BUY" if deal == "buy" else "RENT"):
        return None, "other"
    price, area = item.get("priceToman"), item.get("areaM2")
    if item.get("agreedPrice") is True or not is_number(price):
        return None, "negotiable"
    if not is_number(area) or not 15 <= area <= 2000:
        return None, "other"
    if deal == "buy":
        if price <= 0:
            return None, "negotiable"
        if not 2e7 <= price / area <= 1e10:
            return None, "placeholder"
        return {**_describe(item), "price": price}, None
    rent = item.get("rentToman") if is_number(item.get("rentToman")) else 0
    if price < 0 or rent < 0 or price + rent == 0:
        return None, "negotiable"
    # Typed-in placeholders such as "1,000 toman rent" are not real numbers.
    if 0 < price < 1e7 or 0 < rent < 1e6 or (price * 0.03 + rent) / area > 3e7:
        return None, "placeholder"
    return {**_describe(item), "deposit": price, "rent": rent}, None


def build_url(deal, place, params, page=1):
    query = {name: "true" if v is True else v for name, v in params.items() if v is not None and v is not False}
    if page > 1:
        query["page"] = page
    path = f"{BASE}/{'buy' if deal == 'buy' else 'rent'}-apartment/tehran{'-' + place if place else ''}"
    return path + ("?" + urlencode(query) if query else "")


def _download(url, extract):
    host = urlsplit(url).netloc
    request = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; RentalSearchDemo/0.1)", "Accept-Encoding": "gzip"})
    for attempt in (1, 2):
        try:
            with urlopen(request, timeout=12) as response:
                body = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
            break
        except HTTPError as error:
            if error.code < 500 or attempt == 2:
                raise RuntimeError(f"{host} answered HTTP {error.code}") from None
            time.sleep(0.5)  # one retry for brief outages
    page = extract(body.decode("utf-8", "replace"))
    if page is None:
        raise RuntimeError(f"{host} page had no readable listing data")
    return page


def is_cached(url, ttl):
    with _lock:
        return url in _cache and time.time() - _cache[url][0] < ttl


def load_page(url, extract=extract_listings, ttl=TTL):
    """Shared by both sources. Returns a future; pages are reused for `ttl` seconds and failures are forgotten."""
    with _lock:
        hit = _cache.get(url)
        if hit and time.time() - hit[0] < ttl and not (hit[1].done() and hit[1].exception()):
            return hit[1]
        future = _pool.submit(_download, url, extract)
        _cache[url] = (time.time(), future)
        while len(_cache) > 200:
            del _cache[next(iter(_cache))]
        return future


def forget(url):
    with _lock:
        _cache.pop(url, None)


def search(deal, place, params, pages=1):
    first = load_page(build_url(deal, place, params)).result()
    items = list(first["items"])
    if first["more"]:
        rest = [load_page(build_url(deal, place, params, n)) for n in range(2, pages + 1)]
        wait(rest)
        for page in rest:
            if not page.exception():
                items += page.result()["items"]
    return items
