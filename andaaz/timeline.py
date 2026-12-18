"""From a pile of observations to a sequence of things that happened.

This is where the project either keeps its promise or quietly breaks it. The
temptations all live here: to merge two water additions because they share a
name, to let a title card's "15 Mins" become a cooking time, to publish a
number that only one blurry frame ever supported.

Each of those is a line of code that would make the output look better and
be worse. The rules below exist to refuse them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from . import decide as D
from . import lexicon as L
from . import quantities as Q
from .attach import Mention, attach
from .models import (
    Alternative, Claim, Evidence, Event, IngredientUse, Question, Recipe,
    Ingredient, Step, Checkpoint, Run,
)

# Two readings of the same ingredient this close together, in one stage, are
# one addition read twice.
SAME_ADDITION_MS = 3000
# How far from a cue we will look for a frame that shows what it meant.
CHECKPOINT_WINDOW_MS = 3000


def role_of(item: Evidence) -> str:
    """What kind of text this record is, classifying it if nobody has.

    A record can reach here with no role at all - an older saved run, a
    reader that did not tag what it found, a hand-written test record. The
    assembly used to treat an empty role as "fine, assemble it", which is
    the opposite of what not knowing means: a channel watermark arrived
    unclassified and became a recipe step, and because it occupied that
    moment it displaced the pour the camera had actually seen.

    Unknown is not a licence and it is not a death sentence either. It is a
    question, and `tag_role` is what answers it, so an untagged record goes
    through exactly the classification a freshly read one would.
    """
    from . import captions

    return item.role or captions.tag_role(item.raw)


def roles_for(evidence: list[Evidence]) -> dict[str, str]:
    """Every record's role, resolved once for the whole assembly."""
    return {item.id: role_of(item) for item in evidence}


@dataclass
class Section:
    """A stretch of the clip with one job: preview, cooking, or unknown."""
    kind: str
    start_ms: int
    end_ms: int


def sections(evidence: list[Evidence],
             roles: dict[str, str] | None = None) -> list[Section]:
    """Find where the preview ends and the cooking starts.

    The opening of nearly every one of these videos is a title, a shot of the
    finished dish, and a plug for another recipe. None of it is an
    instruction. The boundary is not a fixed number of seconds - it is the
    first moment something is actually added to a pan.
    """
    roles = roles if roles is not None else roles_for(evidence)
    ordered = sorted(evidence, key=lambda e: e.time_ms or 0)
    first_real = None
    for item in ordered:
        role = roles.get(item.id, "")
        if role == "ingredient" and (Q.scan(item.raw) or L.is_vague(item.raw)):
            first_real = item.time_ms or 0
            break
        if role == "action":
            first_real = item.time_ms or 0
            break
    if first_real is None:
        return [Section("unknown", 0, ordered[-1].end_ms or 0 if ordered else 0)]
    end = max((e.end_ms or e.time_ms or 0) for e in ordered) if ordered else 0
    out = []
    if first_real > 0:
        out.append(Section("preview", 0, first_real))
    out.append(Section("cooking", first_real, end))
    return out


def _in_preview(item: Evidence, parts: list[Section]) -> bool:
    time = item.time_ms or 0
    return any(s.kind == "preview" and s.start_ms <= time < s.end_ms for s in parts)


def assign_stages(evidence: list[Evidence], parts: list[Section],
                  roles: dict[str, str] | None = None) -> dict[str, int]:
    """Split the cooking into stages, so repeats stay separate.

    A stage closes when something finishes it - a whistle count, a boil, a
    "mix well". The next thing added starts a new one. This is the only
    reason two water additions four minutes apart survive as two
    instructions: by name alone they are indistinguishable.

    Nothing here knows what dish this is. The boundaries come from the order
    of the observations themselves.
    """
    roles = roles if roles is not None else roles_for(evidence)
    stage_of: dict[str, int] = {}
    stage = 1
    has_ingredient = False
    for item in sorted(evidence, key=lambda e: e.time_ms or 0):
        if _in_preview(item, parts):
            stage_of[item.id] = 0
            continue
        stage_of[item.id] = stage
        role = roles.get(item.id, "")
        if role == "ingredient":
            has_ingredient = True
        elif role in ("setting", "state", "action") and has_ingredient:
            stage += 1
            has_ingredient = False
    return stage_of


# Numbers that describe the step rather than an ingredient, and the role
# each one plays in the schema.
PARAM_ROLE = {
    "duration": "stated_duration",
    "setting": "setting",
    "temperature": "stated_temperature",
}


@dataclass
class _Slot:
    """One moment, with everything every reader said about it.

    Nothing is decided while a slot is being filled. That is the whole
    reason it exists: the old assembly settled each caption's amount as it
    arrived, so a second reading of the same pour a second later could only
    ever confirm the first or be ignored, and which one won depended on
    which was decoded first. Collecting every reading before deciding is
    what lets two sources disagree out loud.
    """
    kind: str                       # "addition" or "instruction"
    stage: int
    start_ms: Optional[int] = None
    end_ms: Optional[int] = None
    records: list[Evidence] = field(default_factory=list)
    order: list[str] = field(default_factory=list)
    readings: dict[str, list[D.Reading]] = field(default_factory=dict)
    preparation: dict[str, str] = field(default_factory=dict)
    params: dict[str, list[D.Reading]] = field(default_factory=dict)
    # Subjects whose name is a guess at a misread word, not something read.
    uncertain: set = field(default_factory=set)

    def note_record(self, item: Evidence) -> None:
        if all(r.id != item.id for r in self.records):
            self.records.append(item)
        when = item.end_ms or item.time_ms
        if when is not None:
            self.end_ms = max(self.end_ms or 0, when)

    def key_for(self, name: str) -> Optional[str]:
        for held in self.order:
            if L.same_subject(held, name):
                return held
        return None

    def note_mention(self, name: str, reading: Optional[D.Reading],
                     preparation: str) -> None:
        key = self.key_for(name)
        if key is None:
            self.order.append(name)
            self.readings[name] = []
            key = name
        else:
            # OCR drops a word off a compound name more often than it
            # invents one, so "DAL" seen beside "TOOR DAL" is the same dal.
            fuller = L.more_specific(key, name)
            if fuller != key:
                self.order[self.order.index(key)] = fuller
                self.readings[fuller] = self.readings.pop(key)
                if key in self.preparation:
                    self.preparation[fuller] = self.preparation.pop(key)
                key = fuller
        if reading is not None:
            self.readings[key].append(reading)
        if preparation and not self.preparation.get(key):
            self.preparation[key] = preparation


# Roles that describe something happening to food. A timer on the counter,
# a channel watermark and a line the cook negated ("don't add sugar") are
# all real text, correctly read, that no step may be built from. An empty
# role is deliberately not in this set: an unclassified record is classified
# first, never waved through.
ASSEMBLED_ROLES = {"ingredient", "ingredient_mention", "action", "state",
                   "setting"}


def _gather(ordered: list[Evidence], stage_of: dict[str, int],
            competing: dict[str, list[str]],
            roles: dict[str, str] | None = None) -> tuple[list[_Slot], list[str]]:
    """Sort every stated observation into the moment it belongs to."""
    roles = roles if roles is not None else roles_for(ordered)
    slots: list[_Slot] = []
    excluded: list[str] = []
    for item in ordered:
        if item.source == "visual":
            continue            # the camera gets its own pass, lower down
        if stage_of.get(item.id, 0) == 0:
            continue            # preview text is a trailer, not a step
        if roles.get(item.id, "") not in ASSEMBLED_ROLES:
            excluded.append(item.id)
            continue
        if "negated" in item.quality_flags:
            # "Don't add sugar" names sugar and adds none. The line stays in
            # evidence; what it must not become is an ingredient.
            excluded.append(item.id)
            continue
        if D.is_incidental(item.raw):
            # A sponsor card's package weight is real text, read correctly,
            # about something other than this dish.
            excluded.append(item.id)
            continue
        stage = stage_of[item.id]
        mentions, leftover = attach(item.raw)
        reads = competing.get(item.id, [])
        if mentions and _about_not_added(item, mentions):
            # "WHISK SMOOTH - dal cooked" names the dal and adds none of it.
            # Something being done to an ingredient already in the pan is an
            # instruction, and turning it into a second addition would put
            # the dal in the recipe twice.
            mentions = []
        guessed = ""
        if not mentions:
            # Nothing we recognise, but an amount and a word that is one or
            # two look-alike characters from an ingredient we know. "1 thsp
            # Desi Chee" is a tablespoon of ghee, and we are not going to
            # say so on our own.
            maybe = _maybe_ingredient(item, leftover)
            if maybe is not None:
                guessed, mentions, leftover = maybe

        slot = (_addition_slot(slots, mentions, item, stage) if mentions
                else _instruction_slot(slots, item, stage))
        if guessed:
            slot.uncertain.add(guessed)
        slot.note_record(item)
        for mention in mentions:
            # A mention with no readable amount still joins the readings, so
            # that the decision can see the words the number should have
            # been in. "ONION - halt, petals" has no number in it and has a
            # word sitting exactly where one belongs.
            amount = mention.amount or Q.Amount(raw=mention.raw_span,
                                                status="unknown")
            slot.note_mention(
                mention.name,
                D.Reading(evidence=item, amount=amount, subject=mention.name,
                          preparation=mention.preparation, competing=reads),
                mention.preparation)
        counted = L.find_unit(item.raw)[0]
        if counted in L.COUNTED_SETTINGS and not any(
                a.kind == "setting" for a in leftover):
            # The setting word was read and its number was not. Dropping the
            # record would delete the pressure stage; keeping it with an
            # empty count keeps the step and asks about the number.
            slot.params.setdefault("setting", []).append(D.Reading(
                evidence=item, subject="setting", competing=reads,
                amount=Q.Amount(raw=item.raw.strip(), unit=counted,
                                kind="setting", status="unknown")))
        for amount in leftover:
            if amount.kind not in PARAM_ROLE:
                # A number with no ingredient and no unit of time is not an
                # amount of anything, and guessing what it measures is how
                # a package weight becomes an ingredient.
                continue
            slot.params.setdefault(amount.kind, []).append(
                D.Reading(evidence=item, amount=amount, subject=amount.kind,
                          competing=reads))
    return slots, excluded


def _about_not_added(item: Evidence, mentions) -> bool:
    """Is this an instruction about an ingredient rather than an addition?

    The test is an amount. A caption that names an ingredient and says how
    much of it is an addition; one that names an ingredient, carries a verb
    and states no amount is something being done to what is already there.
    """
    if any(m.amount is not None and (m.amount.is_numeric
                                     or m.amount.status == "vague")
           for m in mentions):
        return False
    return bool(L.has_any_verb(item.raw, L.ACTION_WORDS)
                or L.has_any_word(item.raw, L.STATE_WORDS))


def _maybe_ingredient(item: Evidence, leftover):
    """An ingredient a couple of bad characters away, offered as a guess.

    Only when there is exactly one candidate, there is an amount for it to
    be an amount of, and the line is not an instruction. One candidate
    matters: two means we cannot tell, and a coin toss is not a reading.
    """
    amounts = [a for a in leftover if a.kind in ("quantity", "count")]
    if not amounts:
        return None
    if L.has_any_verb(item.raw, L.ACTION_WORDS) \
            or L.has_any_word(item.raw, L.STATE_WORDS):
        return None
    candidates = L.near_ingredients(item.raw)
    names = {canon for _word, _alias, canon in candidates}
    if len(names) != 1:
        return None
    word, _alias, canon = candidates[0]
    mention = Mention(name=canon, raw_span=item.raw.strip(),
                      amount=amounts[0],
                      preparation=", ".join(L.preparation_words(item.raw)))
    rest = [a for a in leftover if a is not amounts[0]]
    return f"{canon}|{word}", [mention], rest


def _new_slot(slots: list[_Slot], kind: str, item: Evidence,
              stage: int) -> _Slot:
    slot = _Slot(kind=kind, stage=stage,
                 start_ms=item.start_ms if item.start_ms is not None
                 else item.time_ms)
    slots.append(slot)
    return slot


def _addition_slot(slots: list[_Slot], mentions, item: Evidence,
                   stage: int) -> _Slot:
    """The moment this addition belongs to: an open one, or a new one."""
    when = item.start_ms if item.start_ms is not None else (item.time_ms or 0)
    for slot in reversed(slots):
        if slot.kind != "addition" or slot.stage != stage:
            continue
        if not any(slot.key_for(m.name) for m in mentions):
            continue
        if abs(when - (slot.start_ms or 0)) <= SAME_ADDITION_MS:
            return slot
        # Same ingredient, same stage, but minutes apart: a second addition,
        # and it keeps its own step.
        break
    return _new_slot(slots, "addition", item, stage)


def _instruction_slot(slots: list[_Slot], item: Evidence, stage: int) -> _Slot:
    """One instruction card, however many readers found it."""
    from difflib import SequenceMatcher

    when = item.start_ms if item.start_ms is not None else (item.time_ms or 0)
    for slot in reversed(slots):
        if slot.kind != "instruction":
            continue
        if slot.stage not in (stage, stage - 1):
            continue
        if abs(when - (slot.start_ms or 0)) > SAME_ADDITION_MS:
            continue
        left = L.fold_punctuation(slot.records[0].raw).lower()
        right = L.fold_punctuation(item.raw).lower()
        if SequenceMatcher(None, left, right).ratio() >= 0.7:
            return slot
    return _new_slot(slots, "instruction", item, stage)


def build_events(evidence: list[Evidence],
                 competing: dict[str, list[str]] | None = None) -> list[Event]:
    """One event per thing that happened, in the order it happened."""
    competing = competing or {}
    roles = roles_for(evidence)
    parts = sections(evidence, roles)
    stage_of = assign_stages(evidence, parts, roles)
    ordered = sorted(evidence, key=lambda e: (e.time_ms or 0, e.id))
    slots, _excluded = _gather(ordered, stage_of, competing, roles)

    events: list[Event] = []
    for index, slot in enumerate(slots, start=1):
        event = Event(
            id=f"e{index}",
            action="",
            quote=_longest(slot.records),
            stage=f"stage {slot.stage}",
            start_ms=slot.start_ms,
            end_ms=slot.end_ms,
            evidence_ids=[r.id for r in slot.records],
        )
        for name in slot.order:
            decision = D.decide(slot.readings.get(name, []))
            claim = decision.to_claim(kind=_claim_kind(decision),
                                      role="ingredient_use")
            read_as = next((g.split("|", 1)[1] for g in slot.uncertain
                            if g.split("|", 1)[0] == name), "")
            if read_as:
                # We are guessing what this is. An amount of something we
                # cannot name is not a measurement of anything.
                claim.status = "review"
                claim.value = claim.range = None
                claim.note = (f'the card reads "{read_as}", which may be '
                              f'{name}')
            use = IngredientUse(
                name=name,
                use_id=f"{event.id}u{len(event.uses) + 1}",
                amount=claim,
                identity_status="uncertain" if read_as else "stated",
                name_evidence_ids=_who_named(slot.records, name),
                preparation=slot.preparation.get(name, ""),
                event_id=event.id,
            )
            event.uses.append(use)
        for kind in ("setting", "temperature", "duration"):
            if kind not in slot.params:
                continue
            decision = D.decide(slot.params[kind])
            claim = decision.to_claim(kind=kind, role=PARAM_ROLE[kind])
            if kind == "setting" and claim.status == "unknown" \
                    and claim.unit in L.COUNTED_SETTINGS:
                claim.status = "review"
                claim.note = "the setting was on screen and the count was not"
            elif kind == "setting" and not claim.note:
                claim.note = "a count, not a duration - it is never minutes"
            event.parameters.append(claim)
        if not event.uses and _is_instruction(slot):
            event.order_flags = ["needs_view"]
        event.action = instruction_for(event)
        events.append(event)

    _add_visible_actions(events, ordered, stage_of)
    events = sorted(events, key=lambda e: (e.start_ms or 0, e.id))
    assign_components(events, component_headings(evidence, roles, stage_of))
    return events


def _claim_kind(decision: D.Decision) -> str:
    return "quantity"


def _longest(records: list[Evidence]) -> str:
    """The fullest reading of this card, kept as a quotation and nothing more."""
    return max((r.raw for r in records), key=len, default="").strip()


def _who_named(records: list[Evidence], name: str) -> list[str]:
    found = [r.id for r in records
             if any(n == name for n, _s, _e in L.find_ingredients(r.raw))]
    return found or [r.id for r in records][:1]


def _is_instruction(slot: _Slot) -> bool:
    text = slot.records[0].raw if slot.records else ""
    return bool(L.has_any_verb(text, L.ACTION_WORDS)
                or L.has_any_word(text, L.STATE_WORDS))


# --- writing the step down -------------------------------------------------

def instruction_for(event: Event) -> str:
    """The sentence a reader sees, assembled from fields that have evidence.

    Nothing a model wrote reaches this string, and neither does a number we
    declined to publish. An on-screen card whose count we could not read
    keeps its words and loses its digits, because a step that says "whistle"
    is useful and a step that says "4 whistles" when nobody could read the 4
    is the one failure this project cannot live with.
    """
    if event.uses:
        return _phrase(event)
    allowed, superseded = _settled(event)
    base = _safe_text(event.quote, allowed, superseded)
    already = {(D.shown(a), a.unit) for a in Q.scan(base)}
    extras = []
    for parameter in event.parameters:
        if not parameter.is_published:
            continue
        shown = "-".join(parameter.range) if parameter.range else parameter.value
        if (shown, parameter.unit) in already:
            # The card already says it, in its own words. "FIVE WHISTLE
            # (5 whistle)" is the same fact twice.
            continue
        extras.append(_rendered(parameter))
    if extras:
        base = f"{base} ({', '.join(extras)})".strip()
    return base or "step"


def _settled(event: Event) -> tuple[set[str], set[str]]:
    """Numbers this event may show, and units whose number is now settled."""
    allowed: set[str] = set()
    superseded: set[str] = set()
    for claim in list(event.parameters) + [u.amount for u in event.uses]:
        if not claim.is_published:
            continue
        allowed.add("-".join(claim.range) if claim.range else claim.value)
        if claim.unit:
            superseded.add(claim.unit)
    return allowed, superseded


def _rendered(claim: Claim) -> str:
    value = "-".join(claim.range) if claim.range else claim.value
    unit = claim.unit if claim.unit not in (None, "count") else ""
    return " ".join(x for x in [value, unit] if x)


def _safe_text(raw: str, allowed: set[str], superseded: set[str]) -> str:
    """The card's own words, with every number we did not publish removed.

    A number is dropped silently when the field it belonged to has since been
    settled - the settled value is shown instead, and leaving the old one
    beside it would just be two answers. Otherwise it leaves a dash, so the
    reader can see that something was there and that we could not read it.
    """
    text = L.normalise(raw)
    out: list[str] = []
    cursor = 0
    for amount in Q.scan(text):
        start, end = amount.span
        if start < cursor:
            continue
        if D.shown(amount) in allowed:
            continue
        out.append(text[cursor:start])
        out.append("" if amount.unit in superseded else "\u2014")
        cursor = end
    out.append(text[cursor:])
    return re.sub(r"\s+", " ", "".join(out)).strip(" .,-")


ADDING = ["add", "adding", "pour", "pouring", "sprinkle", "sprinkling",
          "drop", "dropping", "put", "putting", "tip", "tipping"]


# A heading has to be followed by something, or it is not a heading. Within
# this long, and at least one ingredient card.
COMPONENT_LOOKAHEAD_MS = 60_000


# A heading has to read like words. "recipe Is c" contains "recipe" and is
# a bad read of something else.
HEADING_WORDS = 2
HEADING_WORD_LEN = 3


def component_headings(evidence: list[Evidence],
                       roles: dict[str, str] | None = None,
                       stage_of: dict[str, int] | None = None
                       ) -> list[tuple[int, str]]:
    """Cards that announce a separate preparation, in time order.

    A long video often makes two things: the dish, and something that goes
    into it. The sambar video cooks a sambar for two and a half minutes and
    then starts making the masala powder from scratch - 100 g of dried red
    chilli, which is right for the powder and alarming in the sambar.
    Presenting them as one sequence is not a wrong number, it is a wrong
    recipe.

    A heading names a kind of preparation, carries no amount and no verb,
    and is followed by ingredients. Nothing here knows a dish name.
    """
    roles = roles if roles is not None else roles_for(evidence)
    if stage_of is None:
        parts = sections(evidence, roles)
        stage_of = assign_stages(evidence, parts, roles)
    ordered = sorted(evidence, key=lambda e: (e.time_ms or 0, e.id))
    found: list[tuple[int, str]] = []
    for item in ordered:
        if item.source == "visual":
            continue
        if stage_of.get(item.id, 0) == 0:
            # Opening titles name the dish and whatever else the channel
            # wants to advertise. They head nothing.
            continue
        marker = L.has_any_word(item.raw, L.COMPONENT_MARKERS)
        if not marker:
            continue
        words = [w for w in L.fold_punctuation(item.raw).split()
                 if len(w) >= HEADING_WORD_LEN and not any(c.isdigit() for c in w)]
        if len(words) < HEADING_WORDS:
            continue
        if L.find_ingredients(item.raw):
            # "Cardamom Powder" is a thing you add, not a thing you make.
            # A heading names a kind of preparation and no ingredient we
            # know; that is what keeps "powder" from swallowing every
            # ground spice in the lexicon.
            continue
        mentions, leftover = attach(item.raw)
        if any(m.amount is not None and m.amount.is_numeric for m in mentions) \
                or leftover:
            continue        # it carries an amount, so it is an ingredient card
        if L.has_any_verb(item.raw, L.ACTION_WORDS) \
                or L.has_any_word(item.raw, L.STATE_WORDS):
            continue        # it tells you to do something, so it is a step
        when = item.time_ms or 0
        follows = [o for o in ordered
                   if (o.time_ms or 0) > when
                   and (o.time_ms or 0) - when <= COMPONENT_LOOKAHEAD_MS
                   and roles.get(o.id) == "ingredient"]
        if not follows:
            continue        # a heading with nothing under it heads nothing
        name = " ".join(item.raw.split())
        if found and when - found[-1][0] < SAME_ADDITION_MS:
            continue        # one heading read twice
        found.append((when, name))
    return found


def assign_components(events: list[Event],
                      headings: list[tuple[int, str]]) -> None:
    """Label each step with the preparation it belongs to.

    Chronology is untouched: the steps stay in the order they happened and
    keep their own timestamps. This only says which of the things being made
    each one is part of.
    """
    if not headings:
        return
    for event in events:
        when = event.start_ms or 0
        current = ""
        for start, name in headings:
            if when >= start:
                current = name
        event.component = current


def _add_visible_actions(events: list[Event], ordered: list[Evidence],
                         stage_of: dict[str, int]) -> None:
    """Make steps out of what was only ever seen.

    A silent video with no captions still has a recipe in it - someone is
    doing things to food in a visible order. Refusing to report that because
    nobody said anything is as wrong as inventing the words they did not say.

    What these steps may not do is name things. A model watching a clear
    liquid go into a pot of yellow grains will say "water", because that is
    what it usually is. It is a reasonable guess and it is still a guess, so
    it goes to the cook as a question and never into the step.
    """
    confirmed = _named_in_words(ordered)
    seen: list[Evidence] = []
    for item in ordered:
        if item.source != "visual" or item.time_ms is None:
            continue
        if L.has_any_verb(item.raw, L.ACTION_WORDS) is None:
            continue
        if any(_covers(event, item.time_ms) for event in events):
            continue
        if any(_same_description(item.raw, earlier.raw)
               and abs((item.time_ms or 0) - (earlier.time_ms or 0)) <= SAME_ADDITION_MS
               for earlier in seen):
            continue
        # A shot of the finished dish over the opening titles is not a step,
        # whoever noticed it. The preview rule applies to the camera exactly
        # as it applies to the captions.
        stage = stage_of.get(item.id, 1)
        if stage == 0:
            continue
        seen.append(item)
        unconfirmed = [name for name, _s, _e in L.find_ingredients(item.raw)
                       if name not in confirmed]
        event = Event(
            id=f"v{len(events) + 1}",
            action=_neutralise(item.raw, unconfirmed),
            stage=f"stage {stage}",
            start_ms=item.start_ms or item.time_ms,
            end_ms=item.end_ms or item.time_ms,
            evidence_ids=[item.id],
            order_flags=["visual_only", "needs_view"],
        )
        if unconfirmed and L.has_any_verb(item.raw, ADDING):
            # Something went in and we do not know what. That is a fact
            # worth recording, and a question worth asking.
            event.uses.append(IngredientUse(
                name="not identified",
                use_id=f"{event.id}u{len(event.uses) + 1}",
                identity_status="unknown",
                amount=Claim(status="unknown", role="ingredient_use",
                             evidence_ids=[item.id],
                             note="nothing stated what this was"),
                name_evidence_ids=[item.id],
                event_id=event.id,
            ))
        events.append(event)


def _named_in_words(ordered: list[Evidence]) -> set[str]:
    """Ingredients some source actually stated, rather than recognised by sight."""
    named: set[str] = set()
    for item in ordered:
        if item.source == "visual":
            continue
        named.update(name for name, _s, _e in L.find_ingredients(item.raw))
    return named


def _covers(event: Event, when: int) -> bool:
    start = (event.start_ms or 0) - VIEW_WINDOW_MS
    end = (event.end_ms or event.start_ms or 0) + VIEW_WINDOW_MS
    return start <= when <= end


def _same_description(left: str, right: str) -> bool:
    from difflib import SequenceMatcher
    return SequenceMatcher(None, L.fold_punctuation(left).lower(),
                           L.fold_punctuation(right).lower()).ratio() >= 0.8


def _neutralise(text: str, unconfirmed: list[str]) -> str:
    """Take the guessed names back out of the sentence.

    The model's own words survive as evidence and are shown beside the step.
    What must not survive is an unconfirmed identity written into the
    instruction itself, where a reader has no way to tell it apart from
    something the cook said.
    """
    if not unconfirmed:
        return text.strip()
    folded = text
    for name in unconfirmed:
        for alias in sorted(L.INGREDIENTS.get(name, [name]), key=len, reverse=True):
            folded = re.sub(rf"(?<![\w]){re.escape(alias)}(?![\w])",
                            "something", folded, flags=re.I)
    return re.sub(r"\s+", " ", folded).strip()


def _same_moment(events: list[Event], item: Evidence, stage: int) -> Event | None:
    """Is this instruction one we already have?

    The same "FIVE WHISTLE" card read by Tesseract and by a model, or caught
    in two sampled frames, is one instruction. Counting it twice would put
    two pressure stages in a recipe that has one.
    """
    from difflib import SequenceMatcher

    when = item.start_ms or 0
    for event in reversed(events):
        if event.stage not in (f"stage {stage}", f"stage {stage - 1}"):
            continue
        if event.uses:
            continue
        gap = abs(when - (event.start_ms or 0))
        if gap > SAME_ADDITION_MS:
            continue
        left = L.fold_punctuation(event.action).lower()
        right = L.fold_punctuation(item.raw).lower()
        if SequenceMatcher(None, left, right).ratio() >= 0.7:
            return event
    return None


def _same_addition(events: list[Event], name: str, item: Evidence,
                   stage: int) -> Event | None:
    for event in reversed(events):
        if event.stage != f"stage {stage}":
            continue
        if not any(L.same_subject(use.name, name) for use in event.uses):
            continue
        gap = abs((item.start_ms or 0) - (event.start_ms or 0))
        if gap <= SAME_ADDITION_MS:
            return event
        # Same ingredient, same stage, but minutes apart: that is a second
        # addition and it keeps its own event.
        return None
    return None


VIEW_WINDOW_MS = 2500


def attach_views(events: list[Event], evidence: list[Evidence]) -> None:
    """Hang what the camera showed on the step it belongs to.

    These do not become steps of their own. A description every two seconds
    would bury the recipe in sixty near-identical observations; attached to
    the step they describe, the same text tells a reader what the pan should
    look like at that moment.

    A view supports an action. It never supplies a name or a number - that
    line is enforced in validate.py, not here.
    """
    views = [e for e in evidence if e.source == "visual" and e.time_ms is not None]
    if not views or not events:
        return
    for view in views:
        when = view.time_ms
        inside = [e for e in events
                  if (e.start_ms or 0) - VIEW_WINDOW_MS <= when
                  <= (e.end_ms or e.start_ms or 0) + VIEW_WINDOW_MS]
        if not inside:
            continue
        closest = min(inside, key=lambda e: abs((e.start_ms or 0) - when))
        if view.id not in closest.evidence_ids:
            closest.evidence_ids.append(view.id)


def best_view_time(event: Event, evidence: list[Evidence]) -> Optional[int]:
    """When to grab the photo for this step, given what the model described.

    Prefer a moment something is visibly happening over the arithmetic
    midpoint of a caption. A frame the model described as a person doing
    something is a better picture of a step than whatever the middle of the
    caption happened to land on.
    """
    middle = int(((event.start_ms or 0)
                  + (event.end_ms or event.start_ms or 0)) / 2)
    nearby = [
        e for e in evidence
        if e.source == "visual" and e.time_ms is not None
        and abs(e.time_ms - middle) <= CHECKPOINT_WINDOW_MS
        and L.has_any_verb(e.raw, L.ACTION_WORDS) is not None
    ]
    if not nearby:
        return None
    return min(nearby, key=lambda e: abs(e.time_ms - middle)).time_ms


def use_key(use: IngredientUse) -> str:
    """What a question calls this use.

    The id when there is one, the name when there is not. A run saved
    before uses had ids still has questions pointing at names, and those
    have to keep working.
    """
    return use.use_id or use.name


def _stamp(when: Optional[int]) -> str:
    when = when or 0
    return f"{when // 60000}:{(when // 1000) % 60:02d}"


def _field_id(field_path: str) -> str:
    """A question's id follows its field, not the order it was found in.

    A rerun that finds one more caption must not renumber every question, or
    the answers the cook already gave would land on the wrong fields.
    """
    return "q-" + re.sub(r"[^a-z0-9]+", "-", field_path.lower()).strip("-")


def questions_for(events: list[Event], evidence: list[Evidence],
                  limit: Optional[int] = None) -> list[Question]:
    """Turn what we could not settle into things worth asking.

    Everything unsettled is returned, ordered by how much the answer changes:
    not knowing what went into the pan beats not knowing how much of it, and
    both beat a cooker setting. The caller decides how many to show at once;
    nothing is dropped here, because a question that is never asked is a gap
    nobody can close.
    """
    by_id = {item.id: item for item in evidence}
    found: list[tuple[int, Question]] = []

    def when_of(ids: list[str]) -> Optional[int]:
        for source_id in ids:
            record = by_id.get(source_id)
            if record is not None and record.time_ms is not None:
                return record.time_ms
        return None

    for event in events:
        for use in event.uses:
            if use.identity_status == "unknown":
                found.append(_what_went_in(event, use, by_id))
                continue
            if use.identity_status == "uncertain":
                found.append(_is_it(event, use, by_id, when_of))
                continue
            if use.amount.status not in ("review", "conflict"):
                continue
            sources = use.amount.evidence_ids
            path = f"{event.id}.uses.{use_key(use)}.amount"
            found.append((
                50 + len(use.amount.alternatives),
                Question(
                    id=_field_id(path), field_path=path,
                    prompt=f"At {_stamp(when_of(sources))}, how much {use.name}?",
                    options=use.amount.alternatives,
                    source_ids=sources, why=use.amount.note,
                ),
            ))
        for parameter in event.parameters:
            if parameter.status not in ("review", "conflict"):
                continue
            sources = parameter.evidence_ids
            path = f"{event.id}.parameters.{parameter.kind}"
            found.append((
                20 + len(parameter.alternatives),
                Question(
                    id=_field_id(path), field_path=path,
                    prompt=f"At {_stamp(when_of(sources))}, "
                           f"{_ask_about(parameter)}",
                    options=parameter.alternatives,
                    source_ids=sources, why=parameter.note,
                ),
            ))

    for name in dict.fromkeys(e.component for e in events if e.component):
        first = min((e for e in events if e.component == name),
                    key=lambda e: e.start_ms or 0)
        path = f"component.{name}"
        found.append((
            90,     # just below an unknown ingredient, above a shaky number
            Question(
                id=_field_id(path), field_path=path,
                prompt=f"At {_stamp(first.start_ms)}, does a separate "
                       f"preparation start here?",
                options=[Alternative(source_id="", raw=f"yes, {name}",
                                     value=name),
                         Alternative(source_id="", raw="no, same recipe",
                                     value="")],
                source_ids=list(first.evidence_ids[:1]),
                why="a card here names a preparation rather than a step",
            ),
        ))

    found.sort(key=lambda pair: (-pair[0], pair[1].id))
    questions = [question for _weight, question in found]
    return questions[:limit] if limit else questions


def carry_answers(previous: list[Question],
                  fresh: list[Question]) -> list[Question]:
    """Keep what the cook already told us when the questions are rebuilt.

    Question ids follow their field, so a rerun that reads one more caption
    does not renumber the rest and the answers stay on the fields they were
    given for.
    """
    answered = {q.id: q for q in previous if q.response is not None}
    out = []
    for question in fresh:
        held = answered.pop(question.id, None)
        if held is not None:
            question.response = held.response
            question.history = list(held.history)
        out.append(question)
    # An answered question whose field no longer exists still happened.
    return out + list(answered.values())


def _is_it(event: Event, use: IngredientUse, by_id: dict,
           when_of) -> tuple[int, Question]:
    """Ask whether a word we could not read is the ingredient it resembles.

    The name came from the shape of the characters, not from reading them,
    so it is a question before it is anything else. Until it is answered the
    step names the guess and measures nothing.
    """
    sources = use.name_evidence_ids
    record = by_id.get(sources[0]) if sources else None
    read_as = record.raw.strip() if record is not None else ""
    path = f"{event.id}.uses.{use_key(use)}.name"
    return (
        95,     # below "we have no idea", above a disputed number
        Question(
            id=_field_id(path), field_path=path,
            prompt=f"At {_stamp(when_of(sources))}, the card reads "
                   f"\u201c{read_as}\u201d. Is that {use.name}?",
            options=[Alternative(source_id=sources[0] if sources else "",
                                 raw=f"yes, {use.name}", value=use.name)],
            source_ids=sources, why=use.amount.note,
        ),
    )


def _ask_about(parameter: Claim) -> str:
    """The question a setting actually raises, in the cook's terms."""
    if parameter.unit == "whistle":
        return "how many whistles?"
    if parameter.kind == "duration":
        return "how long?"
    if parameter.kind == "temperature":
        return "what temperature?"
    return "what setting was this?"


def _what_went_in(event: Event, use: IngredientUse,
                  by_id: dict) -> tuple[int, Question]:
    """Ask what the camera saw going in, offering the guess as a guess.

    The model's reading is worth putting in front of the cook - it is often
    right, and they can settle it in a second. It is labelled as a guess and
    it stays out of the recipe until they do.
    """
    sources = use.name_evidence_ids
    record = by_id.get(sources[0]) if sources else None
    when = record.time_ms if record else event.start_ms
    guesses: list[Alternative] = []
    if record is not None:
        for name, _start, _end in L.find_ingredients(record.raw):
            if any(option.value == name for option in guesses):
                continue
            guesses.append(Alternative(source_id=record.id, raw=name, value=name))
    path = f"{event.id}.uses.{use_key(use)}.name"
    return (
        # Ranked above a disputed number: not knowing what went in matters
        # more than not knowing how much of it.
        99,
        Question(
            id=_field_id(path), field_path=path,
            prompt=f"At {_stamp(when)}, what went into the pan?",
            options=guesses[:3], source_ids=sources,
        ),
    )


def classify_result(events: list[Event], evidence: list[Evidence],
                    duration_ms: int | None,
                    branches: dict | None = None) -> tuple[str, str]:
    """How finished is this, honestly?

    A result is only a draft when every stream was actually examined. A clip
    whose audio nobody listened to may have had the quantities said out loud,
    and calling what we got a finished draft would be a claim about a stream
    we never opened.
    """
    unseen = _streams_not_examined(branches or {})
    # Text that is in the picture and has nothing to do with the dish is not
    # something we found; it is something we read and set aside. A clip whose
    # only legible text is a channel watermark has given us nothing, and
    # calling that "here is what was legible" promises notes worth having.
    usable = [item for item in evidence
              if item.source == "visual" or role_of(item) in ASSEMBLED_ROLES]
    if not usable:
        if unseen:
            return "insufficient", (
                "nothing about cooking was found in what we did read, and "
                + _list(unseen))
        return "insufficient", "nothing legible was found in the parts we could read"
    if not events:
        return "notes", "text was readable, but none of it described a step"

    additions = [e for e in events if e.uses]
    visible_only = [e for e in events if "visual_only" in e.order_flags]
    if not additions:
        if visible_only:
            return "partial", ("we could see what was being done but nothing "
                               "said what went in")
        return "notes", "actions were visible but nothing was identifiably added"
    if additions and all(u.identity_status == "unknown"
                         for e in additions for u in e.uses):
        return "partial", ("we could see what was being done but nothing "
                           "said what went in")

    unresolved = sum(1 for e in events for u in e.uses
                     if u.amount.status in ("review", "conflict"))
    # A clip that ends on an ingredient going into a pan has not shown us the
    # end of the dish, and we must not write one.
    last = max(events, key=lambda e: e.end_ms or 0)
    ends_mid_step = bool(
        duration_ms and last.uses and (last.end_ms or 0) >= duration_ms - 5000
    )
    if ends_mid_step:
        return "partial", "the clip ends while an ingredient is still going in"
    measured = sum(1 for e in events for u in e.uses
                   if u.amount.status in ("explicit", "confirmed", "vague"))
    if not measured:
        # Things went into a pan and nothing we could read said how much of
        # any of them. That is a fragment of a recipe, not a draft of one.
        return "partial", ("ingredients were named but nothing said how much "
                           "of any of them")
    if unresolved:
        return "partial", f"{unresolved} quantities still need checking"
    if unseen:
        return "partial", _list(unseen)
    return "draft", ""


# What each stream would have told us, said as a gap rather than a state.
MISSED = {
    "speech": "nobody listened to the audio",
    "subtitle": "no subtitle track was read",
    "overlay": "the text in the picture was not read",
    "vision": "nobody looked at the pictures",
}


def _streams_not_examined(branches: dict) -> list[str]:
    """Streams that were never actually inspected, however they got that way."""
    out = []
    for name, status in branches.items():
        state = getattr(status, "state", status)
        if state in ("skipped", "unavailable", "failed"):
            out.append(MISSED.get(name, f"{name} was not read"))
    return out


def _list(gaps: list[str]) -> str:
    if len(gaps) == 1:
        return gaps[0]
    return ", ".join(gaps[:-1]) + " and " + gaps[-1]


def to_recipe(run: Run, title: str = "") -> Recipe:
    """Project events into the recipe view the app already knows how to draw.

    The projection is lossy on purpose. `explicit` and `confirmed` become
    "stated"; vague, review, conflict and unknown all become "unknown" with
    an empty amount, because the old schema has no way to say "we read
    something and did not believe it", and inventing one here would put a
    number on screen that no source supports.
    """
    recipe = Recipe(title=title or "Recipe from the video",
                    source_video=run.source_video)
    seen: set[tuple[str, str]] = set()
    for event in run.events:
        for use in event.uses:
            key = (use.name, event.stage)
            if key in seen:
                continue
            seen.add(key)
            amount = use.amount
            if amount.status in ("explicit", "confirmed"):
                shown = " ".join(x for x in [
                    "-".join(amount.range) if amount.range else amount.value,
                    amount.unit if amount.unit not in (None, "count") else "",
                ] if x).strip()
                confidence = "stated"
            else:
                shown = None
                confidence = "unknown"
            # A rejected reading is not a quotation. Printing "174 tsp" under
            # "she said" would put the number back on screen in the one place
            # a reader trusts most, with the cook's name attached to it. The
            # candidates live in the question instead, next to the crop.
            said = amount.raw_phrase if amount.status in (
                "explicit", "confirmed", "vague") else ""
            note = amount.note
            if use.preparation:
                note = (note + "; " if note else "") + use.preparation
            if use.identity_status != "stated":
                # The candidate belongs in the note, labelled, not in the
                # name field that a reader takes for the ingredient.
                shown, confidence = None, "unknown"
                guess = ("nobody has confirmed what this is"
                         if use.name and use.name != "not identified"
                         else "nothing said what this was")
                if guess not in note:
                    note = (note + "; " if note else "") + guess
            recipe.ingredients.append(Ingredient(
                name=display_name(use),
                said=said or "",
                amount=shown,
                confidence=confidence,
                note=note,
            ))

    number = 0
    for event in run.events:
        number += 1
        checkpoints = []
        if event.checkpoint_frame_id in run.photos:
            checkpoints.append(Checkpoint(
                t_seconds=(event.start_ms or 0) / 1000,
                cue=event.action,
                look_for="what the pan looked like here",
                image_path=run.photos[event.checkpoint_frame_id],
            ))
        recipe.steps.append(Step(
            number=number,
            instruction=_phrase(event),
            t_seconds=(event.start_ms or 0) / 1000,
            checkpoints=checkpoints,
        ))
    return recipe


# What an ingredient is called before anyone has confirmed what it is.
UNIDENTIFIED = "an unidentified ingredient"


def display_name(use: IngredientUse) -> str:
    """What to call this on any surface a reader sees.

    A candidate is not a name. "Add ghee" is an instruction; the card
    actually read "1 thsp Desi Chee" and ghee is our guess at it, so saying
    "Add ghee" hands the reader a guess in the grammatical form of a fact.
    Until someone confirms it, this is an unidentified ingredient and the
    candidate lives in the question, where it is labelled as a candidate.

    The name itself is untouched: it stays on the use as the key the
    question, the evidence and the correction history are all hung from.
    """
    if use.identity_status == "stated":
        return use.name
    return UNIDENTIFIED


def _phrase(event: Event) -> str:
    """Short, template-built, and never a free completion.

    Anything a model writes here is unsourced by construction, so nothing
    does. The sentence is assembled out of fields that each have evidence
    behind them.
    """
    if not event.uses:
        return event.action
    parts = []
    for use in event.uses:
        amount = use.amount
        name = display_name(use)
        if use.identity_status != "stated":
            # Nothing is measured for something nobody has identified, so
            # there is no amount to render beside it either.
            parts.append(f"{name} (needs checking)")
            continue
        if amount.status in ("explicit", "confirmed"):
            parts.append(" ".join(x for x in [_rendered(amount), name] if x))
        elif amount.status == "vague":
            parts.append(f"{amount.raw_phrase} {name}")
        elif amount.status == "conflict":
            parts.append(f"{name} (two readings disagree)")
        else:
            parts.append(f"{name} (amount not settled)")
    said = "Add " + ", ".join(parts)
    settings = [_rendered(p) for p in event.parameters if p.is_published]
    return f"{said}, {', '.join(settings)}" if settings else said


def _target(run: Run, field_path: str):
    """What this question is about, or None. Changes nothing.

    Resolution happens before any of it is written down, because a lookup
    that fails must leave no trace: an answer recorded against a field we
    could not find is a correction history that says the cook renamed
    something they did not rename.

    A use is matched on its stable id, and on its name as well, because a
    run saved before uses had ids has questions that point at names.
    """
    parts = field_path.split(".")
    if field_path.startswith("component."):
        return ("component", field_path.split(".", 1)[1], None)
    if len(parts) == 4 and parts[1] == "uses":
        event_id, _, key, what = parts
        for event in run.events:
            if event.id != event_id:
                continue
            for use in event.uses:
                if key in (use.use_id, use.name):
                    return (what, event, use)
        return None
    if len(parts) == 3 and parts[1] == "parameters":
        event_id, _, kind = parts
        for event in run.events:
            if event.id != event_id:
                continue
            for parameter in event.parameters:
                if parameter.kind == kind:
                    return ("parameter", event, parameter)
    return None


def answer(run: Run, question_id: str, choice: Optional[Alternative],
           note: str = "") -> bool:
    """Record the cook's answer to one open question.

    The reading they picked becomes a claim of theirs, with its own evidence
    record. Nothing is overwritten: the original sources stay, the readings
    they rejected stay as alternatives, and the edit history keeps every
    answer they have given, so a second thought is visible as a second
    thought rather than replacing the first silently.

    Every surface is rebuilt from the changed field afterwards - the step
    text, the recipe view and the download all read from the same claim, so
    there is nowhere for a stale number to survive.
    """
    question = next((q for q in run.questions if q.id == question_id), None)
    if question is None:
        return False
    found = _target(run, question.field_path)
    if found is None:
        return False

    kind, first, second = found
    if kind == "component":
        keep = choice.value if choice is not None else ""
        for event in run.events:
            if event.component == first:
                event.component = keep
        _remember(run, question, choice)
        return True

    user_id = _remember(run, question, choice)
    event = first
    if kind == "name":
        use = second
        if choice is not None:
            use.name = choice.value or choice.raw
            use.identity_status = "stated"
            use.name_evidence_ids = list(dict.fromkeys(
                use.name_evidence_ids + [user_id]))
    elif kind == "amount":
        _settle(second.amount, choice, user_id, note)
    else:
        _settle(second, choice, user_id, note)
    event.action = instruction_for(event)
    _recheck(run)
    return True


def _remember(run: Run, question: Question,
              choice: Optional[Alternative]) -> str:
    """Write the answer down: an evidence record of theirs, and the history."""
    said = choice.raw if choice else "left unknown"
    user_id = f"u{len([e for e in run.evidence if e.source == 'user']) + 1}"
    run.evidence.append(Evidence(
        id=user_id, source="user", raw=said,
        lineage_id=f"user:{question.id}",
        anchor_ms=_anchor_of(run, question),
        origin="original", role="confirmation", reader="user",
    ))
    question.response = choice.raw if choice else None
    question.history.append(said)
    return user_id


def _recheck(run: Run) -> None:
    """Run the last gate again over what the cook just changed.

    An answer is a claim like any other, and it goes through the same check
    as the readers' claims. A typed amount whose own record does not carry
    it is taken back here rather than published because a person said it.
    """
    from . import validate

    for problem in validate.check(run, apply_fixes=True):
        if problem.severity == "degrade" and problem.what not in run.warnings:
            run.warnings.append(f"withdrawn - {problem.where}: {problem.what}")


def read_answer(text: str) -> Optional[Alternative]:
    """What the cook typed, read with the same parser as everything else.

    Their words go through the grammar that read the captions, so "half a
    teaspoon" and "1/2 tsp" land in the same place, and a sentence with no
    amount in it settles nothing rather than being stored as a number.
    """
    amount = Q.parse(text)
    if not amount.is_numeric:
        return None
    return Alternative(source_id="user", raw=text.strip(),
                       value="-".join(amount.range) if amount.range
                       else amount.value,
                       unit=amount.unit)


def _settle(claim: Claim, choice: Optional[Alternative], user_id: str,
            note: str) -> None:
    """Write the cook's answer into one field, keeping what it replaced."""
    if choice is None:
        claim.status = "unknown"
        claim.value = claim.range = None
        claim.note = "you left this one open"
    else:
        claim.status = "confirmed"
        value = choice.value or ""
        if "-" in value and not value.startswith("-"):
            claim.range = value.split("-", 1)
            claim.value = None
        else:
            claim.value = value or None
            claim.range = None
        claim.unit = choice.unit
        claim.raw_phrase = choice.raw
        claim.note = "you confirmed this reading"
    claim.evidence_ids = list(dict.fromkeys(claim.evidence_ids + [user_id]))
    claim.value_evidence_ids = [user_id]
    claim.unit_evidence_ids = [user_id] if claim.unit else []
    if note:
        claim.note += f" - {note}"


def _anchor_of(run: Run, question: Question) -> Optional[int]:
    for source_id in question.source_ids:
        record = run.by_id(source_id)
        if record is not None and record.time_ms is not None:
            return record.time_ms
    return None
