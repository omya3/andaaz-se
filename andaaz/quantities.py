"""Reading amounts out of a phrase, and refusing to when they are not there.

Three rules run this module.

1. The original phrase survives. Everything returned carries `raw`.
2. Nothing is converted across an unstated boundary. A katori is not 150 ml,
   a cup is not 240 g, and a whistle is not four minutes - because nobody
   said so.
3. A reading that is not plausible is not published. "274 tsp" is what the
   pixels gave us; it is not what the cook meant, and the right answer is to
   ask rather than to repair it into something sensible-looking.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Optional

from . import lexicon as L

# Word numbers, longest first so "aadha" is not eaten by "a".
_WORDS = sorted(
    (w for w in L.WORD_NUMBERS if w not in ("a", "an")),
    key=len, reverse=True,
)
# Word numbers must stand alone. Without this guard "consistency" contains
# "ten", "often" contains "ten", and an instruction about the look of a
# mixture turns into a quantity of ten of something.
_WORD_RE = (r"(?<![^\W\d_])(?:"
            + "|".join(re.escape(w) for w in _WORDS)
            + r")(?![^\W\d_])")

_MIXED = r"\d+\s+\d+\s*/\s*\d+"
_FRACTION = r"\d+\s*/\s*\d+"
_DECIMAL = r"\d+(?:\.\d+)?"
_NUMBER = rf"(?:{_MIXED}|{_FRACTION}|{_DECIMAL}|{_WORD_RE})"

# "1/4th", "4th", "1st" - an ordinal suffix stuck to a measurement.
_ORDINAL = r"(?:st|nd|rd|th)\b"

_RANGE_SEP = r"(?:\s*(?:-|–|—|to|or|se|से|~|and)\s*)"

_TOKEN_RE = re.compile(
    rf"(?P<lo>{_NUMBER})(?:{_ORDINAL})?(?:{_RANGE_SEP}(?P<hi>{_NUMBER})(?:{_ORDINAL})?)?",
    re.IGNORECASE,
)

Status = str  # explicit | vague | unknown | review


@dataclass
class Amount:
    raw: str
    value: Optional[str] = None
    unit: Optional[str] = None
    range: Optional[list[str]] = None
    status: Status = "unknown"
    kind: str = "quantity"
    flags: list[str] = field(default_factory=list)
    span: tuple[int, int] = (-1, -1)
    # The number together with its unit word. "1 Kilo carrots" puts the unit
    # between the number and the ingredient, so attaching by distance from
    # the digits alone sends the amount to whatever comes next instead.
    full_span: tuple[int, int] = (-1, -1)
    value_num: Optional[float] = None

    @property
    def is_numeric(self) -> bool:
        return self.value is not None or self.range is not None


def _to_fraction(token: str) -> Optional[Fraction]:
    token = token.strip().lower()
    if token in L.WORD_NUMBERS:
        return Fraction(L.WORD_NUMBERS[token])
    token = token.replace(",", "")
    try:
        if re.fullmatch(_MIXED, token):
            whole, frac = token.split(None, 1)
            return Fraction(int(whole)) + Fraction(frac.replace(" ", ""))
        if re.fullmatch(_FRACTION, token):
            return Fraction(token.replace(" ", ""))
        return Fraction(token)
    except (ValueError, ZeroDivisionError):
        return None


def _render(value: Fraction, source_token: str) -> str:
    """Write the number back the way its source wrote it.

    A cook who said "half" gets 1/2, not 0.5. A label that printed 1.5 gets
    1.5, not 3/2. Neither is more correct; both are less correct than the
    source's own form.
    """
    if value.denominator == 1:
        return str(value.numerator)
    token = source_token.strip().lower()
    wrote_decimal = "." in token
    simple_fraction = value.numerator < value.denominator
    if wrote_decimal or not simple_fraction:
        as_float = float(value)
        text = f"{as_float:.4f}".rstrip("0").rstrip(".")
        # Only use a decimal when it is exact.
        if Fraction(text) == value:
            return text
    return f"{value.numerator}/{value.denominator}"


def _until_next_number(text: str) -> str:
    """The run of text before the next number begins."""
    match = _TOKEN_RE.search(text)
    return text[:match.start()] if match else text


def _after_previous_number(text: str) -> str:
    """The run of text after the last number ends."""
    last = None
    for match in _TOKEN_RE.finditer(text):
        last = match
    return text[last.end():] if last else text


def _unit_near(text: str, start: int, end: int
               ) -> tuple[Optional[str], list[str], tuple[int, int]]:
    """The unit belonging to a number: to its right, else just to its left.

    Also returns where the unit word sits, so callers can treat the number
    and its unit as one thing.
    """
    # A unit never reaches across another number to find its value. In
    # "add onion and 2 tomatoes, cook 10 minutes" the nearest unit word to
    # the 2 is "minutes", and adopting it makes two minutes of tomato.
    right = _until_next_number(text[end:end + 28])
    unit, idx, u_end = L.find_unit(right)
    if unit and idx <= 3:
        return unit, [], (end + idx, end + u_end)
    left_start = max(0, start - 20)
    left = _after_previous_number(text[left_start:start])
    left_start += len(text[left_start:start]) - len(left)
    l_unit, l_idx, l_end = L.find_unit(left)
    if l_unit and len(left) - l_end <= 3:
        return l_unit, ["unit_precedes_value"], (left_start + l_idx, left_start + l_end)
    if l_unit:
        return l_unit, ["unit_distant"], (left_start + l_idx, left_start + l_end)
    if unit:
        return unit, ["unit_distant"], (end + idx, end + u_end)
    return None, [], (-1, -1)


def _kind_for(unit: Optional[str]) -> str:
    if unit in ("min", "sec"):
        return "duration"
    if unit in ("C", "F"):
        return "temperature"
    if unit == "whistle":
        return "setting"
    if unit in (None, "count"):
        return "count"
    return "quantity"


def _check_plausible(value: float, unit: Optional[str], token: str) -> list[str]:
    flags: list[str] = []
    if unit and unit in L.PLAUSIBLE_MAX and value > L.PLAUSIBLE_MAX[unit]:
        flags.append("implausible_value")
    # A three-digit spoon or cup count is the classic OCR failure: a fraction
    # slash read as a digit. Flag it even when the number is below the cap.
    if unit in ("tsp", "tbsp", "spoon", "cup") and value >= 100:
        if "implausible_value" not in flags:
            flags.append("implausible_value")
    if re.fullmatch(r"\d{3,}", token.strip()) and unit in ("tsp", "tbsp", "spoon"):
        flags.append("possible_fraction_loss")
    return flags


def _dedupe(flags: list[str]) -> list[str]:
    seen: list[str] = []
    for f in flags:
        if f not in seen:
            seen.append(f)
    return seen


def scan(text: str) -> list[Amount]:
    """Every numeric amount in `text`, in order."""
    norm = L.normalise(text)
    out: list[Amount] = []
    for match in _TOKEN_RE.finditer(norm):
        lo_token = match.group("lo")
        hi_token = match.group("hi")
        lo = _to_fraction(lo_token)
        if lo is None:
            continue
        # A bare "a"/"one" with no unit and no ingredient is not an amount.
        start, end = match.span()
        unit, unit_flags, unit_span = _unit_near(norm, start, end)
        flags = list(unit_flags)
        full = (min(start, unit_span[0]) if unit_span[0] >= 0 else start,
                max(end, unit_span[1]) if unit_span[1] >= 0 else end)

        if hi_token is not None:
            hi = _to_fraction(hi_token)
            if hi is None or hi <= lo:
                hi = None
            if hi is not None:
                flags += _check_plausible(float(hi), unit, hi_token)
                flags += _check_plausible(float(lo), unit, lo_token)
                out.append(Amount(
                    raw=match.group(0).strip(),
                    range=[_render(lo, lo_token), _render(hi, hi_token)],
                    unit=unit,
                    status="review" if "implausible_value" in flags else "explicit",
                    kind=_kind_for(unit),
                    flags=_dedupe(flags),
                    span=(start, end),
                    full_span=full,
                    value_num=float(lo),
                ))
                continue

        flags += _check_plausible(float(lo), unit, lo_token)
        out.append(Amount(
            raw=match.group(0).strip(),
            value=_render(lo, lo_token),
            unit=unit,
            status="review" if "implausible_value" in flags else "explicit",
            kind=_kind_for(unit),
            flags=_dedupe(flags),
            span=(start, end),
            full_span=full,
            value_num=float(lo),
        ))
    return out


def parse(text: str) -> Amount:
    """The one amount this phrase states, or an honest non-answer."""
    found = scan(text)
    if found:
        return found[0]
    phrase = L.is_vague(text)
    if phrase:
        return Amount(raw=phrase, status="vague", flags=["vague_phrase"])
    return Amount(raw=text.strip(), status="unknown")


def equivalent(a: Amount, b: Amount) -> bool:
    """Same amount, however it was written.

    Units must be identical or both absent. Nothing here converts between
    unit families - a teaspoon and a tablespoon are never equivalent, and
    that is the whole reason this function exists.
    """
    if a.unit != b.unit:
        return False
    if a.range or b.range:
        return a.range == b.range
    if a.value_num is None or b.value_num is None:
        return False
    return abs(a.value_num - b.value_num) < 1e-9


def compatible_precision(coarse: Amount, fine: Amount) -> bool:
    """True when `fine` says the same thing as `coarse`, only more precisely.

    A cook saying "quarter spoon" and a label printing "1/4 tsp" agree. The
    label is allowed to supply the spoon size; the cook never stated one.
    """
    if coarse.value_num is None or fine.value_num is None:
        return False
    if abs(coarse.value_num - fine.value_num) > 1e-9:
        return False
    if coarse.unit == fine.unit:
        return True
    # An unspecified spoon can be refined into a tsp or tbsp, never the reverse.
    return coarse.unit == "spoon" and fine.unit in ("tsp", "tbsp")
