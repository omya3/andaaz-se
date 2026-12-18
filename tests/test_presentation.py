"""What the screen says, as opposed to what the data says.

Three times now the data has been right and a rendering has not: raw OCR
reaching `event.action`, a candidate ingredient written into a step, an
amount shown beside something nobody had identified. Each was found by a
person looking at a surface, because the tests only ever checked the
objects underneath.

So these run the actual Streamlit script and read what came out. Small on
purpose: it is a leak detector for the surfaces that have leaked, not a UI
test suite.
"""
from __future__ import annotations

import json
import pathlib
import re

import pytest

from andaaz import captions, timeline, validate
from andaaz.models import Alternative, Evidence, Run

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

# Relative paths resolve against this file, so name the app absolutely.
APP = str((pathlib.Path(__file__).resolve().parent.parent / "app.py"))

# Streamlit opens a local socketpair for its event loop. Outbound
# connections stay blocked; see tests/conftest.py.
pytestmark = pytest.mark.needs_local_socket


def strip(markup: str) -> str:
    return re.sub(r"<[^>]+>", " ", markup).replace("&nbsp;", " ")


def screen(run: Run) -> list[str]:
    """Every block of text the app renders for this run, tags removed."""
    app = AppTest.from_file(APP, default_timeout=60)
    app.session_state["run"] = run
    app.run()
    assert not app.exception, app.exception
    return [strip(m.value).strip()
            for m in list(app.markdown) + list(app.caption)]


def steps(blocks: list[str]) -> list[str]:
    """Just the numbered method lines."""
    return [b for b in blocks if re.match(r"^\*{0,2}\d+\.", b.strip())]


def ingredient_lines(blocks: list[str]) -> list[str]:
    return [b for b in blocks if "Needs checking" in b or "On screen" in b
            or "You confirmed" in b or "Not stated" in b]


def build(records: list[Evidence], duration: int = 234_000) -> Run:
    run = Run(run_id="t", duration_ms=duration,
              evidence=sorted(records, key=lambda e: (e.time_ms or 0, e.id)))
    run.events = timeline.build_events(run.evidence)
    timeline.attach_views(run.events, run.evidence)
    validate.check(run, apply_fixes=True)
    run.questions = timeline.questions_for(run.events, run.evidence)
    run.result_kind, run.reason = timeline.classify_result(
        run.events, run.evidence, run.duration_ms, run.branches)
    return run


def misread_card() -> Run:
    raw = "1 thsp Desi Chee"          # the card says "1 tbsp Desi Ghee"
    return build([Evidence(
        id="o1", source="overlay", raw=raw, role=captions.tag_role(raw),
        start_ms=98_000, end_ms=100_000, lineage_id="c1",
        frame_ids=list("abcd"), support=4, numeric_support=4,
        reader="tesseract-local", origin="original")])


def silent_pour() -> Run:
    return build([Evidence(
        id="m1v", source="visual", role="visual", anchor_ms=1000,
        raw="Pouring water into a pot A pot with yellow grains",
        frame_ids=["f00002"], reader="bedrock:apac.amazon.nova-lite-v1:0",
        quality_flags=["model_read"], origin="original")], duration=2500)


# --- a candidate must not reach a step or an ingredient line ---------------

def test_the_step_does_not_name_an_unconfirmed_ingredient():
    blocks = screen(misread_card())
    for step in steps(blocks):
        assert "ghee" not in step.lower(), step
    assert any("unidentified ingredient" in s.lower() for s in steps(blocks))


def test_the_ingredient_line_shows_it_as_needing_a_check():
    blocks = screen(misread_card())
    lines = ingredient_lines(blocks)
    assert lines, blocks
    assert any("Needs checking" in line and "unidentified" in line.lower()
               for line in lines), lines
    assert not any("ghee" in line.lower() for line in lines)


def test_the_candidate_is_offered_in_the_question_labelled_as_a_guess():
    run = misread_card()
    app = AppTest.from_file(APP, default_timeout=60)
    app.session_state["run"] = run
    app.run()
    assert not app.exception
    options = [o for radio in app.radio for o in radio.options]
    assert any("ghee" in o.lower() and "guess" in o.lower() for o in options), \
        options
    assert "Leave it unknown" in options


def test_confirming_it_changes_the_screen():
    run = misread_card()
    question = next(q for q in run.questions if q.field_path.endswith(".name"))
    timeline.answer(run, question.id, question.options[0])

    blocks = screen(run)
    assert any("ghee" in s.lower() for s in steps(blocks)), steps(blocks)
    assert not any("unidentified" in s.lower() for s in steps(blocks))


# --- a model's description must be attributed ------------------------------

def test_a_model_description_is_labelled_as_an_ai_observation():
    blocks = screen(silent_pour())
    views = [b for b in blocks if "saw" in b]
    assert views, blocks
    assert any("Amazon Bedrock" in b for b in views), views
    assert any("AI observation" in b for b in views), views


def test_the_model_description_is_shown_as_a_quotation_not_a_step():
    blocks = screen(silent_pour())
    for step in steps(blocks):
        assert "water" not in step.lower(), step
    assert any("water" in b.lower() and "saw" in b for b in blocks), (
        "the model's own words are still there to inspect")


def test_the_reader_is_warned_that_the_name_is_a_guess():
    blocks = screen(silent_pour())
    assert any("guess" in b.lower() and "confirm" in b.lower()
               for b in blocks), blocks


# --- screen and export must agree ------------------------------------------

def test_the_export_and_the_screen_agree_before_and_after_an_edit():
    run = misread_card()
    for block in screen(run):
        assert "ghee" not in block.lower() or "?" in block or "may be" in block

    question = next(q for q in run.questions if q.field_path.endswith(".name"))
    timeline.answer(run, question.id,
                    Alternative(source_id="o1", raw="khoya", value="khoya"))

    payload = json.loads(json.dumps(run.to_dict()))
    assert payload["events"][0]["uses"][0]["name"] == "khoya"
    assert any("khoya" in s.lower() for s in steps(screen(run)))


def test_the_counts_on_screen_match_the_claims_underneath():
    run = build([
        Evidence(id="o1", source="overlay", raw="WATER - 1.5 cup",
                 role="ingredient", start_ms=10_000, end_ms=12_000,
                 lineage_id="c1", frame_ids=list("abcd"), support=4,
                 numeric_support=4, reader="tesseract-local"),
    ], duration=30_000)
    blocks = screen(run)
    tally = next(b for b in blocks if "supported" in b)
    published = run.published_quantities
    assert f"{published} supported" in tally, (tally, published)
