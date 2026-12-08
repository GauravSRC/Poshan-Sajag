"""Spoken Hindi / Hinglish measurement parser (weight, length/height, MUAC).

Deterministic and offline. Mirrored line-for-line in `frontend/src/lib/voice/numparse.ts`; both are
tested against the same fixtures (`frontend/src/lib/voice/numparse.fixtures.json`).

Handles:
- Hindi number words 0-100 (with common spelling variants), सौ, हज़ार, दशमलव / पॉइंट
- fraction prefixes साढ़े (+0.5), सवा (+0.25), पौने (-0.25), and डेढ़ / ढाई / आधा
- Devanagari and Latin digits, English number words, romanised Hindi (Hinglish)
- units किलो/kg, ग्राम/gram, सेंटीमीटर/सेमी/cm, मिलीमीटर/मिमी/mm, combined ("सात किलो दो सौ ग्राम")

Every parse is read back to the worker for confirmation before it is saved; the parser never saves.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass
from typing import Any

# ------------------------------------------------------------------ lexicon
_HI_0_100: dict[int, list[str]] = {
    0: ["शून्य", "ज़ीरो", "जीरो"], 1: ["एक"], 2: ["दो"], 3: ["तीन"], 4: ["चार"], 5: ["पाँच", "पांच"],
    6: ["छह", "छः", "छै", "छे"], 7: ["सात"], 8: ["आठ"], 9: ["नौ"], 10: ["दस"],
    11: ["ग्यारह"], 12: ["बारह"], 13: ["तेरह"], 14: ["चौदह"], 15: ["पंद्रह", "पन्द्रह"], 16: ["सोलह"],
    17: ["सत्रह"], 18: ["अठारह"], 19: ["उन्नीस"], 20: ["बीस"],
    21: ["इक्कीस"], 22: ["बाईस"], 23: ["तेईस"], 24: ["चौबीस"], 25: ["पच्चीस"], 26: ["छब्बीस"],
    27: ["सत्ताईस"], 28: ["अट्ठाईस", "अठाईस"], 29: ["उनतीस", "उन्तीस"], 30: ["तीस"],
    31: ["इकतीस", "इकत्तीस"], 32: ["बत्तीस"], 33: ["तैंतीस", "तेंतीस"], 34: ["चौंतीस"], 35: ["पैंतीस"],
    36: ["छत्तीस"], 37: ["सैंतीस"], 38: ["अड़तीस"], 39: ["उनतालीस", "उनचालीस"], 40: ["चालीस"],
    41: ["इकतालीस"], 42: ["बयालीस"], 43: ["तैंतालीस"], 44: ["चवालीस", "चौवालीस"], 45: ["पैंतालीस"],
    46: ["छियालीस"], 47: ["सैंतालीस"], 48: ["अड़तालीस"], 49: ["उनचास"], 50: ["पचास"],
    51: ["इक्यावन"], 52: ["बावन"], 53: ["तिरेपन", "तिरपन"], 54: ["चौवन"], 55: ["पचपन"], 56: ["छप्पन"],
    57: ["सत्तावन"], 58: ["अट्ठावन"], 59: ["उनसठ"], 60: ["साठ"],
    61: ["इकसठ"], 62: ["बासठ"], 63: ["तिरसठ"], 64: ["चौंसठ"], 65: ["पैंसठ"], 66: ["छियासठ"],
    67: ["सड़सठ", "सरसठ"], 68: ["अड़सठ"], 69: ["उनहत्तर"], 70: ["सत्तर"],
    71: ["इकहत्तर"], 72: ["बहत्तर"], 73: ["तिहत्तर"], 74: ["चौहत्तर"], 75: ["पचहत्तर"], 76: ["छिहत्तर"],
    77: ["सतहत्तर"], 78: ["अठहत्तर"], 79: ["उन्यासी", "उनासी"], 80: ["अस्सी"],
    81: ["इक्यासी"], 82: ["बयासी"], 83: ["तिरासी"], 84: ["चौरासी"], 85: ["पचासी"], 86: ["छियासी"],
    87: ["सत्तासी"], 88: ["अट्ठासी"], 89: ["नवासी"], 90: ["नब्बे"],
    91: ["इक्यानबे", "इक्यानवे"], 92: ["बानबे", "बानवे"], 93: ["तिरानबे", "तिरानवे"],
    94: ["चौरानबे", "चौरानवे"], 95: ["पचानबे", "पंचानवे", "पचानवे"], 96: ["छियानबे", "छियानवे"],
    97: ["सत्तानबे", "सत्तानवे"], 98: ["अट्ठानबे", "अट्ठानवे"], 99: ["निन्यानबे", "निन्यानवे"],
}

_EN: dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
    "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}

# Romanised Hindi as ASR engines and workers type it.
_HINGLISH: dict[str, int] = {
    "shunya": 0, "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhah": 6, "chhe": 6, "chah": 6, "saat": 7, "sat": 7, "aath": 8, "ath": 8, "nau": 9, "das": 10,
    "gyarah": 11, "gyara": 11, "barah": 12, "bara": 12, "terah": 13, "chaudah": 14, "pandrah": 15,
    "solah": 16, "satrah": 17, "atharah": 18, "unnis": 19, "bees": 20, "pachchis": 25, "pachis": 25,
    "tees": 30, "chalis": 40, "chaalis": 40, "pachas": 50, "pachaas": 50, "saath": 60, "sattar": 70,
    "chhihattar": 76, "assi": 80, "nabbe": 90,
}

_MULT = {"सौ": 100, "सो": 100, "hundred": 100, "sau": 100, "हज़ार": 1000, "हजार": 1000, "thousand": 1000,
         "hazaar": 1000, "hazar": 1000}
_FRAC_PREFIX = {"साढ़े": 0.5, "साढे": 0.5, "sadhe": 0.5, "saadhe": 0.5, "सवा": 0.25, "sava": 0.25,
                "sawa": 0.25, "पौने": -0.25, "paune": -0.25}
_FRAC_WORD = {"डेढ़": 1.5, "डेढ": 1.5, "dedh": 1.5, "ढाई": 2.5, "dhai": 2.5, "आधा": 0.5, "aadha": 0.5,
              "half": 0.5}
_DECIMAL = {"दशमलव", "पॉइंट", "पॉइन्ट", "पोइंट", "प्वाइंट", "point", "dashamlav", "."}
_UNITS = {
    "kg": ["किलो", "किलोग्राम", "केजी", "kg", "kgs", "kilo", "kilos", "kilogram", "kilograms"],
    "g": ["ग्राम", "gram", "grams", "gm", "gms", "g"],
    "cm": ["सेंटीमीटर", "सेन्टीमीटर", "सेमी", "सेंटी", "cm", "cms", "centimeter", "centimeters", "centimetre",
           "centimetres", "senti"],
    "mm": ["मिलीमीटर", "मिमी", "मिली", "mm", "millimeter", "millimeters", "millimetre", "millimetres"],
}
FIELD_UNIT = {"weight": "kg", "height": "cm", "muac": "mm"}
RANGES = {"weight": (0.5, 40.0), "height": (40.0, 130.0), "muac": (60.0, 250.0)}
_DEVA_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def norm(s: str) -> str:
    """Spelling normalisation applied to both the lexicon and the input: NFC, chandrabindu -> anusvara,
    nukta dropped, lower case."""
    s = unicodedata.normalize("NFC", s)
    s = unicodedata.normalize("NFD", s).replace("़", "")  # nukta
    s = unicodedata.normalize("NFC", s).replace("ँ", "ं")  # chandrabindu -> anusvara
    return s.lower()


_WORDS: dict[str, float] = {}
for _v, _ws in _HI_0_100.items():
    for _w in _ws:
        _WORDS[norm(_w)] = _v
_WORDS.update({k: v for k, v in _EN.items()})
_WORDS.update({k: v for k, v in _HINGLISH.items()})
_MULT_N = {norm(k): v for k, v in _MULT.items()}
_FRAC_PREFIX_N = {norm(k): v for k, v in _FRAC_PREFIX.items()}
_FRAC_WORD_N = {norm(k): v for k, v in _FRAC_WORD.items()}
_DECIMAL_N = {norm(k) for k in _DECIMAL}
_UNIT_N = {norm(w): u for u, ws in _UNITS.items() for w in ws}
_DIGIT_HI = {v: ws[0] for v, ws in _HI_0_100.items()}


# ------------------------------------------------------------------ tokenising
def tokenize(text: str) -> list[str]:
    s = norm(text).translate(_DEVA_DIGITS)
    s = re.sub(r"(\d),(\d)", r"\1.\2", s)                 # 7,2 -> 7.2
    s = re.sub(r"(\d)([^\d\s.])", r"\1 \2", s)             # 7kg -> 7 kg
    s = re.sub(r"([^\d\s.])(\d)", r"\1 \2", s)
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " . ", s)            # a lone '.' is a spoken decimal point
    s = re.sub(r"[,;:!?।॥\"'()\[\]/-]", " ", s)
    return s.split()


@dataclass
class Tok:
    kind: str          # num | mult | frac | fracword | dec | unit | other
    value: float = 0.0
    unit: str = ""
    raw: str = ""
    digits: str = ""   # literal digit string for numbers (used after a decimal point)


def classify(tokens: list[str]) -> list[Tok]:
    out: list[Tok] = []
    for t in tokens:
        if re.fullmatch(r"\d+(\.\d+)?", t):
            out.append(Tok("num", float(t), raw=t, digits=t))
        elif t in _DECIMAL_N:
            out.append(Tok("dec", raw=t))
        elif t in _UNIT_N:
            out.append(Tok("unit", unit=_UNIT_N[t], raw=t))
        elif t in _MULT_N:
            out.append(Tok("mult", float(_MULT_N[t]), raw=t))
        elif t in _FRAC_PREFIX_N:
            out.append(Tok("frac", _FRAC_PREFIX_N[t], raw=t))
        elif t in _FRAC_WORD_N:
            out.append(Tok("fracword", _FRAC_WORD_N[t], raw=t))
        elif t in _WORDS:
            v = _WORDS[t]
            out.append(Tok("num", float(v), raw=t, digits=str(int(v))))
        else:
            out.append(Tok("other", raw=t))
    return out


# ------------------------------------------------------------------ grammar
@dataclass
class Quantity:
    value: float
    unit: str | None


def _read_int(toks: list[Tok], i: int) -> tuple[float | None, int]:
    """[frac] num [mult [num]] ... -> value. English 'seventy six' combines tens + units."""
    frac = 0.0
    if i < len(toks) and toks[i].kind == "frac":
        frac = toks[i].value
        i += 1
    if i < len(toks) and toks[i].kind == "fracword":
        v: float = toks[i].value
        i += 1
    elif i < len(toks) and toks[i].kind == "num":
        v = toks[i].value
        i += 1
        if (i < len(toks) and toks[i].kind == "num" and v >= 20 and v % 10 == 0 and v < 100
                and toks[i].value < 10 and "." not in toks[i].digits and toks[i - 1].raw in _EN):
            v += toks[i].value
            i += 1
    elif i < len(toks) and toks[i].kind == "mult" and frac != 0.0:
        v = 1.0                                             # "सवा सौ" = 125
    else:
        return None, i
    v += frac
    total = 0.0
    while i < len(toks) and toks[i].kind == "mult":
        mult = toks[i].value
        i += 1
        v *= mult
        # "दो सौ पचास" / "एक हज़ार दो सौ": add a following smaller number
        if i < len(toks) and toks[i].kind in ("num", "frac", "fracword"):
            nxt, j = _read_int(toks, i)
            if nxt is not None and nxt < mult:
                total += v
                v = nxt
                i = j
    return total + v, i


def _read_quantity(toks: list[Tok], i: int) -> tuple[float | None, int]:
    v, i = _read_int(toks, i)
    if v is None:
        return None, i
    if i < len(toks) and toks[i].kind == "dec":
        j = i + 1
        digs = ""
        while j < len(toks) and toks[j].kind == "num" and "." not in toks[j].digits:
            d = toks[j].digits
            if len(d) == 1 or not digs:
                digs += d
                j += 1
                if len(d) > 1:
                    break
            else:
                break
        if digs:
            v = float(f"{int(v)}.{digs}") if v == int(v) else v
            i = j
    return v, i


def quantities(text: str) -> list[Quantity]:
    toks = classify(tokenize(text))
    out: list[Quantity] = []
    i = 0
    while i < len(toks):
        if toks[i].kind in ("num", "frac", "fracword") or (toks[i].kind == "mult"):
            v, j = _read_quantity(toks, i) if toks[i].kind != "mult" else (toks[i].value, i + 1)
            if v is None:
                i += 1
                continue
            unit = None
            if j < len(toks) and toks[j].kind == "unit":
                unit = toks[j].unit
                j += 1
            out.append(Quantity(v, unit))
            i = j
        else:
            i += 1
    return out


# ------------------------------------------------------------------ field resolution
@dataclass
class ParseResult:
    ok: bool
    field: str | None
    value: float | None
    unit: str | None
    reason: str | None = None
    readback_hi: str | None = None
    source: str = "parser"
    confirm: bool = True   # always read back and confirm before saving

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _to_unit(q: Quantity, target: str) -> float | None:
    u = q.unit
    conv = {("kg", "kg"): 1.0, ("g", "kg"): 0.001, ("cm", "cm"): 1.0, ("mm", "cm"): 0.1,
            ("cm", "mm"): 10.0, ("mm", "mm"): 1.0}
    if u is None:
        return None
    f = conv.get((u, target))
    return None if f is None else q.value * f


def _infer_field(qs: list[Quantity]) -> str | None:
    units = {q.unit for q in qs if q.unit}
    if units & {"kg", "g"}:
        return "weight"
    if "mm" in units:
        return "muac"
    if "cm" in units:
        return "height"
    return None


def parse(text: str, field: str | None = None) -> ParseResult:
    """Parse a spoken measurement. `field` is weight (kg), height (cm) or muac (mm)."""
    qs = quantities(text)
    if not qs:
        return ParseResult(False, field, None, None, "no_number")
    field = field or _infer_field(qs)
    if field is None:
        q = qs[0]
        return ParseResult(len(qs) == 1, None, round(q.value, 3), q.unit, None if len(qs) == 1 else "ambiguous")
    target = FIELD_UNIT[field]
    value: float | None
    if field == "weight":
        value = _weight(qs)
    elif field == "height":
        value = _length(qs, "cm")
    else:
        value = _length(qs, "mm")
    if value is None:
        return ParseResult(False, field, None, target, "ambiguous")
    value = round(value, 2 if field == "weight" else 1)
    lo, hi = RANGES[field]
    res = ParseResult(True, field, value, target, readback_hi=readback_hi(value, target))
    if not lo <= value <= hi:
        res.ok, res.reason = False, "out_of_range"
    return res


def _weight(qs: list[Quantity]) -> float | None:
    if len(qs) == 1:
        q = qs[0]
        if q.unit in (None, "kg"):
            return q.value
        return _to_unit(q, "kg")
    if len(qs) == 2:
        a, b = qs
        if a.unit in (None, "kg") and (b.unit == "g" or (b.unit is None and a.unit == "kg" and b.value >= 50)):
            return a.value + b.value / 1000
    return None


def _length(qs: list[Quantity], target: str) -> float | None:
    if len(qs) == 1:
        q = qs[0]
        if q.unit is None:
            if target == "mm" and q.value < 30:       # MUAC spoken in cm ("ग्यारह दशमलव पाँच")
                return q.value * 10
            return q.value
        return _to_unit(q, target)
    if len(qs) == 2:
        a, b = qs
        if a.unit == "cm" and b.unit in ("mm", None) and b.value < 10:
            cm = a.value + b.value / 10
            return cm if target == "cm" else cm * 10
    return None


# ------------------------------------------------------------------ read-back
_UNIT_HI = {"kg": "किलो", "g": "ग्राम", "cm": "सेंटीमीटर", "mm": "मिलीमीटर"}


def int_to_hi(n: int) -> str:
    if n < 0:
        return "ऋण " + int_to_hi(-n)
    if n <= 99:
        return _DIGIT_HI[n]
    if n < 1000:
        h, r = divmod(n, 100)
        head = f"{_DIGIT_HI[h]} सौ"
        return head if r == 0 else f"{head} {_DIGIT_HI[r]}"
    th, r = divmod(n, 1000)
    head = f"{int_to_hi(th)} हज़ार"
    return head if r == 0 else f"{head} {int_to_hi(r)}"


def number_to_hi(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    if "." not in s:
        return int_to_hi(int(s))
    whole, frac = s.split(".")
    return f"{int_to_hi(int(whole))} दशमलव " + " ".join(_DIGIT_HI[int(d)] for d in frac)


def readback_hi(value: float, unit: str) -> str:
    return f"{number_to_hi(value)} {_UNIT_HI[unit]}"
