"""A candidate is not a name.

The halwa card reads `1 thsp Desi Chee`. "Ghee" is our guess at it, arrived
at by counting look-alike character swaps — useful, probably right, and not
something anybody read. Printing "Add ghee" hands a reader that guess in the
grammatical form of a fact, which is the one thing this project exists not
to do.

So until someone confirms it, every surface says the ingredient is
unidentified and the candidate lives in the question. These tests check
every surface, because the leak was in the step text while the data
underneath was correctly marked uncertain the whole time.
"""
from __future__ import annotations

import json

import pytest

from andaaz import captions, timeline, validate
from andaaz.models import Alternative, Evidence, Run

MISREAD = "1 thsp Desi Chee"      # the card says "1 tbsp Desi Ghee"


def run_for(raw: str = MISREAD) -> Run:
    record = Evidence(
        id="o1", source="overlay", raw=raw, role=captions.tag_role(raw),
        start_ms=98_000, end_ms=100_000, lineage_id="card1",
        frame_ids=["a", "b", "c", "d"], support=4, numeric_support=4,
        reader="tesseract-local", origin="original")
    run = Run(run_id="t", duration_ms=234_000, evidence=[record])
    run.events = timeline.build_events(run.evidence)
    validate.check(run, apply_fixes=True)
    run.questions = timeline.questions_for(run.events, run.evidence)
    return run


def the_use(run: Run):
    return next(u for e in run.events for u in e.uses)


def every_surface(run: Run) -> str:
    """Everything a reader can reach, including the recipe projection."""
    recipe = timeline.to_recipe(run)
    parts = [e.action for e in run.events]
    parts += [s.instruction for s in recipe.steps]
    parts += [f"{i.name} {i.amount or ''}" for i in recipe.ingredients]
    return " | ".join(parts)


# --- before anyone has confirmed anything -----------------------------------

def test_the_candidate_is_recognised_but_not_adopted():
    use = the_use(run_for())
    assert use.name == "ghee", "the candidate is kept as the key"
    assert use.identity_status == "uncertain"
    assert not use.amount.is_published


def test_no_surface_calls_it_ghee():
    run = run_for()
    surfaces = every_surface(run)
    assert "ghee" not in surfaces.lower(), surfaces
    assert timeline.UNIDENTIFIED in surfaces


def test_the_step_is_not_an_imperative_about_a_guess():
    run = run_for()
    step = run.events[0].action
    assert "needs checking" in step.lower()
    assert "ghee" not in step.lower()


def test_the_recipe_projection_withholds_name_and_amount():
    recipe = timeline.to_recipe(run_for())
    item = recipe.ingredients[0]
    assert item.name == timeline.UNIDENTIFIED
    assert item.amount is None
    assert item.confidence == "unknown"
    assert "confirmed" in item.note


def test_the_candidate_is_in_the_question_where_it_is_labelled():
    run = run_for()
    question = next(q for q in run.questions if q.field_path.endswith(".name"))
    assert "Is that ghee?" in question.prompt
    assert MISREAD in question.prompt, "the cook sees what was actually read"
    assert [o.value for o in question.options] == ["ghee"]


def test_the_evidence_underneath_is_untouched():
    run = run_for()
    assert run.by_id("o1").raw == MISREAD
    assert the_use(run).name_evidence_ids == ["o1"]


# --- confirming it ----------------------------------------------------------

def test_confirming_updates_every_surface():
    run = run_for()
    question = next(q for q in run.questions if q.field_path.endswith(".name"))
    assert timeline.answer(run, question.id, question.options[0])

    use = the_use(run)
    assert use.identity_status == "stated"
    assert use.name == "ghee"
    assert "ghee" in every_surface(run).lower()
    assert timeline.UNIDENTIFIED not in every_surface(run)
    assert any(run.by_id(i).source == "user" for i in use.name_evidence_ids)


def test_confirming_the_name_does_not_confirm_the_amount():
    run = run_for()
    question = next(q for q in run.questions if q.field_path.endswith(".name"))
    timeline.answer(run, question.id, question.options[0])
    assert not run.published_quantities, (
        "they told us what it is, not how much of it")
    assert not [p for p in validate.check(run, apply_fixes=False)
                if p.severity == "degrade"]


# --- rejecting it, and leaving it alone -------------------------------------

def test_leaving_it_unknown_keeps_it_unidentified():
    run = run_for()
    question = next(q for q in run.questions if q.field_path.endswith(".name"))
    assert timeline.answer(run, question.id, None)

    assert the_use(run).identity_status == "uncertain"
    assert "ghee" not in every_surface(run).lower()
    assert question.history == ["left unknown"]


def test_rejecting_by_naming_something_else():
    run = run_for()
    question = next(q for q in run.questions if q.field_path.endswith(".name"))
    assert timeline.answer(run, question.id,
                           Alternative(source_id="o1", raw="khoya",
                                       value="khoya"))
    use = the_use(run)
    assert use.name == "khoya" and use.identity_status == "stated"
    assert "ghee" not in every_surface(run).lower()


# --- changing your mind -----------------------------------------------------

def test_editing_an_answer_keeps_the_history():
    run = run_for()
    question = next(q for q in run.questions if q.field_path.endswith(".name"))
    timeline.answer(run, question.id, question.options[0])
    timeline.answer(run, question.id,
                    Alternative(source_id="o1", raw="khoya", value="khoya"))

    assert the_use(run).name == "khoya"
    assert question.history == ["yes, ghee", "khoya"], question.history
    assert run.by_id("o1").raw == MISREAD, "the original reading survives"
    users = [e for e in run.evidence if e.source == "user"]
    assert len(users) == 2, "both answers are recorded, not overwritten"


# --- what leaves the building -----------------------------------------------

def test_the_export_marks_it_uncertain_and_publishes_nothing():
    run = run_for()
    payload = json.loads(json.dumps(run.to_dict()))
    use = payload["events"][0]["uses"][0]
    assert use["identity_status"] == "uncertain"
    assert use["amount"]["value"] is None
    assert use["amount"]["status"] == "review"
    # the candidate is in the export, and it is labelled as one
    assert use["name"] == "ghee"
    assert payload["events"][0]["action"].lower().count("ghee") == 0


def test_the_export_after_confirmation_says_who_said_so():
    run = run_for()
    question = next(q for q in run.questions if q.field_path.endswith(".name"))
    timeline.answer(run, question.id, question.options[0])
    payload = json.loads(json.dumps(run.to_dict()))
    use = payload["events"][0]["uses"][0]
    assert use["identity_status"] == "stated"
    assert any(e["source"] == "user" for e in payload["evidence"])


# --- the rule is about uncertainty, not about ghee --------------------------

def test_an_ingredient_that_was_actually_read_is_unaffected():
    run = run_for("1 tbsp Desi Ghee")
    use = the_use(run)
    assert use.identity_status == "stated"
    assert use.name == "ghee"
    assert "ghee" in every_surface(run).lower()
    assert timeline.UNIDENTIFIED not in every_surface(run)


def test_a_visual_only_addition_is_shown_the_same_way():
    """The camera saw something go in and nobody said what. Same treatment."""
    seen = Evidence(id="v1", source="visual", role="visual", anchor_ms=1000,
                    raw="Pouring water into a pot", frame_ids=["f1"],
                    reader="model:test")
    run = Run(run_id="t", duration_ms=5000, evidence=[seen])
    run.events = timeline.build_events(run.evidence)
    assert "water" not in every_surface(run).lower()
    assert timeline.UNIDENTIFIED in every_surface(run)
