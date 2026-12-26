"""Tehran neighbourhoods: their districts, and which Divar neighbourhood ids they correspond to."""
import json
import re
from pathlib import Path

from .text import normalize

_here = Path(__file__).parent
HOODS = json.loads((_here / "places.json").read_text("utf-8"))
REGION_OF = {normalize(h["name"]): h["parts"][0]["region"] for h in HOODS}
SIDES = "شمالی|جنوبی|شرقی|غربی|مرکزی"
_divar = {}
for _place in json.loads((_here / "divar_places.json").read_text("utf-8")):
    # "گیشا (کوی نصر)" is known by both names.
    for _name in {_place["name"], *re.fullmatch(r"(.*?)\s*(?:\((.*)\))?", _place["name"]).groups()}:
        if _name:
            _divar.setdefault(normalize(_name), set()).add(_place["id"])


def _ids_of(name):
    name = normalize(name)
    parts = [ids for other, ids in _divar.items() if re.fullmatch(re.escape(name) + f" (?:{SIDES})", other)]
    return _divar.get(name) or set().union(*parts)


def divar_ids(query):
    """Divar ids for the neighbourhood or city district in a query, in a stable order."""
    if query["hood"]:
        wanted = {p["slug"] for p in query["hood"]["parts"]}
        names = [query["hood"]["name"]] + [h["name"] for h in HOODS if {p["slug"] for p in h["parts"]} <= wanted]
    elif query["region"]:
        names = [h["name"] for h in HOODS if {p["region"] for p in h["parts"]} == {query["region"]}]
    else:
        return []
    return sorted(set().union(*map(_ids_of, names)), key=int)
