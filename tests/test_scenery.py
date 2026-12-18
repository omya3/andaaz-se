"""Telling an instruction card from the furniture in the room.

A kitchen set has a chalkboard on the wall. One of ours reads "Freshers /
Coolers / Summer Beverages", Tesseract makes "Fry hpi", "fry", "Fry heh" and
"Fry hoist" of it, each contains a cooking verb, and each became a recipe
step — thirteen of them in one video.

Every number here was measured off real footage rather than chosen, and the
measurements are in the test names and comments so a later change can see
what it is trading away. No media: `CaptionRead` records are built by hand
with the confidence and support the real reads had.
"""
from __future__ import annotations

import pytest

from andaaz import captions


def card(text: str, conf: float, support: int = 1, at: int = 1000,
         bbox: tuple = (200, 460, 700, 510)) -> captions.CaptionRead:
    # support is derived from how many distinct frames carried the read.
    return captions.CaptionRead(
        text=text, start_ms=at, end_ms=at + 2000, conf=conf, bbox=bbox,
        frame_ids=[f"f{n:05d}" for n in range(support)])


def kept_texts(reads: list[captions.CaptionRead]) -> set[str]:
    kept, _dropped = captions.select(reads)
    return {k.text for k in kept}


# --- what the Gajar Ka Halwa chalkboard actually produced -------------------
# conf and support are the measured values from that video.

FURNITURE = [
    card("Fry hpi Cogtens. Summer Proventeet ;", 62.3, 4),
    card("Fry hens Cagt Summer |", 62.8, 3),
    card("Fry prs Coptans. Summer oven", 50.7, 2),
    card("Fry", 48.0, 1),
    card("Fry hoist", 47.6, 1),
    card("Fry heh", 45.1, 2),
    card("fry", 44.5, 2),
    card("Fry pk Coptans. Summer Povernge,", 35.1, 3),
    card("Fry hpi", 31.5, 2),
    card("Fry hon Copter, Summer Provernses,", 25.6, 2),
    card("fry", 21.1, 2),
]

# ...and what the sambar clip's real instruction cards produced.
REAL_CARDS = [
    card("MIX WELL", 95.1, 12),
    card("MIX WELL", 94.2, 10),
    card("COOKED WELL", 93.4, 16),
    card("WHISK SMOOTH - dal cooked", 91.4, 11),
]


def test_the_chalkboard_never_becomes_a_step():
    survivors = kept_texts(FURNITURE)
    assert not survivors, f"furniture survived selection: {survivors}"


def test_the_real_instruction_cards_all_survive():
    survivors = kept_texts(REAL_CARDS)
    assert len(survivors) == 3, survivors   # two MIX WELL share a text
    assert "COOKED WELL" in survivors
    assert "WHISK SMOOTH - dal cooked" in survivors


def test_both_at_once_so_the_rule_is_doing_the_separating():
    survivors = kept_texts(FURNITURE + REAL_CARDS)
    assert "MIX WELL" in survivors
    assert not any("fry" in s.lower() for s in survivors)


# --- the reel case: a clean card nobody held on screen very long ------------

@pytest.mark.parametrize("seconds,support", [(0.5, 1), (1.0, 1), (2.0, 1),
                                             (3.0, 2)])
def test_a_short_but_clean_instruction_card_is_kept(seconds, support):
    """Measured from synthetic reels at 0.5, 1, 2 and 3 seconds.

    `read_frames` skips near-identical consecutive frames on purpose, so a
    card over a locked-off camera scores support 1 however long it is held.
    An earlier version of this rule asked for support alone and suppressed
    every one of these.
    """
    for text in ("STIR WELL", "MIX", "FRY", "SWITCH OFF", "COVER AND COOK"):
        # 96 to 97 is what Tesseract gave these in the reel test.
        assert text in kept_texts([card(text, 96.0, support)]), (
            f"{text!r} held {seconds}s was suppressed")


def test_support_alone_still_rescues_a_blurry_but_repeated_card():
    """The other way in: read badly, but read the same way many times."""
    assert kept_texts([card("MIX WELL", 62.0, 12)]) == {"MIX WELL"}


def test_a_blurry_card_seen_once_is_not_a_step():
    assert not kept_texts([card("MIX WELL", 62.0, 1)])


# --- the exemption that keeps the sambar clip's second pressure stage -------

def test_a_counted_setting_is_a_step_even_read_once():
    """"WHISTLE" names a pressure stage, and no kitchen has one on the wall."""
    assert kept_texts([card("WHISTLE", 95.8, 1)]) == {"WHISTLE"}


def test_an_ingredient_card_is_untouched_by_any_of_this():
    """The rule only gates records whose sole claim is a bare cooking verb."""
    for text, conf, support in (("ONION - halt, petals", 80.4, 5),
                                ("SALT - 1 tsp", 60.5, 5),
                                ("TOMATO - 1 cubed", 92.5, 4),
                                ("CURRY LEAVES - few", 94.1, 5)):
        assert text in kept_texts([card(text, conf, support)]), text
