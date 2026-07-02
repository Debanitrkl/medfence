"""Deterministic normalization utilities. Pure functions only — no I/O, no state."""

from __future__ import annotations

import math
import re
import unicodedata
from decimal import Decimal
from typing import Any

_WS = re.compile(r"\s+")


def norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = s.lower()
    s = _WS.sub(" ", s).strip()
    return s


# Unit aliases -> canonical unit. mcg/mg confusion is the #1 dangerous error class,
# so canonicalization must never merge them. Keys are stored norm_text-normalized so
# lookups survive case and micro-sign variation (µ U+00B5 NFKC-folds to μ U+03BC).
_RAW_UNIT_ALIASES = {
    "mg": "mg",
    "mgs": "mg",
    "milligram": "mg",
    "milligrams": "mg",
    "mcg": "mcg",
    "ug": "mcg",
    "µg": "mcg",
    "μg": "mcg",
    "microgram": "mcg",
    "micrograms": "mcg",
    "g": "g",
    "gm": "g",
    "gram": "g",
    "grams": "g",
    "ml": "ml",
    "milliliter": "ml",
    "millilitre": "ml",
    "iu": "iu",
    "units": "iu",
    "unit": "iu",
    "u": "iu",
    "%": "%",
}
UNIT_ALIASES = {norm_text(k): v for k, v in _RAW_UNIT_ALIASES.items()}


def norm_unit(u: str) -> str | None:
    return UNIT_ALIASES.get(norm_text(u))


def try_norm_number(n: object) -> str | None:
    """Canonical decimal string ('500', '0.5', '0.00005') for a finite number,
    or None. Bools are rejected (JSON true/false is not a dose); NaN/inf are
    rejected (fail-closed: an unparseable value must never ground)."""
    if isinstance(n, bool) or not isinstance(n, (int, float, str)):
        return None
    try:
        f = float(n)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    if f == int(f):
        return str(int(f))
    # Decimal(repr(f)) renders shortest-repr floats in plain decimal notation
    # (repr would give '5e-05'-style output, unreadable as audit evidence).
    return format(Decimal(repr(f)), "f")


def norm_number(n: str | float | int) -> str:
    """try_norm_number for values already validated as numeric; raises on junk."""
    s = try_norm_number(n)
    if s is None:
        raise ValueError(f"not a finite number: {n!r}")
    return s


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def similarity(a: str, b: str) -> float:
    """Normalized similarity in [0,1] on normalized text."""
    a, b = norm_text(a), norm_text(b)
    if not a and not b:
        return 1.0
    m = max(len(a), len(b))
    return 1.0 - levenshtein(a, b) / m


_NUM_UNIT = re.compile(r"(\d+(?:\.\d+)?)\s*([a-zA-Zµμ%]+)?")


def find_numbers_with_units(text: str) -> list[dict[str, Any]]:
    """All (number, unit, span) occurrences in source, unit taken from the token
    immediately following the number (possibly attached, e.g. '500mg'). Spans
    index into the ORIGINAL text; a trailing token that is not a recognized unit
    is excluded from the span (unit stays None)."""
    out: list[dict[str, Any]] = []
    for m in _NUM_UNIT.finditer(text):
        num = norm_number(m.group(1))
        unit = norm_unit(m.group(2)) if m.group(2) else None
        end = m.end() if unit is not None else m.end(1)
        out.append({"number": num, "unit": unit, "span": (m.start(), end)})
    return out


def best_window_match(needle: str, haystack: str) -> tuple[float, tuple[int, int], str]:
    """Slide a window of the needle's word-length (±1) over haystack words; return
    (best similarity, char span in haystack, matched text). Deterministic: widths
    are scanned in ascending order and a candidate must be strictly better to
    replace the incumbent, so ties break to the smallest width, then earliest span."""
    n_norm = norm_text(needle)
    n_words = len(n_norm.split())
    words = [(m.group(0), m.start(), m.end()) for m in re.finditer(r"\S+", haystack)]
    if not words or not n_norm:
        return 0.0, (0, 0), ""
    best = (0.0, (0, 0), "")
    for width in sorted({max(1, n_words - 1), n_words, n_words + 1}):
        for i in range(0, len(words) - width + 1):
            start, end = words[i][1], words[i + width - 1][2]
            cand = haystack[start:end]
            sim = similarity(n_norm, cand)
            if sim > best[0]:
                best = (sim, (start, end), cand)
    return best
