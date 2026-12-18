"""Changing your mind, more than once.

A question pointed at `e1.uses.ghee.name`, and answering it renamed the use
to khoya — so the question now pointed at nothing, the second correction
silently failed, and the correction history recorded a rename that had not
happened. Both halves mattered: the edit was lost, and the record of it was
wrong.

A use has a stable id now, and nothing is written down until the field has
actually been found.
"""
from __future__ import annotations

import json

import pytest

from andaaz import captions, timeline, validate
from andaaz.models import Alternative, Evidence, Run


def named(value: str) -> Alternative:
    return Alternative(source_id="o1", raw=value, value=value)


def overlay(rid, raw, at, role=None, support=4):
    return Evidence(
        id=rid, source="overlay", raw=raw,
        role=role if role is not None else captions.tag_role(raw),
        start_ms=at, end_ms=at + 2000, lineage_id=f"card{rid}",
        frame_ids=[f"{rid}f{n}" for n in range(support)],
        support=support, numeric_support=support,
        reader="tesseract-local", origin="original")


def build(records: list[Evidence], duration: int = 234_000) -> Run:
    run = Run(run_id="t", duration_ms=duration,
              evidence=sorted(records, key=lambda e: (e.time_ms or 0, e.id)))
    run.events = timeline.build_events(run.evidence)
    validate.check(run, apply_fixes=True)
    run.questions = timeline.questions_for(run.events, run.evidence)
    return run


def uncertain_run() -> Run:
    """The halwa case: a card that reads "1 thsp Desi Chee"."""
    return build([overlay("o1", "1 thsp Desi Chee", 98_000)])


def the_use(run: Run):
    return next(u for e in run.events for u in e.uses)


def name_question(run: Run):
    return next(q for q in run.questions if q.field_path.endswith(".name"))


def surfaces(run: Run) -> str:
    recipe = timeline.to_recipe(run)
    return " | ".join([e.action for e in run.events]
                      + [s.instruction for s in recipe.steps]
                      + [f"{i.name} {i.amount or ''}" for i in recipe.ingredients])


# --- the bug itself ---------------------------------------------------------

def test_two_consecutive_renames_both_take():
    run = uncertain_run()
    question = name_question(run)
    assert timeline.answer(run, question.id, named("khoya"))
    assert the_use(run).name == "khoya"
    assert timeline.answer(run, question.id, named("butter")), (
        "the second correction used to return False")
    assert the_use(run).name == "butter"


def test_three_consecutive_corrections():
    run = uncertain_run()
    question = name_question(run)
    for value in ("khoya", "butter", "paneer"):
        assert timeline.answer(run, question.id, named(value)), value
        assert the_use(run).name == value
    assert question.history == ["khoya", "butter", "paneer"]
    assert len([e for e in run.evidence if e.source == "user"]) == 3


def test_the_question_still_points_at_the_use_after_a_rename():
    run = uncertain_run()
    question = name_question(run)
    before = question.field_path
    timeline.answer(run, question.id, named("khoya"))
    assert question.field_path == before
    assert the_use(run).use_id in before, "the path is keyed on the id"
    assert "ghee" not in before.split(".uses.")[1].split(".")[0]


# --- a lookup that fails must leave no trace --------------------------------

def test_an_unresolvable_question_changes_nothing():
    run = uncertain_run()
    question = name_question(run)
    question.field_path = "e9.uses.nowhere.name"
    evidence_before = len(run.evidence)
    history_before = list(question.history)

    assert timeline.answer(run, question.id, named("butter")) is False
    assert len(run.evidence) == evidence_before, "no user record was invented"
    assert question.history == history_before, "no rename was recorded"
    assert question.response is None


def test_an_unknown_question_id_changes_nothing():
    run = uncertain_run()
    before = len(run.evidence)
    assert timeline.answer(run, "q-does-not-exist", named("butter")) is False
    assert len(run.evidence) == before


# --- changing your mind after confirming ------------------------------------

def test_changing_an_ingredient_after_confirming_it():
    run = uncertain_run()
    question = name_question(run)
    timeline.answer(run, question.id, question.options[0])     # yes, ghee
    assert the_use(run).identity_status == "stated"
    assert timeline.answer(run, question.id, named("khoya"))
    assert the_use(run).name == "khoya"
    assert "ghee" not in surfaces(run).lower()


def test_withdrawing_a_confirmation_leaves_it_unidentified():
    run = uncertain_run()
    question = name_question(run)
    timeline.answer(run, question.id, question.options[0])
    assert timeline.answer(run, question.id, None), "withdrawing is an answer"
    assert question.response is None
    assert question.history == ["yes, ghee", "left unknown"]
    assert the_use(run).name == "ghee", "the candidate is still the key"


def test_the_original_reading_survives_every_edit():
    run = uncertain_run()
    question = name_question(run)
    for value in ("khoya", "butter"):
        timeline.answer(run, question.id, named(value))
    assert run.by_id("o1").raw == "1 thsp Desi Chee"


# --- amounts after renames --------------------------------------------------

def test_correcting_the_amount_after_renaming_the_ingredient():
    run = uncertain_run()
    name_q = name_question(run)
    timeline.answer(run, name_q.id, named("khoya"))

    run.questions = timeline.carry_answers(
        run.questions, timeline.questions_for(run.events, run.evidence))
    amount_q = next(q for q in run.questions
                    if q.field_path.endswith(".amount"))
    assert timeline.answer(run, amount_q.id,
                           timeline.read_answer("1 tbsp"))
    use = the_use(run)
    assert use.name == "khoya"
    assert (use.amount.value, use.amount.unit) == ("1", "tbsp")
    assert use.amount.status == "confirmed"
    assert "1 tbsp khoya" in surfaces(run)


# --- the same ingredient in two places --------------------------------------

TWO_USES = [
    overlay("o1", "TURMERIC - 1/4 tsp", 20_000),
    overlay("o2", "MIX WELL", 40_000),
    overlay("o3", "TURMERIC - half tsp", 90_000),
]


def test_two_uses_of_one_ingredient_have_different_ids():
    run = build(TWO_USES, duration=120_000)
    uses = [u for e in run.events for u in e.uses if u.name == "turmeric"]
    assert len(uses) == 2
    assert uses[0].use_id != uses[1].use_id


def test_renaming_one_use_leaves_the_other_alone():
    records = TWO_USES + [overlay("o4", "1 thsp Desi Chee", 60_000)]
    run = build(records, duration=120_000)
    question = name_question(run)
    assert timeline.answer(run, question.id, named("khoya"))

    names = sorted(u.name for e in run.events for u in e.uses)
    assert names.count("turmeric") == 2, names
    assert "khoya" in names


# --- what leaves the building after an edit ---------------------------------

def test_the_export_matches_the_screen_after_every_edit():
    run = uncertain_run()
    question = name_question(run)
    for value in ("khoya", "butter"):
        timeline.answer(run, question.id, named(value))

    payload = json.loads(json.dumps(run.to_dict()))
    use = payload["events"][0]["uses"][0]
    assert use["name"] == "butter"
    assert use["identity_status"] == "stated"
    assert use["use_id"], "the id goes out with the record"
    assert payload["events"][0]["action"] == run.events[0].action
    assert "butter" in surfaces(run)
    assert not [p for p in validate.check(run, apply_fixes=False)
                if p.severity == "degrade"]


def test_a_saved_run_whose_question_names_the_ingredient_still_works():
    """Compatibility: runs saved before uses had ids."""
    run = uncertain_run()
    question = name_question(run)
    use = the_use(run)
    question.field_path = f"{run.events[0].id}.uses.{use.name}.name"
    use.use_id = ""                      # as an older record would have it

    assert timeline.answer(run, question.id, named("khoya"))
    assert the_use(run).name == "khoya"
