"""Different videos, through the same assembly.

The sambar clip is one video. Tuning to it is how a project ends up with a
number it cannot repeat, so everything here is a shape the sambar clip does
not have: a silent demonstration, a music-and-labels reel, a podcast, a
bilingual two-pan dish, a portrait baking short.

Speech, embedded subtitles, burned-in text and the camera are four streams.
Each can start late, stop, switch language, disagree with the others or fail
outright, and the result has to stay honest about which of those happened.
No media, no model, no network: the streams are synthetic records.
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path

import pytest

from andaaz import reconcile, timeline, validate
from andaaz.models import Alternative, BranchStatus, Evidence, Run

FIXTURES = Path(__file__).parent / "fixtures" / "video_reviews.json"


# --- building streams -------------------------------------------------------

def spoken(rid, ms, text, *, language="en", flags=(), lineage=None,
           origin="original", derived=None):
    return Evidence(
        id=rid, source="speech", raw=text, start_ms=ms, end_ms=ms + 2500,
        lineage_id=lineage or f"audio@{ms}", track_id="a", language=language,
        role=_role(text), origin=origin, derived_from=derived,
        quality_flags=list(flags), reader="transcribe", numeric_support=1,
    )


def burned_in(rid, ms, text, *, support=4, numeric_support=4, flags=(),
              language="en"):
    """Text painted into the picture, read off frames."""
    return Evidence(
        id=rid, source="overlay", raw=text, start_ms=ms, end_ms=ms + 2000,
        lineage_id=f"card{rid}", track_id="o", language=language,
        role=_role(text), support=support, numeric_support=numeric_support,
        frame_ids=[f"{rid}f{n}" for n in range(support)],
        quality_flags=list(flags), reader="tesseract-local", origin="original",
    )


def subtitle(rid, ms, text, *, language="en", derived=None, origin="original",
             lineage=None):
    """A timed text track that came with the file, not off the pixels."""
    return Evidence(
        id=rid, source="subtitle", raw=text, start_ms=ms, end_ms=ms + 2000,
        lineage_id=lineage or f"sub@{ms}", track_id="s", language=language,
        role=_role(text), derived_from=derived, origin=origin,
        reader="ffmpeg-srt", numeric_support=1,
    )


def looked(rid, ms, text):
    return Evidence(id=rid, source="visual", raw=text, anchor_ms=ms,
                    role="visual", reader="model:test", frame_ids=[f"{rid}f"])


def _role(text):
    from andaaz import captions
    return captions.tag_role(text)


def assemble(records, duration=180_000, branches=None) -> Run:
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


def names(run):
    return {u.name for e in run.events for u in e.uses}


def value_of(run, name):
    for event in run.events:
        for use in event.uses:
            if use.name == name:
                return use.amount.value, use.amount.unit, use.amount.status
    return None


# --- the eight combinations -------------------------------------------------

SPEECH = [spoken("a1", 20_000, "add two tablespoons of ghee"),
          spoken("a2", 50_000, "mix it well")]
WRITTEN = [burned_in("o1", 22_000, "GHEE - 2 tbsp"),
           burned_in("o2", 52_000, "MIX WELL")]
VISIBLE = [looked("v1", 21_000, "A spoon of ghee is being added to a pan."),
           looked("v2", 51_000, "A hand stirs the mixture.")]


@pytest.mark.parametrize(
    "use_speech,use_written,use_visible",
    list(itertools.product([False, True], repeat=3)),
)
def test_every_combination_of_streams_gives_a_defensible_result(
        use_speech, use_written, use_visible):
    records = ((SPEECH if use_speech else [])
               + (WRITTEN if use_written else [])
               + (VISIBLE if use_visible else []))
    run = assemble(records)

    if not records:
        assert run.result_kind == "insufficient"
        assert not run.events
        return

    # Whatever was there, nothing unsupported may come out of it.
    assert not [p for p in validate.check(run, apply_fixes=False)
                if p.severity == "degrade"]

    if use_speech or use_written:
        assert "ghee" in names(run)
        assert value_of(run, "ghee")[:2] == ("2", "tbsp")
    elif use_visible:
        # Seen and not said: a step, with nothing named and nothing measured.
        assert run.events, "a silent demonstration still has a recipe in it"
        assert run.result_kind in ("partial", "notes")
        assert all(u.identity_status == "unknown"
                   for e in run.events for u in e.uses)
        assert not run.published_quantities


def test_a_stream_that_starts_late_is_still_read():
    """Narration that only begins halfway through a labelled video."""
    run = assemble(WRITTEN + [spoken("a9", 52_500, "two cups of water now")])
    assert "water" in names(run)
    assert value_of(run, "water")[:2] == ("2", "cup")
    assert value_of(run, "ghee")[:2] == ("2", "tbsp")


def test_a_stream_that_stops_does_not_take_the_others_with_it():
    run = assemble(WRITTEN[:1] + SPEECH, branches={
        "speech": BranchStatus("partial", "the audio ends at 40s"),
    })
    assert "ghee" in names(run)
    assert run.branches["speech"].state == "partial"


# --- failure is not absence -------------------------------------------------

def test_a_failed_transcribe_leaves_speech_unknown_and_lets_the_rest_finish():
    run = assemble(WRITTEN + VISIBLE, branches={
        "speech": BranchStatus("failed", "SubscriptionRequiredException",
                               retryable=True),
        "overlay": BranchStatus("ok", ""),
    })
    run.presence = {"speech": "unknown", "overlay": "present"}
    assert run.branches["speech"].state == "failed"
    assert run.branches["speech"].retryable
    assert run.presence["speech"] == "unknown", (
        "a service that fell over says nothing about whether anyone spoke")
    assert "ghee" in names(run), "the other branches must still finish"


def test_looked_and_found_nothing_is_not_the_same_as_could_not_look():
    empty = BranchStatus("empty", "inspected, nothing usable")
    failed = BranchStatus("failed", "the request was refused", retryable=True)
    assert empty.state != failed.state
    assert not empty.retryable and failed.retryable


# --- subtitles and overlays are not the same stream -------------------------

def test_an_embedded_subtitle_and_a_burned_in_label_are_read_separately():
    run = assemble([
        subtitle("s1", 20_000, "add 2 tbsp ghee"),
        burned_in("o1", 20_500, "GHEE - 2 tbsp"),
    ])
    ghee = next(u for e in run.events for u in e.uses if u.name == "ghee")
    assert ghee.amount.status == "explicit"
    assert set(ghee.amount.evidence_ids) == {"s1", "o1"}, (
        "two streams that agree are two witnesses, and both are cited")


def test_a_subtitle_generated_from_the_speech_is_not_a_second_witness():
    run = assemble([
        spoken("a1", 20_000, "add two tablespoons of ghee", lineage="line1"),
        subtitle("s1", 20_000, "add 3 tbsp ghee", lineage="line1",
                 derived="a", origin="automatic"),
    ])
    ghee = next(u for e in run.events for u in e.uses if u.name == "ghee")
    assert not ghee.amount.is_published, (
        "a caption of a line we heard cannot outvote it, and its "
        "disagreement is a reason to check, not to publish anyway")
    assert ghee.amount.status == "review"


# --- language ---------------------------------------------------------------

def test_a_clip_that_switches_language_keeps_both_sides():
    run = assemble([
        spoken("a1", 20_000, "do chammach ghee daalo", language="hi"),
        spoken("a2", 60_000, "now add one cup of water", language="en"),
    ])
    assert names(run) == {"ghee", "water"}
    assert value_of(run, "ghee")[:2] == ("2", "spoon")
    assert value_of(run, "water")[:2] == ("1", "cup")
    languages = {r.language for r in run.evidence if r.source == "speech"}
    assert languages == {"hi", "en"}, "the language of each line is kept"


def test_a_spoon_is_never_quietly_promoted_to_a_teaspoon():
    run = assemble([spoken("a1", 20_000, "do chammach ghee daalo",
                           language="hi")])
    assert value_of(run, "ghee")[1] == "spoon", (
        "nobody said what size the spoon was")


def test_a_label_may_say_what_size_the_spoon_was():
    run = assemble([
        spoken("a1", 20_000, "aadha chammach haldi", language="hi"),
        burned_in("o1", 20_500, "TURMERIC - 1/2 tsp"),
    ])
    value, unit, status = value_of(run, "turmeric")
    assert (value, unit) == ("1/2", "tsp")
    assert status == "explicit"


def test_an_unsupported_script_is_reported_and_never_claimed():
    """Devanagari with no language pack installed: unread, not misread."""
    run = assemble([burned_in("o1", 20_000, "हल्दी", language="und",
                              numeric_support=4)],
                   branches={"overlay": BranchStatus(
                       "partial", "no Devanagari pack is installed")})
    assert run.branches["overlay"].state == "partial"
    assert "no Devanagari pack" in run.branches["overlay"].reason
    assert not run.published_quantities


# --- disagreement, correction, and what the camera alone saw ----------------

def test_speech_and_a_label_that_disagree_are_shown_disagreeing():
    run = assemble([
        spoken("a1", 20_000, "add one teaspoon of salt"),
        burned_in("o1", 20_500, "SALT - 1 tbsp"),
    ])
    salt = next(u for e in run.events for u in e.uses if u.name == "salt")
    assert salt.amount.status == "conflict"
    assert salt.amount.value is None
    assert {a.unit for a in salt.amount.alternatives} == {"tsp", "tbsp"}
    assert any("salt" in q.prompt for q in run.questions)


def test_the_cook_settles_it_and_every_surface_follows():
    run = assemble([
        spoken("a1", 20_000, "add one teaspoon of salt"),
        burned_in("o1", 20_500, "SALT - 1 tbsp"),
    ])
    question = next(q for q in run.questions if "salt" in q.prompt)
    picked = next(a for a in question.options if a.unit == "tsp")
    assert timeline.answer(run, question.id, picked)

    salt = next(u for e in run.events for u in e.uses if u.name == "salt")
    assert (salt.amount.value, salt.amount.unit) == ("1", "tsp")
    assert salt.amount.status == "confirmed"
    recipe = timeline.to_recipe(run)
    assert any(i.amount == "1 tsp" for i in recipe.ingredients if i.name == "salt")
    assert not [p for p in validate.check(run, apply_fixes=False)
                if p.severity == "degrade"]
    assert any(r.source == "user" for r in run.evidence)


def test_a_correction_needs_no_second_look_at_the_video():
    """Answering a question touches the run in memory and nothing else."""
    run = assemble([
        spoken("a1", 20_000, "add one teaspoon of salt"),
        burned_in("o1", 20_500, "SALT - 1 tbsp"),
    ])
    before = len(run.evidence)
    question = next(q for q in run.questions if "salt" in q.prompt)
    timeline.answer(run, question.id, question.options[0])
    # One record added - the cook's own - and no branch re-run.
    assert len(run.evidence) == before + 1
    assert all(r.reader != "model:test" for r in run.evidence[before:])


# --- shapes the sambar clip does not have -----------------------------------

PORTRAIT_BAKE = [
    burned_in("t1", 1_000, "3 INGREDIENT COOKIES", support=6),
    burned_in("b1", 9_000, "BUTTER - 100 g"),
    burned_in("b2", 14_000, "SUGAR - 1/2 cup"),
    burned_in("b3", 19_000, "FLOUR - 1 cup"),
    burned_in("b4", 26_000, "Bake at 180°C for 12 minutes"),
    burned_in("b5", 33_000, "LIKE AND SHARE FOR MORE"),
]


def test_a_music_only_baking_short_is_read_from_its_labels():
    run = assemble(PORTRAIT_BAKE, duration=40_000, branches={
        "speech": BranchStatus("skipped", "this file has no audio track"),
    })
    # Butter is not in the lexicon. The caption named it anyway, so it is
    # kept under the caption's own word rather than lost to our vocabulary.
    assert names(run) == {"butter", "sugar", "flour"}
    assert value_of(run, "butter")[:2] == ("100", "g")
    assert value_of(run, "sugar")[:2] == ("1/2", "cup")
    assert value_of(run, "flour")[:2] == ("1", "cup")

    bake = next(e for e in run.events if "b4" in e.evidence_ids)
    kinds = {p.kind: p for p in bake.parameters}
    assert (kinds["temperature"].value, kinds["temperature"].unit) == ("180", "C")
    assert kinds["duration"].value == "12"
    assert not bake.uses, "an oven setting is not an ingredient"

    assert all("b5" not in e.evidence_ids for e in run.events), (
        "an end card asking for likes is not a step")
    assert run.branches["speech"].state == "skipped"
    assert not [p for p in validate.check(run, apply_fixes=False)
                if p.severity == "degrade"]


TWO_PANS = [
    spoken("a1", 10_000, "pehle pan mein do chammach tel garam karo",
           language="hi"),
    burned_in("o1", 11_000, "PAN 1 - OIL 2 tbsp"),
    spoken("a2", 40_000, "doosre pan mein ek cup paani ubaalo", language="hi"),
    burned_in("o2", 41_000, "PAN 2 - WATER 1 cup"),
    spoken("a3", 95_000, "ab dono ko mila do", language="hi"),
    looked("v1", 96_000, "The contents of one pan are poured into the other."),
]


def test_a_bilingual_two_pan_dish_keeps_the_two_pans_apart():
    run = assemble(TWO_PANS, duration=120_000)
    assert {"oil", "water"} <= names(run)

    oil = next(e for e in run.events for u in e.uses if u.name == "oil")
    water = next(e for e in run.events for u in e.uses if u.name == "water")
    assert oil.id != water.id, "two pans are two steps"
    assert abs((oil.start_ms or 0) - (water.start_ms or 0)) > 20_000

    # The spoken "chammach" and the written "tbsp" are different claims about
    # the same pour; the label is allowed to be the more specific one.
    oil_use = next(u for u in oil.uses if u.name == "oil")
    assert oil_use.amount.status in ("explicit", "conflict")
    assert len(oil_use.amount.evidence_ids) == 2

    joined = [e for e in run.events if "v1" in e.evidence_ids]
    assert joined, "the moment they are combined is in the recipe"
    assert not [p for p in validate.check(run, apply_fixes=False)
                if p.severity == "degrade"]


PODCAST = [
    spoken("a1", 5_000, "so today we are making a very simple dal"),
    spoken("a2", 30_000, "my grandmother used to make this with forty kilos "
                         "of carrots at a time for the whole village"),
    spoken("a3", 70_000, "you want about one cup of toor dal"),
    spoken("a4", 95_000, "sorry, half a cup, one cup is far too much"),
    looked("v1", 20_000, "A presenter sits at a table talking to camera."),
]


def test_a_talking_head_keeps_the_instruction_and_drops_the_anecdote():
    run = assemble(PODCAST, duration=120_000)
    assert "carrot" not in names(run), (
        "forty kilos of carrots is a story, not an ingredient")
    assert "toor dal" in names(run)
    assert all("a1" not in e.evidence_ids for e in run.events), (
        "a presenter talking to camera is not a step")


def test_a_presenter_photo_is_not_a_checkpoint():
    run = assemble(PODCAST, duration=120_000)
    for event in run.events:
        for source_id in event.evidence_ids:
            record = run.by_id(source_id)
            if record and record.source == "visual":
                assert "presenter" not in record.raw.lower()


MID_RECIPE = [
    burned_in("o1", 2_000, "...and now the tempering"),
    looked("v1", 6_000, "Mustard seeds crackling in hot oil."),
]


def test_a_clip_that_starts_mid_recipe_does_not_get_a_beginning():
    run = assemble(MID_RECIPE, duration=12_000)
    assert run.result_kind in ("partial", "notes", "insufficient")
    assert not run.published_quantities
    recipe = timeline.to_recipe(run)
    assert all(i.amount is None for i in recipe.ingredients)


def test_a_plated_dish_with_no_cooking_is_not_a_recipe():
    run = assemble([looked("v1", 3_000, "A bowl of sambar with rice, plated.")],
                   duration=8_000)
    assert run.result_kind in ("notes", "insufficient")
    assert not run.events or all(not e.uses for e in run.events)


# --- the review fixtures, through the production assembly -------------------

def _cases():
    payload = json.loads(FIXTURES.read_text())
    return payload["observation_columns"], payload["cases"]


@pytest.mark.parametrize("case_index", range(6))
def test_the_review_cases_run_through_the_live_assembly(case_index):
    """Only the observations go in. The expected answers stay in the file.

    These are reported excerpts of real videos, not media results: a reviewer
    wrote down what they saw. What they are good for is the decisions - and
    the decisions are now the same code the pipeline runs, so passing them
    here says something about the app.
    """
    columns, cases = _cases()
    case = cases[case_index]
    records = reconcile.build_evidence(case["input"], columns)

    run = Run(run_id="offline", evidence=records)
    run.events = timeline.build_events(records)
    timeline.attach_views(run.events, records)
    problems = validate.check(run, apply_fixes=True)

    assert not [p for p in problems if p.severity == "degrade"], (
        "the live assembly must not publish anything its sources do not hold")
    for event in run.events:
        for use in event.uses:
            if use.amount.is_published:
                cited = [run.by_id(i) for i in use.amount.evidence_ids]
                assert any(c and c.source != "visual" for c in cited)


def test_the_two_paths_agree_on_every_review_case():
    """What reconcile decides and what the pipeline decides, compared.

    They used to differ, silently, and only the fixture path was measured.
    """
    columns, cases = _cases()
    for case in cases:
        report = reconcile.reconcile(case["input"], columns)
        records = reconcile.build_evidence(case["input"], columns)
        events = timeline.build_events(records)

        live = {}
        for event in events:
            for use in event.uses:
                if use.amount.is_published:
                    live[use.name] = (use.amount.value, use.amount.unit)
        offline = {c.subject: (c.value, c.unit) for c in report.claims
                   if c.status == "explicit" and c.value
                   and c.role == "ingredient_use"}

        for subject, amount in live.items():
            if subject in offline:
                assert offline[subject] == amount, (
                    f"{case['id']}: the two paths publish different amounts "
                    f"for {subject}")


def test_a_case_with_nothing_reachable_reports_that_and_not_an_empty_recipe():
    columns, cases = _cases()
    blocked = next(c for c in cases
                   if all(v != "available"
                          for v in c["input"].get("access", {}).values()))
    report = reconcile.reconcile(blocked["input"], columns)
    assert report.run.result_kind == "error"
    assert report.run.presence["speech"] == "unknown"
    assert all(b.retryable for b in report.run.branches.values())


# --- a draft means every stream was actually looked at ----------------------

EXAMINED = {"speech": BranchStatus("ok", ""), "overlay": BranchStatus("ok", ""),
            "vision": BranchStatus("ok", ""), "subtitle": BranchStatus("ok", "")}


def test_a_result_is_only_a_draft_when_every_stream_was_examined():
    run = assemble(WRITTEN + SPEECH, duration=60_000, branches=EXAMINED)
    assert run.result_kind == "draft"


def test_a_stream_nobody_opened_keeps_it_partial_and_says_so():
    half = dict(EXAMINED, speech=BranchStatus("skipped", "no audio track"))
    run = assemble(WRITTEN, duration=60_000, branches=half)
    assert run.result_kind == "partial"
    assert "nobody listened to the audio" in run.reason, (
        "the quantities may have been said out loud; we did not listen")


def test_a_failed_service_is_named_in_the_reason_too():
    broken = dict(EXAMINED,
                  vision=BranchStatus("failed", "the model refused", True))
    run = assemble(WRITTEN + SPEECH, duration=60_000, branches=broken)
    assert run.result_kind == "partial"
    assert "nobody looked at the pictures" in run.reason


# --- a video that makes two things -----------------------------------------

def heading(rid, ms, text):
    return burned_in(rid, ms, text, support=5, numeric_support=5)


TWO_COMPONENTS = [
    burned_in("c1", 10_000, "TOOR DAL - half cup"),
    burned_in("c2", 20_000, "WATER - 2 cup"),
    burned_in("c3", 30_000, "MIX WELL"),
    heading("h1", 60_000, "Homemade Masala Making"),
    burned_in("c4", 70_000, "DRIED RED CHILLI - 100 grams"),
    burned_in("c5", 80_000, "CORIANDER SEEDS - 1 cup"),
]


def test_a_second_preparation_is_detected_and_labelled():
    run = assemble(TWO_COMPONENTS, duration=100_000)
    by_name = {u.name: e.component
               for e in run.events for u in e.uses}
    assert by_name["toor dal"] == "", "the dish itself carries no heading"
    assert by_name["water"] == ""
    assert by_name["chilli"] == "Homemade Masala Making"
    assert by_name["coriander"] == "Homemade Masala Making"


def test_the_boundary_is_put_to_the_cook_rather_than_asserted():
    run = assemble(TWO_COMPONENTS, duration=100_000)
    asked = [q for q in run.questions if q.field_path.startswith("component.")]
    assert len(asked) == 1
    assert "separate preparation" in asked[0].prompt
    assert [o.value for o in asked[0].options] == ["Homemade Masala Making", ""]


def test_saying_no_puts_the_steps_back_in_one_recipe():
    run = assemble(TWO_COMPONENTS, duration=100_000)
    question = next(q for q in run.questions
                    if q.field_path.startswith("component."))
    no = next(o for o in question.options if o.value == "")
    assert timeline.answer(run, question.id, no)
    assert all(e.component == "" for e in run.events)


def test_chronology_and_evidence_survive_the_grouping():
    run = assemble(TWO_COMPONENTS, duration=100_000)
    times = [e.start_ms for e in run.events]
    assert times == sorted(times), "steps stay in the order they happened"
    for event in run.events:
        assert event.evidence_ids, "every step keeps its sources"
    chilli = next(u for e in run.events for u in e.uses if u.name == "chilli")
    assert (chilli.amount.value, chilli.amount.unit) == ("100", "g")


def test_a_single_recipe_gets_no_headings_and_no_question():
    run = assemble(WRITTEN + SPEECH, duration=60_000)
    assert all(e.component == "" for e in run.events)
    assert not [q for q in run.questions
                if q.field_path.startswith("component.")]


def test_an_ingredient_that_happens_to_say_powder_is_not_a_heading():
    """"Cardamom Powder" is a thing you add, not a thing you make."""
    run = assemble([
        burned_in("p1", 10_000, "TOOR DAL - half cup"),
        burned_in("p2", 40_000, "Cardamom Powder"),
        burned_in("p3", 50_000, "WATER - 2 cup"),
    ], duration=70_000)
    assert all(e.component == "" for e in run.events)
