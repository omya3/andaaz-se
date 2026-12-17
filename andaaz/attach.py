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
    # True when the name is the caption's own words rather than a canonical
    # name from the lexicon. The vocabulary was built from five videos and
    # is honestly partial; a cook who writes "BUTTER - 100 g" has told us
    # the name, and throwing it away because we have not met it before
    # loses a whole ingredient to our own ignorance.
    literal: bool = False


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
        chosen = _nearest(attachable, claimed, start, end, ingredients)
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

    if not mentions:
        named = _label_subject(folded, attachable, claimed)
        if named is not None:
            mentions.append(named)

    unattached = [a for index, a in enumerate(attachable) if index not in claimed]
    return mentions, leftover + unattached


# A label's subject is short. Three words is "extra virgin oil"; more than
# that is a sentence, and a sentence is not an ingredient name.
MAX_SUBJECT_WORDS = 3


def _label_subject(folded: str, attachable: list[Q.Amount],
                   claimed: set[int]) -> Optional[Mention]:
    """An ingredient card for something the lexicon has never met.

    Only label shape qualifies: a short noun phrase alone with an amount, as
    in "BUTTER - 100 g". Anything carrying a verb, a state, a setting or a
    vague phrase is an instruction that happens to contain a number, and
    reading it as an ingredient would invent one.
    """
    if not attachable:
        return None
    index = next((i for i in range(len(attachable)) if i not in claimed), None)
    if index is None:
        return None
    amount = attachable[index]
    if L.has_any_verb(folded, L.ACTION_WORDS) or \
            L.has_any_word(folded, L.STATE_WORDS) or \
            L.has_any_word(folded, L.SETTING_WORDS) or \
            L.find_vague(folded) is not None:
        return None

    # Card shape only, and only subject-then-amount. "3 INGREDIENT COOKIES"
    # is a title and reads exactly like "100 g butter" to a parser; the
    # difference is that an ingredient card names the thing first. For a
    # word we do not know, that is the only shape safe enough to trust.
    subject = _noun_phrase(folded[:amount.full_span[0]])
    if subject is None or L.has_any_word(subject, TITLE_WORDS):
        return None
    claimed.add(index)
    return Mention(name=subject, raw_span=folded.strip(), amount=amount,
                   preparation=", ".join(L.preparation_words(folded)),
                   literal=True)


def _noun_phrase(text: str) -> Optional[str]:
    """The words of `text`, if they could be the name of something."""
    words = [w for w in L.fold_punctuation(text).split()
             if w and not any(ch.isdigit() for ch in w)]
    words = [w for w in words if w.lower() not in _NOT_A_NAME]
    if not words or len(words) > MAX_SUBJECT_WORDS:
        return None
    name = " ".join(words).strip().lower()
    if len(name) < 3 or L.find_unit(name)[0] is not None:
        return None
    return name


_NOT_A_NAME = {"add", "of", "the", "a", "an", "and", "with", "to", "for",
               "then", "now", "next", "some", "take", "use"}

# Words that mean the card is about the video rather than about the pan.
TITLE_WORDS = ["ingredient", "ingredients", "recipe", "recipes", "style",
               "minutes", "mins", "easy", "quick", "homemade", "best",
               "episode", "part", "ways", "tips"]


# How far an amount may sit after its noun and still belong to it. Label
# style - "OIL - 1 tsp" - needs a few characters; more than this and we are
# reaching across the sentence for a number that belongs to something else.
LABEL_GAP = 12


def _nearest(amounts: list[Q.Amount], claimed: set[int],
             start: int, end: int,
             ingredients: list[tuple[str, int, int]] = ()) -> Optional[int]:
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
             if i not in claimed and a.full_span[0] >= end
             and a.full_span[0] - end <= LABEL_GAP
             and not _belongs_to_the_next_noun(a, start, ingredients)]
    if after:
        return min(after)[1]
    return None


def _belongs_to_the_next_noun(amount: Q.Amount, mine: int,
                              ingredients: list[tuple[str, int, int]]) -> bool:
    """Is this number already standing in front of someone else's noun?

    "add onion and 2 tomatoes" has nothing in front of the onion, and the 2
    is not going spare - it is the tomatoes'. Quantity-then-noun beats
    noun-then-quantity, so the onion is left with no amount, which is the
    correct answer.
    """
    for _name, start, _end in ingredients:
        if start == mine:
            continue
        if 0 <= start - amount.full_span[1] <= 3:
            return True
    return False


def _gap(span: tuple[int, int], start: int, end: int) -> float:
    if span[1] <= start:
        return start - span[1]
    if span[0] >= end:
        return span[0] - end
    return 0.0
