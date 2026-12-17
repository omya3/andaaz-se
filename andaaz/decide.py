"""One policy for publishing a number, wherever the number came from.

Before this module there were two of them. `timeline` decided what a live run
could publish, `reconcile` decided what the review fixtures could publish, and
they disagreed: the fixture path knew that an automatic caption is not an
independent witness and the live path did not; the live path had a
corroboration rule for OCR and the fixture path did not. Both were tested, so
both looked correct, and the app shipped the weaker of the two.

Everything here takes readings and returns a decision. It touches no media,
no model and no file, and it never sees a case id, a reference answer or a
dish name - a decision function that can recognise the clip it is scoring is
not deciding anything.

The policy, in order of how much it matters:

1. A number is published only when some source *stated* it. A model
   describing a picture is an observation, never a measurement.
2. Two records of one statement are one witness. An automatic caption of a
   sentence, a second OCR pass over the same pixels and a translation all
   carry their parent's lineage and cannot corroborate it.
3. Shaky readings do not publish. What makes a reading shaky depends on who
   read it: pixels need corroboration across frames, a clean sentence does
   not. There is no universal two-source rule, because one would throw away
   every speech-only and every text-only recipe.
4. Independent witnesses that disagree produce a conflict, not a winner. The
   cook is shown both and asked. Which reading arrived first is not evidence.
5. Nothing is converted across a boundary nobody stated. A spoon may be
   refined into a teaspoon by a source that says so; a teaspoon is never
   coarsened into a spoon, and a katori is never millilitres.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from . import lexicon as L
from . import quantities as Q
from .models import Alternative, Claim, Evidence

# Readers whose output is a guess about pixels rather than a record of
# language. One frame's worth of these is not enough to publish from.
PIXEL_SOURCES = {"overlay", "visual"}

# Flags that describe the reading itself and that nothing can make up for.
# A fraction that may have been lost is lost however many frames agree.
SHAKY_FLAGS = {
    "single_frame", "implausible_value", "possible_fraction_loss",
}

# Flags that mean the reader was unsure of what it was looking at. These are
# answered by corroboration and not by the reader's own opinion: three frames
# that independently produced "JAGGERY - 1 tsp" have settled it, whatever
# Tesseract thought of the character shapes, and Tesseract being 97% certain
# of "174 tsp" settled nothing. Where there is no second frame to ask - a
# sentence heard once - they are all the information there is, and they gate.
CONFIDENCE_FLAGS = {"low_confidence", "shaky_numbers", "model_unsure",
                    "reported_paraphrase"}

# Not the same thing. "Frames disagreed" is a reason to keep the other
# readings where the cook can see them; it is not a reason to withhold a
# number six frames agreed on. Corroboration decides that, not the flag.
DISSENT_FLAGS = {"unstable_numbers"}

# How many frames must read a number the same way before pixels may publish it.
FRAMES_TO_PUBLISH = 2


@dataclass
class Reading:
    """One source's reading of one number, offered for publication."""
    evidence: Evidence
    amount: Q.Amount
    subject: str = ""
    preparation: str = ""
    # Other ways this same record was read, if anyone read it more than once.
    competing: list[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.evidence.id

    @property
    def when(self) -> int:
        return self.evidence.time_ms or 0

    @property
    def witness(self) -> str:
        """What this record is a reading *of*.

        Two records sharing a witness are one statement seen twice, however
        different the two readings look.
        """
        return self.evidence.lineage_id or f"{self.evidence.source}:{self.id}"

    @property
    def is_derived(self) -> bool:
        return self.evidence.is_derived or self.evidence.origin in (
            "automatic", "translation", "dubbed")

    @property
    def from_frames(self) -> bool:
        """Was this read off pixels, by something that counted frames?

        A record that names no frame was not produced that way - a reviewer
        typed it, or a subtitle file carried it - and counting frames for it
        would be counting something that does not exist.
        """
        return bool(self.evidence.source in PIXEL_SOURCES
                    and self.evidence.frame_ids)

    @property
    def corroborated(self) -> bool:
        return self.evidence.numeric_support >= FRAMES_TO_PUBLISH

    @property
    def shaky(self) -> list[str]:
        """Why this reading cannot stand on its own, if it cannot."""
        flags = set(self.evidence.quality_flags) | set(self.amount.flags)
        reasons = sorted(flags & SHAKY_FLAGS)
        if self.from_frames and not self.corroborated:
            reasons.append("number_unconfirmed")
        if not (self.from_frames and self.corroborated):
            reasons += sorted(flags & CONFIDENCE_FLAGS)
            if "number_unconfirmed" in flags and "number_unconfirmed" not in reasons:
                reasons.append("number_unconfirmed")
        return list(dict.fromkeys(reasons))


@dataclass
class Decision:
    """What may be published, and everything needed to argue with it."""
    status: str = "unknown"
    value: Optional[str] = None
    unit: Optional[str] = None
    range: Optional[list[str]] = None
    raw_phrase: Optional[str] = None
    note: str = ""
    evidence_ids: list[str] = field(default_factory=list)
    value_evidence_ids: list[str] = field(default_factory=list)
    unit_evidence_ids: list[str] = field(default_factory=list)
    alternatives: list[Alternative] = field(default_factory=list)
    # Findings worth reporting even though they did not change the value.
    rejected_as_authority: list[str] = field(default_factory=list)
    same_statement: list[list[str]] = field(default_factory=list)
    flag_discrepancy: list[list[str]] = field(default_factory=list)
    less_specific_source: Optional[str] = None
    spoken_unit: Optional[str] = None
    reasons: list[str] = field(default_factory=list)

    @property
    def is_published(self) -> bool:
        return self.status in ("explicit", "confirmed") and (
            self.value is not None or self.range is not None)

    def to_claim(self, kind: str = "quantity", role: str = "ingredient_use",
                 scope: str = "main") -> Claim:
        return Claim(
            kind=kind, raw_phrase=self.raw_phrase, value=self.value,
            unit=self.unit, range=self.range, status=self.status, role=role,
            scope=scope, evidence_ids=list(self.evidence_ids),
            value_evidence_ids=list(self.value_evidence_ids),
            unit_evidence_ids=list(self.unit_evidence_ids),
            alternatives=list(self.alternatives), note=self.note,
        )


# --- helpers ---------------------------------------------------------------

def shown(amount: Q.Amount) -> Optional[str]:
    return "-".join(amount.range) if amount.range else amount.value


def _key(amount: Q.Amount) -> tuple:
    return (shown(amount), amount.unit)


def _alternative(reading: Reading) -> Alternative:
    return Alternative(source_id=reading.id, raw=reading.amount.raw.strip(),
                       value=shown(reading.amount), unit=reading.amount.unit)


def _offer(readings: list[Reading], extra: list[Reading] = ()) -> list[Alternative]:
    """Distinct readable candidates, worst dropped, order stable.

    The cook chooses between numbers, not between nine variations of OCR
    noise, so anything that parses to an amount nobody measures is left out.
    """
    out: list[Alternative] = []
    seen: set[tuple] = set()
    for reading in list(readings) + list(extra):
        amount = reading.amount
        if not amount.is_numeric or "implausible_value" in amount.flags:
            continue
        if _key(amount) in seen:
            continue
        seen.add(_key(amount))
        out.append(_alternative(reading))
        # Other ways this same record was read, kept with its real id.
        for text in reading.competing:
            other = Q.parse(text)
            if not other.is_numeric or "implausible_value" in other.flags:
                continue
            if _key(other) in seen:
                continue
            seen.add(_key(other))
            out.append(Alternative(source_id=reading.id, raw=text.strip(),
                                   value=shown(other), unit=other.unit))
    return out[:4]


def _cluster(readings: list[Reading]) -> list[list[Reading]]:
    """Group readings that say the same thing, however they wrote it.

    Precision refinement joins a cluster: "quarter spoon" and "1/4 tsp" are
    one statement at two levels of detail. Nothing else does - a teaspoon and
    a tablespoon never land together, which is the entire point.
    """
    clusters: list[list[Reading]] = []
    for reading in readings:
        for group in clusters:
            if any(Q.equivalent(reading.amount, held.amount)
                   or Q.compatible_precision(held.amount, reading.amount)
                   or Q.compatible_precision(reading.amount, held.amount)
                   for held in group):
                group.append(reading)
                break
        else:
            clusters.append([reading])
    return clusters


def _most_specific(group: list[Reading]) -> Reading:
    """Within one statement, the reading that says the most.

    A named spoon size beats an unnamed one; beyond that, ties are broken on
    corroboration and then on id, so the answer never depends on arrival
    order.
    """
    def rank(reading: Reading) -> tuple:
        amount = reading.amount
        named_unit = amount.unit is not None and amount.unit not in L.INFORMAL_UNITS
        return (named_unit, amount.unit is not None,
                reading.evidence.numeric_support, reading.evidence.support,
                reading.id)
    return max(group, key=rank)


# --- the decision ----------------------------------------------------------

def decide(readings: list[Reading], *, allow_visual: bool = False) -> Decision:
    """Settle one field across every source that said anything about it."""
    ordered = sorted(readings, key=lambda r: (r.when, r.id))
    decision = Decision(evidence_ids=[r.id for r in ordered])
    if not ordered:
        return decision

    numeric = [r for r in ordered if r.amount.is_numeric]
    vague = [r for r in ordered if r.amount.status == "vague"]

    if not numeric:
        if vague:
            # "Thoda sa" is an answer about quantity. It is not a number and
            # it must reach the screen in the cook's own words.
            decision.status = "vague"
            decision.raw_phrase = vague[0].amount.raw
            decision.evidence_ids = [r.id for r in vague]
            decision.note = "said, but not as a number"
            return decision
        maybe = _near_misses(ordered)
        if maybe:
            # Nothing here reads as a number, but something here reads
            # almost exactly like one. The caption keeps the word it
            # actually had; the cook is offered the reading beside the crop.
            decision.status = "review"
            decision.alternatives = maybe
            decision.reasons = ["near_miss"]
            decision.note = _why(["near_miss"])
            return decision
        decision.status = "unknown"
        decision.unit = next((r.amount.unit for r in ordered
                              if r.amount.unit), None)
        return decision

    # A model describing a picture is not a source for a measurement, however
    # clearly it saw it. It can still be offered as something to check.
    stated = [r for r in numeric if r.evidence.source != "visual"]
    if not stated and not allow_visual:
        decision.status = "review"
        decision.note = "nobody stated this; it was only seen"
        decision.alternatives = _offer(numeric)
        decision.reasons = ["visual_only"]
        return decision
    numeric = stated or numeric

    # One statement read twice is one witness. Keep the best reading of each.
    by_witness: dict[str, list[Reading]] = {}
    for reading in numeric:
        by_witness.setdefault(r_witness(reading), []).append(reading)

    independent: list[Reading] = []
    derived: list[Reading] = []
    for group in by_witness.values():
        originals = [r for r in group if not r.is_derived]
        if originals:
            independent.append(_most_specific(originals))
            derived += [r for r in group if r.is_derived]
        else:
            derived.append(_most_specific(group))

    if not independent:
        # Only a generated caption or a translation carried this number. It
        # is a reading of something we never heard: a proposal, not an amount.
        best = _most_specific(derived)
        decision.status = "review"
        decision.note = "only a derived reading carried this number"
        decision.reasons = ["derived_only"]
        _fill(decision, best)
        decision.value = decision.range = decision.unit = None
        decision.alternatives = _offer(derived)
        decision.evidence_ids = [r.id for r in derived]
        return decision

    firm = [r for r in independent if not r.shaky]
    if not firm:
        decision.status = "review"
        decision.reasons = sorted({f for r in independent for f in r.shaky})
        decision.note = _why(decision.reasons)
        best = _most_specific(independent)
        decision.raw_phrase = best.amount.raw
        # The unit is not what is in doubt. "Whistles" was read clearly and
        # the count was not, and a question that cannot say which setting it
        # is asking about is not much of a question.
        decision.unit = best.amount.unit
        decision.unit_evidence_ids = [best.id] if best.amount.unit else []
        decision.alternatives = _offer(independent, derived)
        return decision

    clusters = _cluster(firm)
    if len(clusters) > 1:
        # Sources that each saw the thing for themselves, disagreeing. There
        # is no tie-break here that is not a coin toss presented as a fact.
        decision.status = "conflict"
        decision.note = "sources disagree and neither is better placed"
        decision.reasons = ["independent_disagreement"]
        decision.alternatives = _offer(
            [_most_specific(c) for c in clusters], derived)
        decision.evidence_ids = [r.id for r in firm]
        return decision

    group = clusters[0]
    chosen = _most_specific(group)
    _fill(decision, chosen)
    decision.status = "explicit"
    if decision.unit is None and chosen.amount.kind == "count":
        # "2 carrots" has no unit word, and the unit is not missing - it is
        # a count of whole things. Leaving it blank reads as an unknown
        # measure, which is a different and worse answer.
        decision.unit = "count"
    decision.evidence_ids = [r.id for r in group]
    decision.value_evidence_ids = [
        r.id for r in group if Q.equivalent(r.amount, chosen.amount)
        or r.amount.value_num == chosen.amount.value_num]
    decision.unit_evidence_ids = [
        r.id for r in group if r.amount.unit == chosen.amount.unit] \
        if chosen.amount.unit else []
    for other in group:
        if other is chosen or other.amount.unit == chosen.amount.unit:
            continue
        # The cook said "quarter spoon"; the label said "1/4 tsp". The spoon
        # size is the label's claim and is recorded as such.
        decision.less_specific_source = other.id
        decision.spoken_unit = other.amount.unit

    _keep_dissent(decision, group, chosen)
    _weigh_derived(decision, derived, chosen)
    return decision


def _keep_dissent(decision: Decision, group: list[Reading],
                  chosen: Reading) -> None:
    """Frames that read the published number differently, kept visible.

    The number stands because enough frames agreed on it. The ones that did
    not are a fact about this reading, and burying them would make a
    corroborated number and a lucky one look identical.
    """
    dissenting = [r for r in group
                  if set(r.evidence.quality_flags) & DISSENT_FLAGS]
    if not dissenting:
        return
    others = [a for a in _offer(group)
              if (a.value, a.unit) != (shown(chosen.amount), chosen.amount.unit)]
    if others:
        decision.alternatives = others
        decision.note = (f"{chosen.evidence.numeric_support} frames read it "
                         f"this way; others disagreed")


def r_witness(reading: Reading) -> str:
    return reading.witness


def _fill(decision: Decision, reading: Reading) -> None:
    amount = reading.amount
    decision.value = amount.value
    decision.range = amount.range
    decision.unit = amount.unit
    decision.raw_phrase = amount.raw
    decision.value_evidence_ids = [reading.id]
    decision.unit_evidence_ids = [reading.id] if amount.unit else []


def _weigh_derived(decision: Decision, derived: list[Reading],
                   chosen: Reading) -> None:
    """What the generated captions made of a line we heard for ourselves.

    A caption generated from speech cannot outvote the speech. It also cannot
    be ignored: when it read a different number, that disagreement is the
    finding, and the amount goes back for review rather than standing on a
    source we now know is contested.
    """
    for candidate in derived:
        if Q.equivalent(candidate.amount, chosen.amount) or \
                Q.compatible_precision(candidate.amount, chosen.amount) or \
                Q.compatible_precision(chosen.amount, candidate.amount):
            pair = sorted([candidate.id, chosen.id])
            if pair not in decision.same_statement:
                decision.same_statement.append(pair)
            continue
        decision.flag_discrepancy.append(
            [candidate.id] + list(decision.evidence_ids))
        decision.rejected_as_authority.append(candidate.id)
        decision.status = "review"
        decision.note = "an automatic caption of this line read a different amount"
        decision.reasons.append("derived_disagreement")


def _near_misses(readings: list[Reading]) -> list[Alternative]:
    """Readings this might have been, if the reader mangled a number word.

    Offered, never published, and labelled with the word that was actually
    on screen, so the cook is choosing between a reading and a reading
    rather than being handed a correction they cannot check.
    """
    import re as _re

    out: list[Alternative] = []
    seen: set[tuple] = set()
    for reading in readings:
        raw = reading.evidence.raw
        for word, number in L.near_word_numbers(raw):
            repaired = _re.sub(_re.escape(word), number, raw, flags=_re.I)
            for amount in Q.scan(repaired):
                if not amount.is_numeric or amount.flags:
                    continue
                key = (shown(amount), amount.unit)
                if key in seen:
                    continue
                seen.add(key)
                # The offered reading carries its unit, because the cook
                # accepting it makes it their statement and a statement
                # that says "half" without saying half of what is not one.
                said = " ".join(x for x in [number, amount.unit] if x)
                out.append(Alternative(
                    source_id=reading.id,
                    raw=f'{said} (the caption reads "{word}")',
                    value=shown(amount), unit=amount.unit))
                break
    return out[:3]


WHY = {
    "near_miss": "a word here reads almost exactly like a number, and the "
                 "reader may have mangled it",
    "number_unconfirmed": "only one frame ever read it that way",
    "unstable_numbers": "frames of this reading disagreed about the digits",
    "low_confidence": "the reader was unsure of the characters",
    "shaky_numbers": "the number was not heard clearly",
    "implausible_value": "the number read back as an amount nobody measures",
    "possible_fraction_loss": "a fraction may have been lost in the reading",
    "model_unsure": "the model said it could not make this out",
    "single_frame": "it was on screen only briefly",
    "reported_paraphrase": "this was reported, not quoted",
    "visual_only": "nobody stated this; it was only seen",
    "derived_only": "only a generated caption carried this number",
    "derived_disagreement": "a generated caption of this line read it differently",
    "independent_disagreement": "two sources disagree and neither is better placed",
}


def _why(reasons: list[str]) -> str:
    said = [WHY[r] for r in reasons if r in WHY]
    return "; ".join(dict.fromkeys(said)) or "the reading was not clear enough"


# --- relevance -------------------------------------------------------------

def is_incidental(text: str) -> bool:
    """Text that is in the picture and has nothing to do with the recipe.

    A sponsor card carries a package weight, a watermark carries a handle,
    and an end card asks you to subscribe. All of them are real text, read
    correctly, about something other than the dish.
    """
    return L.has_any(text, L.INCIDENTAL_MARKERS) is not None


def supports(raw: str, value: Optional[str], unit: Optional[str],
             range_: Optional[list[str]]) -> bool:
    """Does this source text actually carry this number?

    Compared as values, not as strings: a caption reading "half cup" does
    support a published 1/2 cup, because that is a rendering of what it says
    rather than an addition to it. A caption reading "1 tsp" does not support
    2 tsp however the characters line up, and "1 tsp" does not support
    1 tbsp however well the digit matches.
    """
    wanted = [value] if value else list(range_ or [])
    if not wanted:
        return True
    found = Q.scan(raw)
    numbers = set()
    units: set = set()
    for amount in found:
        for piece in ([amount.value] if amount.value else list(amount.range or [])):
            if piece:
                numbers.add(Q.parse(piece).value_num)
                units.add(amount.unit)
    if not all(Q.parse(w).value_num in numbers for w in wanted):
        return False
    # The unit is part of the claim. A source that never mentioned a
    # tablespoon cannot be what a tablespoon was published on.
    if unit and unit not in ("count",) and units and unit not in units:
        return any(u == "spoon" for u in units) and unit in ("tsp", "tbsp")
    return True
