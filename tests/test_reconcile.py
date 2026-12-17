"""The six reconciliation cases from the build brief.

Each test is given only the `input` half of its fixture. The case id, the
URL and the `expected` block never reach the reconciler - they live here, in
the assertions, which is the only arrangement under which passing means
anything.

What these measure: what the system decides once it has been told what was
heard, read and seen. What they cannot measure: whether any of that was
recognised correctly in the first place. Four of the six are secondary
observations from a review the team was given, not verified transcripts.
"""
import pytest

from andaaz.reconcile import reconcile


def run(cases, columns, case_id):
    return reconcile(cases[case_id]["input"], columns)


def amount_of(report, subject):
    claim = report.claim_for(subject)
    assert claim is not None, f"no claim for {subject!r}"
    return claim


# --- V01: a pointer to the description, and a stopwatch in shot ------------

def test_v01_publishes_only_the_amounts_that_were_stated(cases, columns):
    report = run(cases, columns, "V01")

    milk = amount_of(report, "milk")
    assert (milk.value, milk.unit) == ("2", "tbsp")
    assert milk.source_ids == ["a2"]

    # The description was never read, so every other ingredient stays blank.
    for subject in ("semolina", "saffron", "cardamom"):
        claim = report.claim_for(subject)
        assert claim is None or claim.value is None, (
            f"{subject} acquired an amount from somewhere it should not have"
        )


def test_v01_keeps_the_stated_times_without_inventing_one(cases, columns):
    report = run(cases, columns, "V01")
    times = [c for c in report.claims if c.role == "stated_duration"]
    assert {tuple(c.range or [c.value]) for c in times} == {("7", "8"), ("2",)}
    assert all(c.unit == "min" for c in times)


def test_v01_a_stopwatch_is_not_a_cooking_time(cases, columns):
    report = run(cases, columns, "V01")
    assert "v6" in report.excluded_as_instruction
    assert all("v6" not in c.source_ids for c in report.claims)


def test_v01_four_visible_pods_are_not_a_dose(cases, columns):
    report = run(cases, columns, "V01")
    assert {"source_id": "v4", "value": "4", "subject": "cardamom"} in \
        report.visible_counts
    cardamom = report.claim_for("cardamom")
    assert cardamom is None or cardamom.value is None


def test_v01_the_caption_of_a_line_is_the_same_line(cases, columns):
    report = run(cases, columns, "V01")
    assert ["a2", "c2"] in report.same_statement
    assert report.flag_discrepancy == []


def test_v01_offers_a_view_for_the_cue_it_cannot_describe(cases, columns):
    report = run(cases, columns, "V01")
    assert ["o5", "v5"] in report.candidate_links
    assert ["a3", "v3"] in report.candidate_links


def test_v01_keeps_the_written_switch_off_instruction(cases, columns):
    report = run(cases, columns, "V01")
    assert any("o5" in c.source_ids for c in report.claims)


# --- V02: an automatic caption that contradicts the voice ------------------

def test_v02_the_auto_caption_cannot_outvote_speech_and_a_label(cases, columns):
    report = run(cases, columns, "V02")
    oil = next(c for c in report.claims
               if c.subject == "oil" and "a1" in c.source_ids)
    assert (oil.value, oil.unit) == ("3", "tbsp")
    assert sorted(oil.source_ids) == ["a1", "o1"]
    assert oil.status == "review"
    assert oil.rejected_as_authority == ["c1"]
    assert ["c1", "a1", "o1"] in report.flag_discrepancy


def test_v02_the_label_supplies_the_spoon_size_the_cook_never_gave(cases, columns):
    report = run(cases, columns, "V02")
    turmeric = amount_of(report, "turmeric")
    assert (turmeric.value, turmeric.unit) == ("1/4", "tsp")
    assert "o2" in turmeric.source_ids
    # The cook said "quarter spoon". The teaspoon belongs to the label.
    assert turmeric.less_specific_source == "a2"
    assert turmeric.spoken_unit == "spoon"


def test_v02_counts_survive_as_counts(cases, columns):
    report = run(cases, columns, "V02")
    assert (amount_of(report, "drumstick").value,
            amount_of(report, "drumstick").unit) == ("2", "count")
    assert amount_of(report, "carrot").value == "2"
    garlic = amount_of(report, "garlic")
    assert garlic.range == ["4", "5"]
    assert sorted(garlic.source_ids) == ["a3", "o4"]


def test_v02_two_oil_additions_stay_two(cases, columns):
    report = run(cases, columns, "V02")
    oils = [c for c in report.claims if c.subject == "oil"]
    assert len(oils) == 2
    tempering = next(c for c in oils if "a5" in c.source_ids)
    # "2 spoon" is two spoonfuls of unstated size. Never 2 tsp, never 30 ml.
    assert (tempering.value, tempering.unit) == ("2", "spoon")
    assert ["a1", "a5"] in report.distinct_uses


def test_v02_keeps_ingredients_it_has_no_amount_for(cases, columns):
    report = run(cases, columns, "V02")
    assert {"mustard seeds", "urad dal"} <= set(report.mentions_without_amount)


def test_v02_invents_nothing(cases, columns):
    report = run(cases, columns, "V02")
    # "Garlic Gloves" is a typo for cloves; it must not become an ingredient.
    assert not any(c.subject == "gloves" for c in report.claims)
    # "Add Tempering" is generic and cannot erase the specific speech.
    tempering = report.claim_for("tempering")
    assert tempering is None or tempering.value is None


def test_v02_links_the_written_and_spoken_switch_off(cases, columns):
    report = run(cases, columns, "V02")
    assert ["o7", "a6"] in report.candidate_links


# --- V03: captions only, with a story and a ratio in them ------------------

def test_v03_is_partial_and_claims_nothing_it_did_not_read(cases, columns):
    report = run(cases, columns, "V03")
    assert report.run.result_kind == "partial"
    assert report.source_types == ["subtitle"]
    assert report.run.presence["speech"] == "unknown"
    assert report.run.presence["visual"] == "unknown"
    assert report.run.photo_count == 0


def test_v03_forty_kilos_in_a_story_is_not_an_ingredient(cases, columns):
    report = run(cases, columns, "V03")
    assert "c1" in report.excluded_as_instruction
    assert all("c1" not in c.source_ids for c in report.claims)


def test_v03_keeps_vague_words_vague(cases, columns):
    report = run(cases, columns, "V03")
    for subject in ("saffron", "ghee"):
        claim = amount_of(report, subject)
        assert claim.status == "vague"
        assert claim.value is None and claim.range is None


def test_v03_a_ratio_is_not_this_batch(cases, columns):
    report = run(cases, columns, "V03")
    assert len(report.ratio_groups) == 1
    ratio = report.ratio_groups[0]
    assert ratio["source_id"] == "c5"
    assert ratio["basis"].startswith("per 1 kg")
    assert ratio["actual_batch_size"] is None
    items = {i["subject"]: i for i in ratio["items"]}
    assert items["milk"]["range"] == ["1", "1.5"] and items["milk"]["unit"] == "l"
    assert items["sugar"]["range"] == ["150", "200"] and items["sugar"]["unit"] == "g"
    # And none of it leaked into the recipe proper.
    assert all(c.subject not in ("milk", "sugar") or c.value is None
               for c in report.claims)


def test_v03_an_alternative_method_stays_out_of_the_method(cases, columns):
    report = run(cases, columns, "V03")
    assert len(report.variant_groups) == 1
    variant = report.variant_groups[0]
    assert variant["source_id"] == "c6"
    assert "style" in variant["name"]
    assert {"khoya", "rose water"} <= set(variant["items"])
    assert all(c.subject not in ("khoya", "rose water") for c in report.claims)


def test_v03_no_pan_join_time_was_invented(cases, columns):
    report = run(cases, columns, "V03")
    # A transcript mentioning two pans gives no verified time for the join.
    assert all(e.start_ms == e.end_ms for e in report.run.events)


# --- V04: nothing could be opened -----------------------------------------

def test_v04_an_unreachable_video_is_an_error_not_an_empty_recipe(cases, columns):
    report = run(cases, columns, "V04")
    assert report.run.result_kind == "error"
    assert report.run.reason == "access_insufficient"
    assert report.run.presence == {
        "speech": "unknown", "overlay": "unknown", "visual": "unknown"}
    assert report.claims == []
    assert report.run.events == []
    assert report.run.photo_count == 0
    assert all(b.retryable for b in report.run.branches.values())


# --- controls --------------------------------------------------------------

def test_translation_is_one_statement_not_two(cases, columns):
    report = run(cases, columns, "CTRL_TRANSLATION")
    oils = [c for c in report.claims if c.subject == "oil"]
    assert len(oils) == 1
    assert (oils[0].value, oils[0].unit) == ("3", "tbsp")
    assert "a1" in oils[0].source_ids
    assert ["a1", "c1"] in report.same_statement
    # Changing script is not evidence of corruption.
    assert report.flag_discrepancy == []
    # The translation is kept, as evidence.
    assert any(e.id == "c1" for e in report.run.evidence)


def test_an_inspected_empty_clip_is_insufficient_not_an_error(cases, columns):
    report = run(cases, columns, "CTRL_EMPTY")
    assert report.run.result_kind == "insufficient"
    assert report.run.reason != "access_insufficient"
    assert report.claims == []
    assert report.run.photo_count == 0


def test_insufficient_and_error_are_never_the_same_answer(cases, columns):
    empty = run(cases, columns, "CTRL_EMPTY")
    blocked = run(cases, columns, "V04")
    assert empty.run.result_kind != blocked.run.result_kind
    # The empty clip was looked at: we know what is in it, and it is a logo.
    assert empty.run.presence.get("visual") != "unknown"
    assert empty.run.branches["visual"].state == "ok"
    # The blocked one was never opened, so we know nothing about it.
    assert blocked.run.presence.get("visual") == "unknown"
    assert blocked.run.branches["visual"].state == "unavailable"
