"""The silent clip, through production assembly.

This is the case the whole project exists to get right: a camera watching
someone pour a clear liquid into a pot, with nobody saying what it is and
nothing written on screen. The correct answer is a step, an honest "we do
not know what that was", and a question. The tempting wrong answer is
"water", which is what it usually is.

It is also the case a regression broke. A channel watermark arrived from a
saved run with no role, the assembly treated "unclassified" as "fine,
assemble it", and the watermark became step one - occupying the moment and
displacing the pour that the camera had actually seen. Every assertion here
goes through `timeline.build_events` and `validate.check`, the same path
`pipeline.preview` uses, because the bug lived in the gap between what the
reader produced and what the assembly accepted.

Saved observations and mocks only. No media, no model, no network.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from andaaz import timeline, validate
from andaaz.models import BranchStatus, Evidence, Run

# A real Bedrock response, recorded before the decision layer was rewritten,
# kept because its records carry no role - which is exactly the shape that
# broke. Replaying it is how we know the fix holds for runs already on disk.
SAVED = Path(__file__).parent / "fixtures" / "silent_pour_observations.json"


def load(path: Path) -> tuple[list[Evidence], int]:
    payload = json.loads(path.read_text())
    records = [
        Evidence(**{key: (tuple(value) if key == "bbox" and value else value)
                    for key, value in item.items()})
        for item in payload["evidence"]
    ]
    return records, payload["duration_ms"]


def assemble(records: list[Evidence], duration: int,
             branches: dict | None = None) -> Run:
    """Everything pipeline.preview does after recognition, in that order."""
    run = Run(run_id="t", duration_ms=duration,
              evidence=sorted(records, key=lambda e: (e.time_ms or 0, e.id)),
              branches=dict(branches or {}))
    run.events = timeline.build_events(run.evidence)
    timeline.attach_views(run.events, run.evidence)
    validate.check(run, apply_fixes=True)
    run.questions = timeline.questions_for(run.events, run.evidence)
    run.result_kind, run.reason = timeline.classify_result(
        run.events, run.evidence, run.duration_ms, run.branches)
    return run


def everything_said(run: Run) -> str:
    """Every string a reader can reach, recipe projection included."""
    recipe = timeline.to_recipe(run)
    parts = [e.action for e in run.events] + [e.quote for e in run.events]
    parts += [s.instruction for s in recipe.steps]
    parts += [f"{i.name} {i.amount or ''}" for i in recipe.ingredients]
    return " | ".join(parts)


def watermark(rid="m1t", at=1000, text="hebbars kitchen") -> Evidence:
    """Branding, read correctly, arriving with nobody having classified it."""
    return Evidence(id=rid, source="overlay", raw=text, role="",
                    start_ms=at, end_ms=at + 1500,
                    lineage_id=f"model-card:{at}", frame_ids=[f"{rid}f"],
                    support=1, numeric_support=1,
                    quality_flags=["model_read", "single_reader"],
                    reader="bedrock:test", origin="original")


def pour(rid="m1v", at=1000) -> Evidence:
    return Evidence(
        id=rid, source="visual", role="visual", anchor_ms=at,
        raw="Pouring water into a pot A pot with yellow grains and water "
            "being poured into it",
        frame_ids=[f"{rid}f"], reader="bedrock:test", origin="original")


# --- 1. the watermark is never a step ---------------------------------------

def test_a_watermark_with_no_role_never_becomes_a_step():
    run = assemble([watermark(), pour()], 2500)
    for event in run.events:
        assert "m1t" not in event.evidence_ids, (
            f"branding became a step: {event.action!r}")
    assert "hebbars" not in everything_said(run).lower()


def test_a_watermark_is_never_an_ingredient():
    run = assemble([watermark(), pour()], 2500)
    names = {u.name for e in run.events for u in e.uses}
    assert "hebbars kitchen" not in names
    assert all("kitchen" not in n for n in names)


def test_the_fix_is_classification_and_not_a_blacklist():
    """Any unclassified branding behaves the same way, not just that one."""
    for text in ("hebbars kitchen", "chef ranveer", "tasty bites tv"):
        run = assemble([watermark(text=text), pour()], 2500)
        assert all("m1t" not in e.evidence_ids for e in run.events), text
        assert timeline.role_of(watermark(text=text)) == "note", text


# --- 2. the pour the camera actually saw ------------------------------------

def test_the_visible_pour_survives_as_an_action():
    run = assemble([watermark(), pour()], 2500)
    seen = [e for e in run.events if "visual_only" in e.order_flags]
    assert len(seen) == 1, "the camera watched someone pour; that is a step"
    assert "pouring" in seen[0].action.lower()


def test_the_pour_links_the_frame_it_was_seen_in():
    run = assemble([watermark(), pour()], 2500)
    step = next(e for e in run.events if "visual_only" in e.order_flags)
    assert "m1v" in step.evidence_ids
    source = run.by_id("m1v")
    assert source is not None and source.frame_ids == ["m1vf"], (
        "the step must point at the frame that actually shows it")
    assert source.time_ms == 1000


# --- 3. an unlabelled liquid stays unidentified ------------------------------

def test_an_unlabelled_liquid_is_not_named_and_has_no_amount():
    run = assemble([watermark(), pour()], 2500)
    uses = [u for e in run.events for u in e.uses]
    assert uses, "something went into the pot and that is worth recording"
    assert all(u.identity_status == "unknown" for u in uses)
    assert not run.published_quantities
    # The model said "water". It is a reasonable guess and it is a guess.
    assert "water" not in everything_said(run).lower()
    assert "water" in run.by_id("m1v").raw, (
        "the model's own words stay in evidence, where they are attributable")


def test_the_app_asks_what_was_poured_and_offers_the_guess_as_a_guess():
    run = assemble([watermark(), pour()], 2500)
    asked = [q for q in run.questions if q.field_path.endswith(".name")]
    assert len(asked) == 1
    assert "what went into the pan" in asked[0].prompt.lower()
    assert [o.value for o in asked[0].options] == ["water"]
    assert "m1v" in asked[0].source_ids


def test_naming_it_is_the_cooks_call_and_then_every_surface_follows():
    run = assemble([watermark(), pour()], 2500)
    question = next(q for q in run.questions if q.field_path.endswith(".name"))
    assert timeline.answer(run, question.id, question.options[0])
    use = next(u for e in run.events for u in e.uses)
    assert use.name == "water" and use.identity_status == "stated"
    assert any(run.by_id(i).source == "user" for i in use.name_evidence_ids)
    assert not run.published_quantities, (
        "they told us what it was, not how much of it")


# --- 4. branding does not break a clip that does have captions --------------

def test_a_caption_still_works_with_branding_on_screen():
    labelled = Evidence(
        id="o1", source="overlay", raw="WATER - 1.5 cup", role="ingredient",
        start_ms=1000, end_ms=2400, lineage_id="card-o1",
        frame_ids=["o1f1", "o1f2", "o1f3"], support=3, numeric_support=3,
        reader="tesseract-local", origin="original")
    run = assemble([watermark(), labelled, pour()], 2500)
    water = next(u for e in run.events for u in e.uses if u.name == "water")
    assert (water.amount.value, water.amount.unit) == ("1.5", "cup")
    assert water.amount.status == "explicit"
    assert water.identity_status == "stated"
    assert all("m1t" not in e.evidence_ids for e in run.events)
    assert not [p for p in validate.check(run, apply_fixes=False)
                if p.severity == "degrade"]


def test_a_cooking_action_still_works_with_branding_on_screen():
    action = Evidence(
        id="o2", source="overlay", raw="MIX WELL", role="action",
        start_ms=1200, end_ms=2400, lineage_id="card-o2",
        frame_ids=["o2f1", "o2f2"], support=2, numeric_support=2,
        reader="tesseract-local", origin="original")
    run = assemble([watermark(), action], 2500)
    assert any("o2" in e.evidence_ids for e in run.events)
    assert all("m1t" not in e.evidence_ids for e in run.events)


# --- 5. with nobody looking, say so -----------------------------------------

def test_with_vision_off_and_nothing_else_the_app_reports_the_gap():
    """The honest answer is "we did not look", not "there was nothing"."""
    run = assemble([watermark()], 2500, branches={
        "media": BranchStatus("ok", ""),
        "overlay": BranchStatus("ok", "read, nothing usable"),
        "speech": BranchStatus("skipped", "this file has no audio track"),
        "vision": BranchStatus("skipped", "cloud reading was not switched on"),
    })
    assert run.result_kind == "insufficient"
    assert "nobody looked at the pictures" in run.reason
    assert not run.events
    assert not run.published_quantities
    assert run.branches["vision"].state == "skipped", (
        "skipped and empty are different facts and must not be collapsed")


def test_the_same_clip_with_vision_on_finds_the_step_vision_off_cannot():
    """The difference AWS makes here, stated as a test rather than a claim."""
    off = assemble([watermark()], 2500,
                   branches={"vision": BranchStatus("skipped", "not on")})
    on = assemble([watermark(), pour()], 2500,
                  branches={"vision": BranchStatus("ok", "1 observation")})
    assert len(off.events) == 0
    assert len(on.events) == 1
    assert off.result_kind == "insufficient"
    assert on.result_kind == "partial"
    # What it does not change: nothing is named and nothing is measured.
    assert on.published_quantities == off.published_quantities == 0


# --- the saved run on disk --------------------------------------------------

@pytest.mark.skipif(not SAVED.exists(), reason="saved observations not kept")
def test_the_recorded_bedrock_response_replays_clean():
    records, duration = load(SAVED)
    run = assemble(records, duration)
    assert all(timeline.role_of(r) != "" for r in records), (
        "every record gets classified, including the ones saved without a role")
    assert any("visual_only" in e.order_flags for e in run.events)
    assert "hebbars" not in everything_said(run).lower()
    assert not run.published_quantities
    assert not [p for p in validate.check(run, apply_fixes=False)
                if p.severity == "degrade"]
