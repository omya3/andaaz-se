"""Turning observations into steps, using synthetic evidence only.

No media, no OCR, no model. Every record here is written by hand so that a
failure means the assembly rules changed, not that Tesseract had a bad day.
"""
import pytest

from andaaz import timeline
from andaaz.models import Evidence, Run


def overlay(id_, ms, text, role, support=4, numeric_support=4, flags=()):
    return Evidence(
        id=id_, source="overlay", raw=text, lineage_id=f"card{id_}",
        start_ms=ms, end_ms=ms + 2000, anchor_ms=ms, role=role,
        support=support, numeric_support=numeric_support,
        frame_ids=[f"{id_}f{n}" for n in range(support)],
        quality_flags=list(flags), reader="tesseract-local",
    )


SAMBAR_SHAPED = [
    overlay("o1", 2000, "15 Mins Bachelor's COOKER SAMBAR", "note"),
    overlay("o2", 16000, "TOOR DAL - half cup, rinsed", "ingredient"),
    overlay("o3", 26000, "WATER - 1.5 cup", "ingredient"),
    overlay("o4", 36000, "FIVE WHISTLE", "setting"),
    overlay("o5", 42000, "WHISK SMOOTH - dal cooked", "action"),
    overlay("o6", 52000, "CARROT - 1 chopped", "ingredient"),
    overlay("o7", 68000, "WATER - 2.5 cup", "ingredient"),
    overlay("o8", 72000, "MIX WELL", "action"),
    overlay("o9", 88000, "TURMERIC - half tsp", "ingredient"),
]


def build(records):
    return timeline.build_events(records)


# --- Q08: the same ingredient, twice --------------------------------------

def test_two_water_additions_survive_as_two_steps():
    events = build(SAMBAR_SHAPED)
    waters = [e for e in events for u in e.uses if u.name == "water"]
    assert len(waters) == 2
    amounts = sorted(u.amount.value for e in waters for u in e.uses
                     if u.name == "water")
    assert amounts == ["1.5", "2.5"]
    # ...and they are not in the same stage, which is what keeps them apart.
    assert waters[0].stage != waters[1].stage


def test_the_same_ingredient_read_twice_in_one_moment_is_one_step():
    doubled = SAMBAR_SHAPED + [
        overlay("o10", 26500, "WATER - 1.5 cup", "ingredient"),
    ]
    events = build(doubled)
    first_stage = [e for e in events if e.stage == "stage 1"]
    waters = [e for e in first_stage if any(u.name == "water" for u in e.uses)]
    assert len(waters) == 1
    assert sorted(waters[0].evidence_ids) == ["o10", "o3"]


# --- the preview is not the recipe ----------------------------------------

def test_a_title_cards_fifteen_minutes_never_becomes_a_cooking_time():
    events = build(SAMBAR_SHAPED)
    assert all("o1" not in e.evidence_ids for e in events)
    durations = [p for e in events for p in e.parameters if p.kind == "duration"]
    assert durations == []


def test_the_preview_ends_where_the_cooking_starts():
    parts = timeline.sections(SAMBAR_SHAPED)
    preview = next(s for s in parts if s.kind == "preview")
    assert preview.end_ms == 16000


# --- Q12: a whistle count ---------------------------------------------------

def test_a_whistle_count_is_kept_and_never_converted():
    events = build(SAMBAR_SHAPED)
    settings = [p for e in events for p in e.parameters if p.kind == "setting"]
    assert len(settings) == 1
    assert (settings[0].value, settings[0].unit) == ("5", "whistle")


# --- corroboration, not confidence ----------------------------------------

def test_a_number_only_one_frame_ever_read_is_not_published():
    lonely = [overlay("o1", 16000, "TOOR DAL - half cup", "ingredient"),
              overlay("o2", 21000, 'TURMERIC - 1/4" tsp', "ingredient",
                      support=4, numeric_support=1,
                      flags=("unstable_numbers", "number_unconfirmed"))]
    events = build(lonely)
    turmeric = next(u for e in events for u in e.uses if u.name == "turmeric")
    assert turmeric.amount.status == "review"
    assert turmeric.amount.value is None
    assert "one frame" in turmeric.amount.note


def test_an_implausible_reading_is_not_repaired_into_a_sensible_one():
    bad = [overlay("o1", 21000, "TURMERIC - 274 tsp", "ingredient",
                   numeric_support=5)]
    events = build(bad)
    turmeric = next(u for e in events for u in e.uses if u.name == "turmeric")
    assert turmeric.amount.status == "review"
    assert turmeric.amount.value is None
    # Nothing anywhere should now be claiming a quarter teaspoon.
    assert all(a.value != "1/4" for a in turmeric.amount.alternatives)


def test_a_number_several_frames_agreed_on_is_published_with_the_dissent_kept():
    agreed = [overlay("o1", 26000, "WATER - 1.5 cup", "ingredient",
                      support=6, numeric_support=6, flags=("unstable_numbers",))]
    events = build(agreed, )
    water = next(u for e in events for u in e.uses if u.name == "water")
    assert water.amount.status == "explicit"
    assert (water.amount.value, water.amount.unit) == ("1.5", "cup")


def test_an_ingredient_whose_amount_could_not_be_read_is_still_a_step():
    unreadable = [
        overlay("o1", 16000, "TOOR DAL - half cup", "ingredient"),
        overlay("o2", 46000, "ONION - halt, petals", "ingredient_mention"),
    ]
    events = build(unreadable)
    onion = next(u for e in events for u in e.uses if u.name == "onion")
    # "halt" is "half" with a t for the f, and it sits exactly where the
    # amount belongs. Nothing is published, and the cook is offered the
    # reading beside the crop it came from.
    assert onion.amount.status == "review"
    assert onion.amount.value is None
    assert [a.value for a in onion.amount.alternatives] == ["1/2"]
    assert "halt" in onion.amount.alternatives[0].raw, (
        "the word the caption actually had must be in front of them")
    questions = timeline.questions_for(events, unreadable)
    assert any("onion" in q.prompt for q in questions)


# --- vagueness survives ----------------------------------------------------

def test_few_stays_few():
    vague = [overlay("o1", 16000, "TOOR DAL - half cup", "ingredient"),
             overlay("o2", 59000, "DRUMSTICK - few chopped", "ingredient")]
    events = build(vague)
    drumstick = next(u for e in events for u in e.uses if u.name == "drumstick")
    assert drumstick.amount.status == "vague"
    assert drumstick.amount.raw_phrase == "few"
    assert drumstick.amount.value is None
    assert drumstick.preparation == "chopped"


# --- the projection into the old recipe view ------------------------------

def test_the_recipe_view_never_shows_a_number_we_did_not_publish():
    run = Run(run_id="t")
    run.evidence = SAMBAR_SHAPED + [
        overlay("o20", 100000, 'JAGGERY - 174 tsp', "ingredient",
                numeric_support=1, flags=("number_unconfirmed",))]
    run.events = timeline.build_events(run.evidence)
    recipe = timeline.to_recipe(run, title="Test")
    jaggery = next(i for i in recipe.ingredients if i.name == "jaggery")
    assert jaggery.amount is None
    assert jaggery.confidence == "unknown"
    assert "174" not in str(recipe.to_dict())


def test_step_text_is_built_from_fields_and_not_written_freely():
    run = Run(run_id="t")
    run.evidence = SAMBAR_SHAPED
    run.events = timeline.build_events(run.evidence)
    recipe = timeline.to_recipe(run)
    text = " ".join(s.instruction for s in recipe.steps)
    # Nothing that no source supports: no servings, no heat, no timings.
    for invented in ("serves", "medium heat", "minutes", "until golden"):
        assert invented not in text.lower()


# --- result kinds ----------------------------------------------------------

def test_a_clip_that_ends_mid_addition_is_partial():
    events = build(SAMBAR_SHAPED)
    kind, reason = timeline.classify_result(events, SAMBAR_SHAPED, 90000)
    assert kind == "partial"
    assert "ends" in reason


def test_text_with_no_steps_is_notes_not_a_recipe():
    only_titles = [overlay("o1", 2000, "15 Mins COOKER SAMBAR", "note")]
    events = build(only_titles)
    kind, _reason = timeline.classify_result(events, only_titles, 120000)
    assert kind in ("notes", "insufficient")


def test_nothing_legible_is_insufficient():
    kind, _reason = timeline.classify_result([], [], 120000)
    assert kind == "insufficient"


def test_a_half_read_name_does_not_become_a_second_ingredient():
    """OCR drops a word off a compound name more often than it invents one."""
    pair = [
        overlay("o1", 16000, "TOOR DAL - half cup, rinsed", "ingredient"),
        overlay("o2", 16500, "DAL hal~io, rinsed", "ingredient_mention"),
    ]
    events = build(pair)
    dals = [u for e in events for u in e.uses]
    assert len(dals) == 1
    assert dals[0].name == "toor dal"
    assert dals[0].amount.value == "1/2"
    # Both readings are still cited; neither was thrown away.
    assert sorted(events[0].evidence_ids) == ["o1", "o2"]


def test_two_genuinely_different_ingredients_are_never_merged():
    pair = [
        overlay("o1", 16000, "WATER - 1.5 cup", "ingredient"),
        overlay("o2", 16500, "TOMATO - 1 cubed", "ingredient"),
    ]
    events = build(pair)
    assert {u.name for e in events for u in e.uses} == {"water", "tomato"}


def test_one_caption_read_by_two_readers_is_one_instruction():
    """Tesseract and a model reading the same whistle card: one stage, not two."""
    twice = [
        overlay("o1", 16000, "TOOR DAL - half cup", "ingredient"),
        overlay("m1", 35000, "FIVE WHISTLE", "setting"),
        overlay("m2", 37000, "FIVE WHISTLE", "setting"),
        overlay("o2", 46000, "ONION - half, petals", "ingredient_mention"),
        overlay("m3", 105000, "ONE WHISTLE", "setting"),
    ]
    events = build(twice)
    settings = [p for e in events for p in e.parameters if p.kind == "setting"]
    assert [(s.value, s.unit) for s in settings] == [("5", "whistle"),
                                                     ("1", "whistle")]
    whistle = next(e for e in events if "FIVE" in e.action)
    assert sorted(whistle.evidence_ids) == ["m1", "m2"]


def test_a_view_is_hung_on_the_step_it_describes_not_made_into_one():
    from andaaz.models import Evidence
    records = [
        overlay("o1", 26000, "WATER - 1.5 cup", "ingredient"),
        Evidence(id="v1", source="visual", anchor_ms=27000, role="visual",
                 raw="A person is pouring water into a pot.",
                 reader="bedrock:test"),
    ]
    events = timeline.build_events(records)
    timeline.attach_views(events, records)
    assert len(events) == 1
    assert "v1" in events[0].evidence_ids
    # The view supports the action; it supplies no number.
    assert events[0].uses[0].amount.value == "1.5"
    assert events[0].uses[0].amount.evidence_ids == ["o1"]


# --- what was only ever seen ----------------------------------------------

def view(id_, ms, text):
    from andaaz.models import Evidence
    return Evidence(id=id_, source="visual", raw=text, role="visual",
                    start_ms=ms, end_ms=ms + 500, anchor_ms=ms,
                    lineage_id=f"model-view:{ms}", reader="bedrock:test")


def test_a_silent_clip_still_produces_a_step():
    """Refusing to report a visible action is as wrong as inventing words."""
    records = [view("v1", 1000, "Pouring a liquid into a pot.")]
    events = timeline.build_events(records)
    assert len(events) == 1
    assert "visual_only" in events[0].order_flags
    assert "needs_view" in events[0].order_flags
    assert events[0].evidence_ids == ["v1"]


def test_a_name_only_a_model_guessed_never_reaches_the_step():
    """pour_b: the caption is blacked out, so the liquid is not water."""
    records = [view("v1", 1000,
                    "Pouring water into a pot. A pot with yellow grains.")]
    events = timeline.build_events(records)
    assert "water" not in events[0].action.lower()
    assert "something" in events[0].action.lower()
    use = events[0].uses[0]
    assert use.identity_status == "unknown"
    assert use.amount.value is None
    # The model's own words survive as evidence, where they are attributable.
    assert "water" in records[0].raw


def test_a_name_a_caption_confirms_is_left_alone():
    """pour_a: the same pour, with the label visible."""
    records = [
        overlay("o1", 1000, "WATER - 1.5 cup", "ingredient"),
        view("v1", 1200, "Pouring water into a pot."),
    ]
    events = timeline.build_events(records)
    water = [u for e in events for u in e.uses if u.name == "water"]
    assert water and water[0].amount.value == "1.5"
    assert all(u.identity_status != "unknown" for u in water)


def test_an_unidentified_addition_becomes_a_question_with_a_labelled_guess():
    records = [view("v1", 1000, "Pouring water into a pot.")]
    events = timeline.build_events(records)
    questions = timeline.questions_for(events, records)
    assert len(questions) == 1
    assert "what went into the pan" in questions[0].prompt.lower()
    assert [o.value for o in questions[0].options] == ["water"]
    assert questions[0].field_path.endswith(".name")


def test_answering_the_identity_question_names_the_ingredient():
    from andaaz.models import Run
    run = Run(run_id="t", duration_ms=2500)
    run.evidence = [view("v1", 1000, "Pouring water into a pot.")]
    run.events = timeline.build_events(run.evidence)
    run.questions = timeline.questions_for(run.events, run.evidence)

    assert timeline.answer(run, run.questions[0].id,
                           run.questions[0].options[0]) is True
    use = run.events[0].uses[0]
    assert use.name == "water"
    assert use.identity_status == "stated"
    # ...and it is recorded as the cook's word, not the model's.
    assert any(run.by_id(i).source == "user" for i in use.name_evidence_ids)
    # The amount is still unknown. Naming a thing says nothing about how much.
    assert use.amount.value is None


def test_a_shot_of_the_finished_dish_over_the_titles_is_not_a_step():
    records = [
        view("v1", 1000, "A pot of finished soup being stirred."),
        overlay("o1", 16000, "TOOR DAL - half cup", "ingredient"),
    ]
    events = timeline.build_events(records)
    assert all("visual_only" not in e.order_flags for e in events)


def test_a_view_of_a_moment_a_caption_already_covers_adds_no_second_step():
    records = [
        overlay("o1", 26000, "WATER - 1.5 cup", "ingredient"),
        view("v1", 26500, "A person is pouring water into a pot."),
    ]
    events = timeline.build_events(records)
    assert len(events) == 1


def test_the_model_repeating_itself_does_not_repeat_the_step():
    records = [view("v1", 1000, "A person is stirring a pot."),
               view("v2", 2000, "A person is stirring a pot."),
               view("v3", 3000, "A person is stirring a pot.")]
    events = timeline.build_events(records)
    assert len(events) == 1
