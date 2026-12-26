"""Persian text helpers shared by the parser and the ranking code."""
import re

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_LETTERS = str.maketrans({"ي": "ی", "ك": "ک", "أ": "ا", "إ": "ا", "آ": "ا", "ۀ": "ه", "ة": "ه", "٫": "."})

NUMBER_WORDS = {"یک": 1, "تک": 1, "دو": 2, "سه": 3, "چهار": 4, "پنج": 5, "شش": 6, "هفت": 7,
                "هشت": 8, "ده": 10, "پانزده": 15, "بیست": 20, "سی": 30}


def normalize(value):
    text = str(value or "").translate(_DIGITS).translate(_LETTERS)
    text = re.sub(r"[٬,](?=\d{3})", "", text)
    text = re.sub("[\u200c\u200e\u200f\u00a0]", " ", text)
    return re.sub(r"\s+", " ", text).strip().lower()
