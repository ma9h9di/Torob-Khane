"""Run: python3 -m unittest"""
import json
import unittest
from unittest.mock import ANY
from datetime import datetime
from urllib.parse import parse_qsl, urlsplit

from khaneh.divar import clean_divar, divar_url, extract_divar
from khaneh.kilid import clean_listing, extract_listings
from khaneh.parse import parse_query
from khaneh.rank import cost_of, fair_price, group_duplicates, rank, warnings

SALSABIL = {"name": "سلسبیل", "parts": [{"slug": "region10-salsabil", "region": 10}]}
SAADAT = {"name": "سعادت آباد", "parts": [{"slug": "saadat_abad", "region": 2}]}
HOODS = [SALSABIL, SAADAT]
NO_LIMIT = {"maxDeposit": None, "maxRent": None}

QUERIES = [
    ("اجاره خونه تهران منطقه 10", {"region": 10, "maxDeposit": None, "maxRent": None, "unclear": []}),
    ("دو خوابه منطقه ۱۰، ۵۰۰ رهن، ماهی تا ۲۰", {"region": 10, "rooms": 2, "maxDeposit": 5e8, "maxRent": 2e7}),
    ("رهن ۵۰۰ اجاره ۲۰", {"maxDeposit": 5e8, "maxRent": 2e7}),
    ("۵۰۰ رهن ۲۰ اجاره", {"maxDeposit": 5e8, "maxRent": 2e7}),
    ("اجاره آپارتمان ۷۰ متری سعادت‌آباد ودیعه ۱.۵ میلیارد اجاره ۳۰ میلیون آسانسور",
     {"minArea": 60, "maxArea": 84, "hood": SAADAT, "maxDeposit": 1.5e9, "maxRent": 3e7, "elevator": True}),
    ("رهن و اجاره سلسبیل بالای ۶۰ متر پارکینگ", {"hood": SALSABIL, "minArea": 60, "maxArea": None, "parking": True, "maxDeposit": None}),
    ("رهن کامل یک میلیارد منطقه ۵", {"region": 5, "maxDeposit": 1e9, "maxRent": 0}),
    ("خونه با یک میلیارد رهن", {"maxDeposit": 1e9, "maxRent": 0, "assumedZero": "maxRent"}),
    ("سعادتآباد دو خواب", {"hood": SAADAT, "rooms": 2, "unclear": []}),
    ("اجاره خونه فلان‌آباد دو خواب بالای ۸۰ متر", {"hood": None, "rooms": 2, "minArea": 80, "unclear": ["فلان", "اباد"]}),
    ("منطقه ۱۰ تا ۳۰ میلیون", {"region": 10, "unclear": ["30 میلیون"]}),
    ("اجاره نارمک ۸۰ متر به بالا", {"deal": "rent", "minArea": 80, "maxArea": None, "unclear": ["نارمک"]}),
    ("۸۰ متری به بالا سلسبیل", {"minArea": 80, "maxArea": None, "hood": SALSABIL, "unclear": []}),
    ("۱۰۰ متر به پایین", {"minArea": None, "maxArea": 100, "unclear": []}),
    ("۸۰ تا ۱۲۰ متر دو خواب به بالا", {"minArea": 80, "maxArea": 120, "rooms": 2, "roomsOrMore": True, "unclear": []}),
    ("۷۰ متری رهن ۵۰۰", {"minArea": 60, "maxArea": 84, "maxDeposit": 5e8}),
    ("خرید آپارتمان سلسبیل ۸۰ متر به بالا تا ۱۵ میلیارد", {"deal": "buy", "minArea": 80, "maxPrice": 15e9, "maxDeposit": None, "unclear": []}),
    ("می‌خوام خونه بخرم سعادت آباد بودجه ۳۰", {"deal": "buy", "hood": SAADAT, "maxPrice": 30e9, "unclear": []}),
    ("خرید خونه با ده میلیارد", {"deal": "buy", "maxPrice": 10e9}),
]


def raw(**changes):
    return {"id": "1", "listingType": "RENT", "title": "x", "location": {"label": "تهران - سلسبیل"}, "priceToman": 5e8, "rentToman": 2e7,
            "agreedPrice": False, "areaM2": 60, "rooms": 2, "yearBuilt": 1390, "agency": {"name": "الف"}, **changes}


def home(deal="rent", **changes):
    return {**clean_listing(raw(**changes), deal)[0], "region": 10, "nearby": False}


def sale(**changes):
    return raw(**{"listingType": "BUY", "priceToman": 12e9, "rentToman": "$undefined", **changes})


def divar_item(**changes):
    return {"token": "wa_1-x", "title": "۶۰ متری دوخواب", "top_description_text": "ودیعه: ۵۰۰,۰۰۰,۰۰۰ تومان",
            "middle_description_text": "اجاره: ۲۰,۰۰۰,۰۰۰ تومان", "bottom_description_text": "املاک الف در سلسبیل",
            "facts": {"floorSize": {"value": "60"}, "numberOfRooms": "دو"}, "sortDate": "2026-12-26T10:00:00Z",
            "action": {"payload": {"web_info": {"district_persian": "سلسبیل"}}}, **changes}


def divar_home(**changes):
    return {**clean_divar(divar_item(**changes), "rent")[0], "region": 10, "nearby": False}


class ParseTests(unittest.TestCase):
    def test_words_in_the_text_win_until_the_switch_is_clicked(self):
        self.assertEqual(parse_query("منطقه ۱۰", deal="buy")["deal"], "buy")
        self.assertEqual(parse_query("اجاره منطقه ۱۰", deal="buy")["deal"], "rent")
        self.assertEqual(parse_query("اجاره منطقه ۱۰", deal="buy", force=True)["deal"], "buy")
        self.assertEqual(parse_query("خرید منطقه ۱۰")["deal"], "buy")


def _query_test(text, expected):
    def test(self):
        got = parse_query(text, HOODS)
        self.assertEqual({name: got[name] for name in expected}, expected)
    test.__doc__ = text
    return test


for number, (text, expected) in enumerate(QUERIES, 1):
    setattr(ParseTests, f"test_query_{number:02}", _query_test(text, expected))


class ListingTests(unittest.TestCase):
    def reason(self, deal="rent", **changes):
        return clean_listing(raw(**changes), deal)[1]

    def test_drops_listings_without_real_numbers(self):
        self.assertEqual(self.reason(agreedPrice=True), "negotiable")
        self.assertEqual(self.reason(priceToman="$undefined"), "negotiable")
        self.assertEqual(self.reason(priceToman=0, rentToman=0), "negotiable")
        self.assertEqual(self.reason(rentToman=1000), "placeholder")
        self.assertEqual(self.reason(priceToman=2300000, rentToman=0), "placeholder")
        self.assertEqual(self.reason(rentToman=35e9), "placeholder")
        self.assertIsNone(self.reason(rentToman=0))

    def test_sale_listings(self):
        self.assertEqual(clean_listing(sale(priceToman=128e6), "buy")[1], "placeholder")
        self.assertEqual(clean_listing(sale(agreedPrice=True), "buy")[1], "negotiable")
        self.assertEqual(self.reason("buy"), "other")
        make = lambda **c: {**clean_listing(sale(**c), "buy")[0], "region": 10, "nearby": False}
        result = rank([make(id="a", areaM2=50), make(id="b", areaM2=70, priceToman=12.6e9), make(id="c", priceToman=20e9),
                       make(id="d", title="پیش‌فروش", priceToman=9e9)], [], {**NO_LIMIT, "maxPrice": 12e9}, 0.03)
        self.assertEqual(result["budget"], 12e9)
        self.assertEqual([(c["id"], c["fit"], len(c["warnings"])) for c in result["cards"]], [("a", "ok", 0), ("b", "over", 0), ("d", "ok", 1)])

    def test_keeps_only_photos_served_by_kilid(self):
        url = "https://cdn.kilid.com/listing/a.webp"
        self.assertEqual(home(coverImage={"url": url})["image"], url)
        self.assertIsNone(home(coverImage={"url": "https://example.com/a.webp"})["image"])
        self.assertIsNone(home()["image"])

    def test_extracts_embedded_data(self):
        chunk = 'x{"initial":[{"id":"1","title":"a ] \\" b"}],"baseUrl":"/","hasNextPage":true}'
        page = f"<script>self.__next_f.push({json.dumps([1, chunk])})</script>"
        self.assertEqual(extract_listings(page), {"items": [{"id": "1", "title": 'a ] " b'}], "more": True})

    def test_an_empty_result_is_not_an_error_but_an_unreadable_page_is(self):
        self.assertEqual(extract_listings("<p>آگهی\u200cای پیدا نشد</p>"), {"items": [], "more": False})
        self.assertIsNone(extract_listings('<script>{"empty":"آگهی\u200cای پیدا نشد"}</script>'))


class RankTests(unittest.TestCase):
    def test_monthly_equivalent(self):
        self.assertEqual(cost_of(home(), 0.03), 3.5e7)

    def test_groups_probable_duplicates_only(self):
        groups = group_duplicates([home(), home(id="2", priceToman=5.2e8), home(id="3", areaM2=61), home(id="4", rentToman=9e7)], 0.03)
        self.assertEqual([len(g) for g in groups], [2, 1, 1])

    def test_fair_price_needs_five_peers_besides_the_home_itself(self):
        peers = [home(id=f"p{i}", rentToman=5.5e7) for i in range(5)]
        self.assertIsNone(fair_price(home(), [home(), *peers[1:]], 0.03, {"1"}))
        self.assertAlmostEqual(fair_price(home(), peers, 0.03, {"1"})["diff"], -0.5)

    def test_finds_convertible_homes_and_hides_over_budget_ones(self):
        cards = rank([home(id="a", areaM2=50), home(id="b", areaM2=55, priceToman=1e9, rentToman=5e6), home(id="c", areaM2=65, rentToman=5e7)],
                     [], {"maxDeposit": 5e8, "maxRent": 2e7}, 0.03)["cards"]
        self.assertEqual([(c["id"], c["fit"]) for c in cards], [("a", "ok"), ("b", "convert")])
        # With only a deposit or only a rent in the text, the other one counts as zero.
        homes = [home(id="a", areaM2=50, priceToman=1e9, rentToman=0), home(id="b", areaM2=55, priceToman=5e8, rentToman=1.4e7),
                 home(id="c", areaM2=65, priceToman=1e9, rentToman=2e7)]
        for text, fits in (("رهن ۱ میلیارد", [("b", "convert"), ("a", "ok")]), ("اجاره ۳۰", [("b", "convert"), ("a", "convert")])):
            result = rank(homes, [], parse_query(text), 0.03)
            self.assertEqual(result["budget"], 3e7)
            self.assertCountEqual([(c["id"], c["fit"]) for c in result["cards"]], fits)
            self.assertNotIn("=-0", divar_url(parse_query(text)))
        self.assertEqual([parse_query("رهن کامل منطقه ۱۰")[k] for k in ("maxDeposit", "maxRent", "assumedZero")], [None, 0, None])

    def test_doubtful_homes_rank_below_clean_ones(self):
        cards = rank([home(id="bad", title="۱۱۰ متر", rentToman=1e7), home(id="good", areaM2=70)], [], NO_LIMIT, 0.03)["cards"]
        self.assertEqual([c["id"] for c in cards], ["good", "bad"])

    def test_old_listings_rank_lower_unless_a_newer_copy_exists(self):
        now, old, fresh = datetime.fromisoformat("2026-12-26T00:00:00Z").timestamp(), "2026-11-01T00:00:00Z", "2026-12-20T00:00:00Z"
        cards = rank([home(id="old", areaM2=50, rentToman=1e7, publishedAt=old), home(id="fresh", areaM2=70, publishedAt=fresh),
                      home(id="copy1", areaM2=90, publishedAt=old), home(id="copy2", areaM2=90, publishedAt=fresh),
                      home(id="undated", areaM2=110, rentToman=3e7)], [], NO_LIMIT, 0.03, now)["cards"]
        self.assertEqual([(c["id"], c["stale"]) for c in cards], [("fresh", False), ("copy1", False), ("undated", False), ("old", True)])

    def test_warns_when_title_and_facts_disagree(self):
        self.assertEqual(len(warnings(home(title="۱۱۰ متر سه خواب"), None)), 2)


class DivarTests(unittest.TestCase):
    def test_listings_are_cleaned_like_kilid_ones(self):
        got = clean_divar(divar_item(), "rent")[0]
        self.assertEqual([got[n] for n in ("deposit", "rent", "area", "rooms", "hood", "agency", "source", "url")],
                         [5e8, 2e7, 60, 2, "سلسبیل", "املاک الف", "divar", "https://divar.ir/v/wa_1-x"])
        self.assertEqual(divar_home(middle_description_text="رهن کامل")["rent"], 0)
        self.assertEqual(clean_divar(divar_item(top_description_text=None, middle_description_text="۸,۰۰۰,۰۰۰,۰۰۰ تومان"), "buy")[0]["price"], 8e9)
        self.assertEqual(clean_divar(divar_item(title="همخونه خانم"), "rent")[1], "shared")
        self.assertEqual(clean_divar(divar_item(top_description_text="ودیعه: توافقی"), "rent")[1], "negotiable")
        self.assertEqual(clean_divar(divar_item(middle_description_text="اجاره: ۱۰۰,۰۰۰ تومان"), "rent")[1], "placeholder")
        self.assertIsNone(divar_home(red_text="نردبان شده")["published"])
        self.assertEqual(divar_home(bottom_description_text="۳ ساعت پیش در سلسبیل")["agency"], "")

    def test_page_is_read_with_sizes_from_its_schema_block(self):
        row = {"nb": {"listWidgets": [{"dto": {"widget_type": "POST_ROW", "data": {"token": "t1", "title": "a } b"},
                                               "action_log": {"server_side_info": {"info": {"sort_date": "2026-12-26T10:00:00Z"}}}}}]}}
        page = (f"<script>window.__PRELOADED_STATE__ = {json.dumps(row)};</script>"
                '<script type="application/ld+json">[{"url":"https://divar.ir/v/x/t1","floorSize":{"value":"70"}}]</script>')
        items = extract_divar(page)["items"]
        self.assertEqual([len(items), items[0]["facts"]["floorSize"]["value"], items[0]["sortDate"]], [1, "70", "2026-12-26T10:00:00Z"])
        self.assertIsNone(extract_divar("<p>blocked</p>"))
        self.assertIsNone(extract_divar('<script>window.env = {"RENDER_MODE":"csr"}</script>' + page))

    def test_the_same_home_on_both_sites_becomes_one_card(self):
        self.assertEqual(len(group_duplicates([home(), divar_home()], 0.03)), 1)
        self.assertEqual(len(group_duplicates([home(), divar_home(middle_description_text="اجاره: ۲۵,۰۰۰,۰۰۰ تومان")], 0.03)), 2)
        self.assertEqual(len(group_duplicates([divar_home(), divar_home(token="t2")], 0.03)), 2)

    def test_link_carries_the_same_filters(self):
        def link(text):
            url = urlsplit(divar_url(parse_query(text, HOODS)))
            return url.path, dict(parse_qsl(url.query))
        self.assertEqual(link("دو خوابه ۷۰ متری منطقه ۵ پارکینگ رهن ۵۰۰ اجاره ۲۰"), ("/s/tehran/rent-apartment", {
            "credit": "-500000000", "rent": "-20000000", "size": "60-84", "rooms": "دو", "parking": "true", "districts": ANY}))
        self.assertEqual(link("خرید سلسبیل ۸۰ متر به بالا سه خواب به بالا تا ۱۵ میلیارد"), ("/s/tehran/buy-apartment", {
            "price": "-15000000000", "size": "80-", "rooms": "سه,چهار,بیشتر", "districts": ANY}))
        self.assertEqual(link("اجاره خونه"), ("/s/tehran/rent-apartment", {}))
        self.assertIn("284", link("اجاره سلسبیل")[1]["districts"].split(","))  # Divar only has سلسبیل شمالی and جنوبی
        self.assertGreater(len(link("اجاره منطقه ۵")[1]["districts"].split(",")), 10)


if __name__ == "__main__":
    unittest.main()
