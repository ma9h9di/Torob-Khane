"""Rule-based understanding of a Persian housing query, for rent or for sale."""
import re

from .text import NUMBER_WORDS, normalize

WORDS = "|".join(NUMBER_WORDS)
B, E = r"(?<!\w)", r"(?!\w)"  # word edges that also work for Persian letters
BUY = r"(?:پیش\s*فروش|خریدن|خرید|بخرم|بخریم|میخرم|فروشی|فروش)"
MORE = "(?:به بالاتر|به بالا|و بالاتر|یا بالاتر|یا بیشتر|و بیشتر|به بعد)"
LESS = "(?:به پایین|به پایینتر|و پایینتر|یا کمتر|و کمتر)"
# Ordinary words that carry no filter; any other leftover word is reported as not understood.
PLAIN = set("تو توی داخل سمت لطفا خونه خانه اپارتمان واحد منزل ملک تهران شهر در از برای به یه یک من ما می میخوام "
            "خوام خواهم میخواهم میخواستم دنبال هستم باشه باشد داشته دارای دار که را رو محله محدوده اطراف نزدیک "
            "حدودا متری متر خواب خوابه ماه هر قیمت".split())
SCAN = re.compile("|".join([
    r"(?P<bar>\|)",
    rf"{B}(?P<n>\d+(?:\.\d+)?)\s*(?P<unit>میلیارد|میلیون|ملیون)?(?:\s*(?:تومان|تومن))?{E}",
    rf"{B}(?P<deposit>رهن|ودیعه|پیش){E}",
    rf"{B}(?P<rent>اجاره|ماهی|ماهیانه|ماهانه|کرایه){E}",
    rf"{B}(?P<filler>تا|حداکثر|زیر|کمتر از|حدود|بودجه|قیمت|و|با|کامل|تومن|تومان){E}",
    r"(?P<word>[^\W\d_]+)",
]))


def _toman(value, unit, kind):
    if unit == "میلیارد":
        return value * 1e9
    if unit in ("میلیون", "ملیون"):
        return value * 1e6
    if value >= 1e5:
        return value  # already written in toman
    if kind == "price":
        return value * (1e9 if value <= 200 else 1e6)  # "تا ۱۵" for buying means 15 billion
    if kind == "deposit" and value < 10:
        return value * 1e9  # "رهن ۱" means one billion
    return value * 1e6  # everyday shorthand: "۵۰۰ رهن"


def _match_labels(tokens, numbers):
    """Pairs each number with a neighbouring "رهن" or "اجاره", keeping as many pairs as possible."""
    best = []

    def assign(index, used, picks):
        nonlocal best
        if index == len(numbers):
            if len(picks) > len(best):
                best = picks
            return
        i = numbers[index]
        for j in (i + 1, i - 1):
            label = tokens[j].get("label") if 0 <= j < len(tokens) else None
            if label and j not in used and all(label != other for _, other in picks):
                assign(index + 1, used | {j}, picks + [(i, label)])
        assign(index + 1, used, picks)

    assign(0, frozenset(), [])
    return best


def parse_query(text, hoods=(), deal="rent", force=False):
    """`deal` is the switch beside the box. Words in the text win over it unless it was just clicked (`force`)."""
    t = normalize(text)
    if not force:
        buy, rent = re.search(B + BUY + E, t), re.search(rf"{B}(?:اجاره|رهن|کرایه|ودیعه){E}", t)
        if buy and (not rent or buy.start() < rent.start()):
            deal = "buy"
        elif rent:
            deal = "rent"
    t = re.sub(B + BUY + E, " | ", t)
    out = {"deal": deal, "region": None, "hood": None, "rooms": None, "roomsOrMore": False, "maxPrice": None,
           "minArea": None, "maxArea": None, "maxDeposit": None, "maxRent": None, "assumedZero": None, "elevator": False,
           "parking": False, "storage": False, "newBuild": False, "unclear": []}

    def take(pattern, use):
        # Every understood fragment becomes "|" so later rules cannot reuse its numbers.
        nonlocal t

        def replace(m):
            use(m)
            return " | "
        t = re.sub(pattern, replace, t, count=1)

    def region(m):
        if 1 <= int(m[1]) <= 22:
            out["region"] = int(m[1])
        else:
            out["unclear"].append(f"منطقه {m[1]}")

    def rooms(m):
        out["rooms"] = NUMBER_WORDS.get(m[1]) or int(m[1])
        out["roomsOrMore"] = bool(m[2])

    def area_range(m):
        out["minArea"], out["maxArea"] = sorted((int(m[1]), int(m[2])))

    def area_limit(m):
        out["minArea" if m[2] else "maxArea"] = int(m[1])

    def area(m):
        n = int(m[2])
        if m[1] in ("بالای", "حداقل", "بیشتر از", "از"):
            out["minArea"] = n
        elif m[1] in ("زیر", "حداکثر", "کمتر از", "تا"):
            out["maxArea"] = n
        else:
            out["minArea"], out["maxArea"] = int(n * 0.85 + 0.5), int(n * 1.2 + 0.5)

    take(rf"{B}منطقه\s*(\d{{1,2}}){E}", region)
    take(rf"{B}(\d+|{WORDS})\s*(?:خوابه|خواب|اتاقه|اتاق)(?:\s*({MORE}))?{E}", rooms)
    take(rf"{B}(?:از\s*|بین\s*)?(\d{{2,4}})\s*(?:متر\s*)?(?:تا|الی|و|-)\s*(\d{{2,4}})\s*(?:متری|متر){E}", area_range)
    # "۸۰ متر به بالا", "متراژ ۸۰ به بالا", "۸۰ به بالا"
    take(rf"{B}(?:متراژ\s*)?(\d{{2,3}})\s*(?:(?:متری|متر)(?:\s*مربع)?\s*)?(?:({MORE})|({LESS})){E}", area_limit)
    take(rf"{B}(?:(بالای|حداقل|بیشتر از|از|زیر|حداکثر|کمتر از|تا|حدود)\s*)?(\d{{2,4}})\s*(?:متری|متر){E}", area)
    for word, name in (("اسانسور", "elevator"), ("پارکینگ", "parking"), ("انباری", "storage"), ("نوساز", "newBuild")):
        take(rf"{B}{word}(?:\s*دار)?{E}", lambda m, name=name: out.update({name: True}))

    for hood in sorted(hoods, key=lambda h: -len(h["name"])):
        name = normalize(hood["name"])
        pattern = B + r"\s*".join(map(re.escape, name.split(" "))) + E
        if len(name) >= 3 and re.search(pattern, t):
            take(pattern, lambda m: out.update(hood=hood))
            break

    t = re.sub(rf"{B}(?:رهن|ودیعه)\s*و\s*اجاره{E}", " | ", t)
    t = re.sub(rf"{B}({WORDS})\s*(?=میلیارد|میلیون)", lambda m: f"{NUMBER_WORDS[m[1]]} ", t)
    if "رهن کامل" in t:
        out["maxRent"] = 0
    tokens, hint = [], False  # hint: a word such as "تا" or "بودجه" right before a number
    for m in SCAN.finditer(t):
        if m["n"]:
            tokens.append({"n": float(m["n"]), "text": m["n"], "unit": m["unit"], "hint": hint})
        elif m["deposit"] or m["rent"]:
            tokens.append({"label": "deposit" if m["deposit"] else "rent"})
        elif not m["filler"]:
            tokens.append({})
            if m["word"] and m["word"] not in PLAIN:
                out["unclear"].append(m["word"])
        hint = bool(m["filler"])
    numbers = [i for i, token in enumerate(tokens) if "n" in token]
    unclear = lambda token: out["unclear"].append(f"{token['text']} {token['unit'] or ''}".strip())

    if deal == "buy":
        out["maxRent"] = None
        for i in numbers:
            token = tokens[i]
            labelled = any(0 <= j < len(tokens) and tokens[j].get("label") for j in (i - 1, i + 1))
            if out["maxPrice"] is None and not labelled and (token["unit"] or token["hint"] or token["n"] >= 1e5):
                out["maxPrice"] = int(_toman(token["n"], token["unit"], "price"))
            else:
                unclear(token)
        return out
    picks = _match_labels(tokens, numbers)
    for i, label in picks:
        out["maxDeposit" if label == "deposit" else "maxRent"] = int(_toman(tokens[i]["n"], tokens[i]["unit"], label))
    for i in numbers:
        if all(i != picked for picked, _ in picks):
            unclear(tokens[i])
    # Only one of the two given: the other counts as zero, so the pair still makes one monthly budget.
    if out["maxDeposit"] is not None and out["maxRent"] is None:
        out["maxRent"], out["assumedZero"] = 0, "maxRent"
    elif out["maxRent"] and out["maxDeposit"] is None:  # "رهن کامل" alone is a rent of zero, not a budget
        out["maxDeposit"], out["assumedZero"] = 0, "maxDeposit"
    return out
