"""Hindi-aware name normalisation: Devanagari -> Latin, and a phonetic key that makes common
Latin spelling variants of the same Hindi name collide (Aarav / Arav / आरव -> "arav").

The same key function runs on Latin input and on transliterated Devanagari, so systematic
differences (vowel length, inherent schwa) cancel out.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

HONORIFICS = {"devi", "kumar", "kumari", "kumaari", "bai", "smt", "shrimati", "shri", "sri", "mr", "mrs", "ms",
              "md", "mohd", "km"}
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_VOWELS = set("aeiou")


def has_devanagari(text: str) -> bool:
    return bool(_DEVANAGARI.search(text))


@lru_cache(maxsize=4096)
def deva_to_latin(text: str) -> str:
    """Transliterate Devanagari to lowercase ASCII (OPTITRANS-based, tuned for names)."""
    from indic_transliteration import sanscript  # lazy: only needed for Devanagari input

    t = unicodedata.normalize("NFC", text)
    s = sanscript.transliterate(t, sanscript.DEVANAGARI, sanscript.OPTITRANS)
    # anusvara: m before labials, otherwise n (Anjali, Chandan, Champa)
    s = re.sub(r"M(?=[pbmPBM])", "m", s)
    s = s.replace("M", "n").replace(".N", "n").replace(".n", "n")
    s = s.replace("R", "ri")          # vocalic r: kRShNA -> kriShNA
    s = s.replace(".kh", "kh").replace(".g", "g").replace(".D", "d").replace("H", "")
    s = s.lower()
    return re.sub(r"[^a-z ]", "", s)


def to_ascii_name(text: str | None) -> str:
    """Lowercase ASCII rendering of a name in either script, honorifics kept."""
    if not text:
        return ""
    t = deva_to_latin(text) if has_devanagari(text) else unicodedata.normalize("NFKD", text)
    t = t.encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z ]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def split_name(text: str | None) -> dict[str, str | None]:
    """Split a raw name into given / surname / honorific, detecting "Baby of <mother>"."""
    s = to_ascii_name(text)
    toks = s.split()
    out: dict[str, str | None] = {"given": None, "surname": None, "honorific": None, "baby_of": None}
    if not toks:
        return out
    if toks[0] == "baby" and len(toks) >= 3 and toks[1] == "of":
        out["baby_of"] = toks[2]
        return out
    hon = [t for t in toks if t in HONORIFICS]
    rest = [t for t in toks if t not in HONORIFICS]
    out["honorific"] = hon[0] if hon else None
    if rest:
        out["given"] = rest[0]
        if len(rest) > 1:
            out["surname"] = rest[-1]
    return out


def _schwa_delete(s: str) -> str:
    """Hindi medial schwa deletion: V C+ a C V -> V C+ C V (rukhasara -> rukhsara)."""
    chars = list(s)
    i = 1
    while i < len(chars) - 2:
        if chars[i] == "a" and chars[i - 1] not in _VOWELS and chars[i + 1] not in _VOWELS and chars[i + 2] in _VOWELS:
            j = i - 1
            while j >= 0 and chars[j] not in _VOWELS:
                j -= 1
            if j >= 0 and (i - 1 - j) <= 2:
                del chars[i]
                continue
        i += 1
    return "".join(chars)


@lru_cache(maxsize=8192)
def hindi_phonetic_key(name: str | None) -> str | None:
    """Phonetic key for one given name.

    Rules: transliterate, lowercase ASCII; drop honorifics; collapse vowel length (aa->a, ee/ii->i,
    oo/uu->u); w->v, ph->f, sh->s, x->ks, z->j, q->k; collapse doubled consonants; drop a final
    schwa "a"; medial schwa deletion.
    """
    if not name:
        return None
    parts = split_name(name)
    s = parts["given"] or ""
    if not s:
        return None
    s = s.replace("ksh", "ks").replace("x", "ks")
    for a, b in (("aa", "a"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"), ("ou", "au"),
                 ("w", "v"), ("ph", "f"), ("sh", "s"), ("z", "j"), ("q", "k"), ("ck", "k"), ("th", "t"),
                 ("dh", "d"), ("bh", "b"), ("gh", "g"), ("kh", "k"), ("jh", "j"), ("chh", "ch"), ("y", "i")):
        s = s.replace(a, b)
    s = re.sub(r"([^aeiou])\1+", r"\1", s)
    s = re.sub(r"([aeiou])\1+", r"\1", s)
    if len(s) > 3 and s.endswith("a"):
        s = s[:-1]
    s = _schwa_delete(s)
    if len(s) > 3 and s.endswith(("ia", "ie")):
        s = s[:-1]
    return s or None
