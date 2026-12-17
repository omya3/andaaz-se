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
from dataclasses import dataclass

from . import lexicon as L
from . import quantities as Q
from .models import (
    Alternative, Claim, Evidence, Event, IngredientUse, Question, Recipe,
    Ingredient, Step, Checkpoint, Run,
)

# Two readings of the same ingredient this close together, in one stage, are
# one addition read twice.
SAME_ADDITION_MS = 3000
# How far from a cue we will look for a frame that shows what it meant.
CHECKPOINT_WINDOW_MS = 3000


@dataclass
class Section:
    """A stretch of the clip with one job: preview, cooking, or unknown."""
    kind: str
    start_ms: int
    end_ms: int


def sections(evidence: list[Evidence]) -> list[Section]:
    """Find where the preview ends and the cooking starts.

    The opening of nearly every one of these videos is a title, a shot of the
    finished dish, and a plug for another recipe. None of it is an
    instruction. The boundary is not a fixed number of seconds - it is the
    first moment something is actually added to a pan.
    """
    ordered = sorted(evidence, key=lambda e: e.time_ms or 0)
    first_real = None
    for item in ordered:
        if item.role == "ingredient" and (Q.scan(item.raw) or L.is_vague(item.raw)):
            first_real = item.time_ms or 0
            break
        if item.role == "action":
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


def assign_stages(evidence: list[Evidence], parts: list[Section]) -> dict[str, int]:
    """Split the cooking into stages, so repeats stay separate.

    A stage closes when something finishes it - a whistle count, a boil, a
    "mix well". The next thing added starts a new one. This is the only
    reason two water additions four minutes apart survive as two
    instructions: by name alone they are indistinguishable.

    Nothing here knows what dish this is. The boundaries come from the order
    of the observations themselves.
    """
    stage_of: dict[str, int] = {}
    stage = 1
    has_ingredient = False
    for item in sorted(evidence, key=lambda e: e.time_ms or 0):
        if _in_preview(item, parts):
            stage_of[item.id] = 0
            continue
        stage_of[item.id] = stage
        if item.role == "ingredient":
            has_ingredient = True
        elif item.role in ("setting", "state", "action") and has_ingredient:
            stage += 1
            has_ingredient = False
    return stage_of


def _candidates(competing: list[str], source_id: str) -> list[Alternative]:
    """Distinct readable amounts among the competing reads, worst dropped.

    The cook is asked to choose between numbers, not between nine variations
    of OCR noise, so the raw strings are parsed first and anything that
    parses to a quantity nobody measures is left out of the choices.
    """
    out: list[Alternative] = []
    seen: set[tuple] = set()
    for text in competing:
        parsed = Q.parse(text)
        if not parsed.is_numeric or "implausible_value" in parsed.flags:
            continue
        shown = "-".join(parsed.range) if parsed.range else parsed.value
        key = (shown, parsed.unit)
        if key in seen:
            continue
        seen.add(key)
        out.append(Alternative(source_id=source_id, raw=text.strip(),
                               value=shown, unit=parsed.unit))
    return out[:3]


def _amount_for(item: Evidence, competing: list[str]) -> Claim:
    """What this record says about quantity, and how far we trust it.

    The gate is corroboration across frames, not the reader's own confidence.
    Tesseract was 97% sure the turmeric caption said "174 tsp". Confidence
    describes how cleanly it recognised the shapes, and says nothing about
    whether a quarter was lost in the process - so a number that only one
    frame ever produced becomes a question instead of an amount.
    """
    parsed = Q.parse(item.raw)
    claim = Claim(
        kind=parsed.kind if parsed.kind != "count" else "quantity",
        raw_phrase=parsed.raw,
        evidence_ids=[item.id],
        value_evidence_ids=[item.id],
        unit_evidence_ids=[item.id] if parsed.unit else [],
        role="ingredient_use",
    )
    if parsed.status == "vague":
        claim.status = "vague"
        claim.note = "said, but not as a number"
        return claim
    if not parsed.is_numeric:
        claim.status = "unknown"
        return claim

    unconfirmed = item.source == "overlay" and item.numeric_support < 2
    if parsed.flags or unconfirmed:
        claim.status = "review"
        claim.alternatives = _candidates(competing, item.id) or [
            Alternative(source_id=item.id, raw=parsed.raw,
                        value=parsed.value, unit=parsed.unit)
        ]
        reasons = []
        if "implausible_value" in parsed.flags:
            reasons.append("the number read back as an amount nobody measures")
        if unconfirmed:
            reasons.append("only one frame ever read it that way")
        claim.note = "; ".join(reasons) or "the reading was not clear enough"
        return claim

    claim.status = "explicit"
    claim.value = parsed.value
    claim.unit = parsed.unit
    claim.range = parsed.range
    # Other frames read different digits. The number stands because several
    # frames agreed on it, but the disagreement is kept where it can be seen.
    if "unstable_numbers" in item.quality_flags:
        others = _candidates(competing, item.id)
        shown = "-".join(parsed.range) if parsed.range else parsed.value
        claim.alternatives = [a for a in others
                              if (a.value, a.unit) != (shown, parsed.unit)]
        if claim.alternatives:
            claim.note = (f"{item.numeric_support} frames read it this way; "
                          f"others disagreed")
    return claim


def _use_from(item: Evidence, competing: list[str]) -> IngredientUse | None:
    names = L.find_ingredients(item.raw)
    if not names:
        return None
    name = names[0][0]
    return IngredientUse(
        name=name,
        amount=_amount_for(item, competing),
        identity_status="stated",
        name_evidence_ids=[item.id],
        preparation=", ".join(L.preparation_words(item.raw)),
    )


def build_events(evidence: list[Evidence],
                 competing: dict[str, list[str]] | None = None) -> list[Event]:
    """One event per thing that happened, in the order it happened."""
    competing = competing or {}
    parts = sections(evidence)
    stage_of = assign_stages(evidence, parts)
    ordered = sorted(evidence, key=lambda e: e.time_ms or 0)

    events: list[Event] = []
    for item in ordered:
        stage = stage_of.get(item.id, 0)
        if stage == 0:
            # Preview text. It can name an ingredient and still not be an
            # instruction - "Homemade Masala Powder" over a shot of the
            # finished dish is a trailer for another video.
            continue

        if item.role in ("ingredient", "ingredient_mention"):
            # A caption that names an ingredient but whose amount we could not
            # read is still an addition. Dropping it would delete a step; the
            # honest result is the step with an empty quantity.
            use = _use_from(item, competing.get(item.id, []))
            if use is None:
                continue
            existing = _same_addition(events, use.name, item, stage)
            if existing is not None:
                existing.evidence_ids.append(item.id)
                existing.end_ms = max(existing.end_ms or 0, item.end_ms or 0)
                for held in existing.uses:
                    if L.same_subject(held.name, use.name):
                        # Keep the fuller name, and the amount that is
                        # actually settled rather than whichever came first.
                        held.name = L.more_specific(held.name, use.name)
                        if held.amount.status not in ("explicit", "confirmed") \
                                and use.amount.status in ("explicit", "confirmed"):
                            held.amount = use.amount
                        held.preparation = held.preparation or use.preparation
                        break
                existing.action = f"add {existing.uses[0].name}"
                continue
            event = Event(
                id=f"e{len(events) + 1}",
                action=f"add {use.name}",
                stage=f"stage {stage}",
                start_ms=item.start_ms,
                end_ms=item.end_ms,
                evidence_ids=[item.id],
                uses=[use],
            )
            use.event_id = event.id
            events.append(event)

        elif item.role in ("action", "state", "setting"):
            repeat = _same_moment(events, item, stage)
            if repeat is not None:
                # Two frames of one caption card, or two readers of it. One
                # instruction, cited twice.
                repeat.evidence_ids.append(item.id)
                repeat.end_ms = max(repeat.end_ms or 0, item.end_ms or 0)
                continue
            claim = None
            if item.role == "setting":
                parsed = Q.parse(item.raw)
                if parsed.is_numeric:
                    claim = Claim(
                        kind="setting", raw_phrase=parsed.raw, value=parsed.value,
                        unit=parsed.unit, status="explicit", role="setting",
                        evidence_ids=[item.id],
                        note="a count, not a duration - it is never minutes",
                    )
            events.append(Event(
                id=f"e{len(events) + 1}",
                action=item.raw.strip(),
                stage=f"stage {stage}",
                start_ms=item.start_ms,
                end_ms=item.end_ms,
                evidence_ids=[item.id],
                parameters=[claim] if claim else [],
                order_flags=["needs_view"] if item.role in ("action", "state") else [],
            ))

    _add_visible_actions(events, ordered, stage_of)
    return sorted(events, key=lambda e: (e.start_ms or 0, e.id))


# Words that mean something went into the pan, as opposed to being done to it.
ADDING = ["add", "adding", "pour", "pouring", "sprinkle", "sprinkling",
          "drop", "dropping", "put", "putting", "tip", "tipping"]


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


def questions_for(events: list[Event], evidence: list[Evidence],
                  limit: int = 3) -> list[Question]:
    """Turn what we could not settle into things worth asking.

    Ordered by how much the answer changes: a disputed quantity on an
    ingredient matters more than a disputed one on a note.
    """
    by_id = {item.id: item for item in evidence}
    found: list[tuple[int, Question]] = []
    for event in events:
        for use in event.uses:
            if use.identity_status == "unknown":
                found.append(_what_went_in(event, use, by_id, len(found)))
                continue
            if use.amount.status != "review":
                continue
            sources = use.amount.evidence_ids
            when = by_id[sources[0]].time_ms if sources and sources[0] in by_id else None
            stamp = f"{(when or 0) // 60000}:{((when or 0) // 1000) % 60:02d}"
            found.append((
                len(use.amount.alternatives),
                Question(
                    id=f"q{len(found) + 1}",
                    field_path=f"{event.id}.uses.{use.name}.amount",
                    prompt=f"At {stamp}, how much {use.name}?",
                    options=use.amount.alternatives,
                    source_ids=sources,
                ),
            ))
    found.sort(key=lambda pair: -pair[0])
    return [question for _weight, question in found[:limit]]


def _what_went_in(event: Event, use: IngredientUse, by_id: dict,
                  made: int) -> tuple[int, Question]:
    """Ask what the camera saw going in, offering the guess as a guess.

    The model's reading is worth putting in front of the cook - it is often
    right, and they can settle it in a second. It is labelled as a guess and
    it stays out of the recipe until they do.
    """
    sources = use.name_evidence_ids
    record = by_id.get(sources[0]) if sources else None
    when = record.time_ms if record else event.start_ms
    stamp = f"{(when or 0) // 60000}:{((when or 0) // 1000) % 60:02d}"
    guesses: list[Alternative] = []
    if record is not None:
        for name, _start, _end in L.find_ingredients(record.raw):
            if any(option.value == name for option in guesses):
                continue
            guesses.append(Alternative(source_id=record.id, raw=name,
                                       value=name))
    return (
        # Ranked above a disputed number: not knowing what went in matters
        # more than not knowing how much of it.
        99,
        Question(
            id=f"q{made + 1}",
            field_path=f"{event.id}.uses.{use.name}.name",
            prompt=f"At {stamp}, what went into the pan?",
            options=guesses[:3],
            source_ids=sources,
        ),
    )


def classify_result(events: list[Event], evidence: list[Evidence],
                    duration_ms: int | None) -> tuple[str, str]:
    """How finished is this, honestly?"""
    if not evidence:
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
    if unresolved:
        return "partial", f"{unresolved} quantities still need checking"
    return "draft", ""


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
            recipe.ingredients.append(Ingredient(
                name=use.name,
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
        if amount.status in ("explicit", "confirmed"):
            shown = "-".join(amount.range) if amount.range else amount.value
            unit = amount.unit if amount.unit not in (None, "count") else ""
            parts.append(" ".join(x for x in [shown, unit, use.name] if x))
        elif amount.status == "vague":
            parts.append(f"{amount.raw_phrase} {use.name}")
        else:
            parts.append(f"{use.name} (amount not settled)")
    return "Add " + ", ".join(parts)


def answer(run: Run, question_id: str, choice: Optional[Alternative],
           note: str = "") -> bool:
    """Record the cook's answer to one open question.

    The reading they picked becomes a claim of theirs, with its own evidence
    record. Nothing is overwritten: the original sources stay, the readings
    they rejected stay as alternatives, and the edit history keeps every
    answer they have given, so a second thought is visible as a second
    thought rather than replacing the first silently.
    """
    question = next((q for q in run.questions if q.id == question_id), None)
    if question is None:
        return False

    user_id = f"u{len([e for e in run.evidence if e.source == 'user']) + 1}"
    run.evidence.append(Evidence(
        id=user_id, source="user",
        raw=choice.raw if choice else "left unknown",
        lineage_id=f"user:{question_id}",
        anchor_ms=_anchor_of(run, question),
        origin="original", role="confirmation", reader="user",
    ))
    question.response = choice.raw if choice else None
    question.history.append(choice.raw if choice else "left unknown")

    for event in run.events:
        for use in event.uses:
            if question.field_path == f"{event.id}.uses.{use.name}.name":
                if choice is not None:
                    use.name = choice.value or choice.raw
                    use.identity_status = "stated"
                    use.name_evidence_ids = list(dict.fromkeys(
                        use.name_evidence_ids + [user_id]))
                    event.action = f"add {use.name}"
                return True
            if f"{event.id}.uses.{use.name}.amount" != question.field_path:
                continue
            claim = use.amount
            if choice is None:
                claim.status = "unknown"
                claim.note = "you left this one open"
            else:
                claim.status = "confirmed"
                claim.value = choice.value
                claim.unit = choice.unit
                claim.note = "you confirmed this reading"
            claim.evidence_ids = list(dict.fromkeys(claim.evidence_ids + [user_id]))
            if note:
                claim.note += f" - {note}"
            return True
    return False


def _anchor_of(run: Run, question: Question) -> Optional[int]:
    for source_id in question.source_ids:
        record = run.by_id(source_id)
        if record is not None and record.time_ms is not None:
            return record.time_ms
    return None
