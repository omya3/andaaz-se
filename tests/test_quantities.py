"""The amount grammar, and the cases it exists to get right.

These are the Q-series checks from the acceptance plan. Most of them are
about refusing: refusing to convert, refusing to average, refusing to repair
a bad reading into a plausible one.
"""
import pytest

from andaaz import lexicon as L
from andaaz.attach import attach
from andaaz.quantities import compatible_precision, equivalent, parse, scan


@pytest.mark.parametrize("text", ["1 1/2", "1.5", "डेढ़", "१.५", "1½"])
def test_q05_the_same_number_written_five_ways(text):
    assert parse(text).value_num == pytest.approx(1.5)


@pytest.mark.parametrize("text,value,unit", [
    ("TOOR DAL - half cup, rinsed", "1/2", "cup"),
    ("TURMERIC - 1/4th tsp", "1/4", "tsp"),
    ("WATER - 1.5 cup", "1.5", "cup"),
    ("SAMBAR POWDER - 2 tbsp", "2", "tbsp"),
    ("aadha kilo gajar", "1/2", "kg"),
    ("கால் ஸ்பூன்", "1/4", "spoon"),
])
def test_amounts_read_the_way_their_source_wrote_them(text, value, unit):
    found = parse(text)
    assert (found.value, found.unit) == (value, unit)


@pytest.mark.parametrize("text", ["274 tsp", "174 tsp", "TURMERIC - 274 tsp"])
def test_q04_an_implausible_reading_is_never_published(text):
    found = parse(text)
    assert found.status == "review"
    assert "implausible_value" in found.flags


def test_q06_a_stated_range_is_a_range_and_a_vague_one_is_not():
    stated = parse("one or two chillies")
    assert stated.range == ["1", "2"]
    loose = parse("a few chillies")
    assert loose.status == "vague" and loose.range is None


@pytest.mark.parametrize("text,value,unit", [
    ("do chammach", "2", "spoon"),
    ("one katori", "1", "katori"),
])
def test_q07_informal_units_stay_informal(text, value, unit):
    found = parse(text)
    assert (found.value, found.unit) == (value, unit)
    assert found.unit in L.INFORMAL_UNITS


def test_q07_a_fistful_gets_no_number():
    assert parse("a fistful of coriander").status == "vague"


def test_a_teaspoon_is_never_a_tablespoon():
    assert not equivalent(parse("1 tsp"), parse("1 tbsp"))
    assert not compatible_precision(parse("1 tbsp"), parse("1 tsp"))


def test_an_unstated_spoon_size_can_be_refined_but_not_reversed():
    spoken, printed = parse("கால் ஸ்பூன்"), parse("1/4 Tsp")
    assert compatible_precision(spoken, printed)
    assert not compatible_precision(printed, spoken)


def test_q12_whistles_are_a_count_and_never_minutes():
    found = parse("FIVE WHISTLE")
    assert (found.value, found.unit, found.kind) == ("5", "whistle", "setting")
    assert "min" not in str(found.unit)


def test_a_duration_never_attaches_itself_to_an_ingredient():
    mentions, leftover = attach("2 मिनट में सूजी मिक्सचर थिक")
    assert [m.name for m in mentions] == ["semolina"]
    assert mentions[0].amount is None
    assert [(a.value, a.unit) for a in leftover] == [("2", "min")]


def test_a_word_number_hiding_inside_a_word_is_not_a_number():
    # "consistency" contains "ten"; "often" contains "ten".
    assert scan("Switch the flame off at this consistency") == []
    assert scan("stir often") == []


def test_quantity_before_the_noun_wins_over_one_after_it():
    mentions, _left = attach(
        "1 Kilo carrots... 1 to 1.5 litres milk... 150 to 200 Grams sugar")
    got = {m.name: (m.amount.value, m.amount.range, m.amount.unit)
           for m in mentions}
    assert got["carrot"] == ("1", None, "kg")
    assert got["milk"] == (None, ["1", "1.5"], "l")
    assert got["sugar"] == (None, ["150", "200"], "g")


def test_label_style_takes_the_amount_that_follows():
    mentions, _left = attach("COCONUT OIL - 2 tsp")
    assert [(m.name, m.amount.value, m.amount.unit) for m in mentions] == \
        [("coconut oil", "2", "tsp")]


def test_a_longer_ingredient_name_wins_over_the_shorter_one_inside_it():
    assert [n for n, _s, _e in L.find_ingredients("COCONUT OIL - 2 tsp")] == \
        ["coconut oil"]
    assert [n for n, _s, _e in L.find_ingredients("TOOR DAL - half cup")] == \
        ["toor dal"]


def test_ocr_punctuation_does_not_split_an_ingredient_name():
    assert [n for n, _s, _e in L.find_ingredients("TAMARIND. EXTRACT - half cup")] \
        == ["tamarind extract"]
    # ...but it must not flatten a fraction or a range either.
    assert parse("TAMARIND. EXTRACT - 1/2 cup").value == "1/2"
    assert parse("Garlic Gloves- 4-5").range == ["4", "5"]
