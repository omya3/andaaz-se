"""Which number belongs to which ingredient.

A caption reads "Oil- 3 TbSp". A cook says "two drumsticks, two carrots and
four or five garlic". In both cases the quantities are only meaningful once
they are tied to the right thing, and tying them to the wrong thing is worse
than leaving them loose.

The rule is proximity within the phrase, which is how these sentences are
actually built in every language the project has met so far. Where proximity
does not settle it, nothing is attached - an ingredient with no amount is a
correct answer.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from . import lexicon as L
from . import quantities as Q


@dataclass
class Mention:
    """One ingredient as named in one observation, with whatever it carried."""
    name: str
    raw_span: str
    amount: Optional[Q.Amount] = None
    preparation: str = ""


def attach(text: str) -> tuple[list[Mention], list[Q.Amount]]:
    """Split a phrase into ingredient mentions and the numbers left over.

    Returned separately because the leftovers matter: "7 to 8 minutes" has no
    ingredient and must never acquire one, and a stray number with nothing to
    attach to is evidence that we did not understand the sentence.
    """
    folded = L.fold_punctuation(text)
    ingredients = L.find_ingredients(folded)
    amounts = Q.scan(folded)

    # Durations and cooker settings describe the step, never an ingredient.
    # "Roast for 7 to 8 minutes" must not become seven minutes of semolina.
    attachable = [a for a in amounts if a.kind in ("quantity", "count")]
    leftover = [a for a in amounts if a.kind not in ("quantity", "count")]

    vague = L.find_vague(folded)

    mentions: list[Mention] = []
    claimed: set[int] = set()
    for name, start, end in ingredients:
        chosen = _nearest(attachable, claimed, start, end)
        amount: Optional[Q.Amount] = None
        if chosen is not None:
            claimed.add(chosen)
            amount = attachable[chosen]
        elif vague is not None:
            phrase, v_start, v_end = vague
            if _gap((v_start, v_end), start, end) < 40:
                amount = Q.Amount(raw=phrase, status="vague",
                                  flags=["vague_phrase"], span=(v_start, v_end),
                                  full_span=(v_start, v_end))
                vague = None
        mentions.append(Mention(
            name=name,
            raw_span=folded[max(0, start - 24):min(len(folded), end + 24)].strip(),
            amount=amount,
            preparation=", ".join(L.preparation_words(folded)),
        ))

    unattached = [a for index, a in enumerate(attachable) if index not in claimed]
    return mentions, leftover + unattached


def _nearest(amounts: list[Q.Amount], claimed: set[int],
             start: int, end: int) -> Optional[int]:
    """Pick the amount this ingredient is carrying.

    A quantity before the noun wins over one after it, however close the one
    after happens to be. "1 Kilo carrots 1.5 litres milk" has no punctuation
    left after folding, so by raw distance the carrots are nearer the milk's
    litres than their own kilo - and quantity-then-noun is the order these
    sentences actually use, in every language this has met.

    Label style - "OIL - 1 tsp" - has nothing in front, and falls through to
    the amount that follows.
    """
    before = [(start - a.full_span[1], i) for i, a in enumerate(amounts)
              if i not in claimed and a.full_span[1] <= start]
    if before:
        return min(before)[1]
    after = [(a.full_span[0] - end, i) for i, a in enumerate(amounts)
             if i not in claimed and a.full_span[0] >= end]
    if after:
        return min(after)[1]
    return None


def _gap(span: tuple[int, int], start: int, end: int) -> float:
    if span[1] <= start:
        return start - span[1]
    if span[0] >= end:
        return span[0] - end
    return 0.0
