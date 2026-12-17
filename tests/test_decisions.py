"""The four decisions the production path has to get right.

These are written against the live assembly - build_events, validate, the
questions, the correction and the recipe projection - rather than against the
fixture reconciler, because that is where the app's output actually comes
from and that is where the failures were.

Every case is built from synthetic evidence records with stable ids. No
media, no model, no network.
"""
from __future__ import annotations

import pytest

from andaaz import timeline, validate
from andaaz.models import Evidence, Run


def record(rid: str, raw: str, *, source="overlay", role="", at=0,
           ends=None, support=1, numeric_support=0, flags=(),
           lineage="", reader="tesseract") -> Evidence:
    return Evidence(
        id=rid, source=source, raw=raw, role=role,
        start_ms=at, end_ms=ends if ends is not None else at + 1500,
        lineage_id=lineage or f"{source}:{rid}",
        support=support, numeric_support=numeric_support,
        # Real OCR records name the frames they came from, and that is what
        # the corroboration rule counts. Synthetic ones must too, or they
        # would be tested under a rule production never applies.
        frame_ids=[f"{rid}f{n}" for n in range(support)]
        if source == "overlay" else [],
        quality_flags=list(flags), reader=reader, origin="original",
    )


def assemble(evidence: list[Evidence], competing=None, duration=120_000) -> Run:
    """Everything the pipeline does after recognition, in the same order."""
    run = Run(run_id="t", duration_ms=duration,
              evidence=sorted(evidence, key=lambda e: (e.time_ms or 0, e.id)))
    run.events = timeline.build_events(run.evidence, competing or {})
    timeline.attach_views(run.events, run.evidence)
    validate.check(run, apply_fixes=True)
    run.questions = timeline.questions_for(run.events, run.evidence)
    run.result_kind, run.reason = timeline.classify_result(
        run.events, run.evidence, run.duration_ms)
    return run


def published(run: Run) -> list[tuple[str, str]]:
    """Every value this run actually puts in front of a reader."""
    out = []
    for event in run.events:
        for use in event.uses:
            if use.amount.is_published:
                out.append((use.name, use.amount.value or "-".join(use.amount.range)))
        for parameter in event.parameters:
            if parameter.is_published:
                out.append((parameter.kind,
                            parameter.value or "-".join(parameter.range or [])))
    return out


def all_text(run: Run) -> str:
    """Every string a reader can see, including the recipe projection."""
    recipe = timeline.to_recipe(run)
    parts = [e.action for e in run.events]
    parts += [s.instruction for s in recipe.steps]
    parts += [f"{i.name} {i.amount or ''} {i.said}" for i in recipe.ingredients]
    parts += [q.prompt for q in run.questions]
    return " | ".join(parts)


# --- 1. a shaky count must not become an instruction ------------------------

def whistle_case() -> list[Evidence]:
    return [
        record("o1", "DAL - 1 cup", role="ingredient", at=10_000,
               numeric_support=3),
        record("o2", "CLOSE THE LID", role="action", at=30_000),
        record("o3", "WHISTLE. 4", role="setting", at=35_000,
               support=4, numeric_support=1,
               flags=["low_confidence", "unstable_numbers",
                      "number_unconfirmed"]),
    ]


def test_shaky_count_keeps_the_step_but_not_the_number():
    run = assemble(whistle_case())

    cooker = [e for e in run.events if "o3" in e.evidence_ids]
    assert cooker, "the cooker step itself must survive"

    assert ("setting", "4") not in published(run)
    assert "4" not in all_text(run), (
        "a count only one frame ever read must not reach any surface")


def test_shaky_count_is_asked_about_with_its_own_source():
    run = assemble(whistle_case())
    asked = [q for q in run.questions if "o3" in q.source_ids]
    assert len(asked) == 1, "the unread count must be put to the cook"
    assert "whistle" in asked[0].prompt.lower()


def test_correcting_the_count_updates_every_output():
    run = assemble(whistle_case())
    question = next(q for q in run.questions if "o3" in q.source_ids)
    from andaaz.models import Alternative

    assert timeline.answer(run, question.id,
                           Alternative(source_id="o3", raw="1 whistle",
                                       value="1", unit="whistle"))
    assert ("setting", "1") in published(run)
    assert "1 whistle" in all_text(run).lower()
    assert not validate.check(run, apply_fixes=False)


# --- 2. two readings of one pour --------------------------------------------

def conflict_case(order: str) -> list[Evidence]:
    first = record("c1", "OIL - 1 tsp", role="ingredient", at=20_000,
                   numeric_support=3, lineage="card-a")
    second = record("c2", "OIL - 1 tbsp", role="ingredient", at=21_000,
                    numeric_support=3, lineage="card-b")
    return [first, second] if order == "tsp-first" else [second, first]


@pytest.mark.parametrize("order", ["tsp-first", "tbsp-first"])
def test_two_readings_of_one_pour_are_one_unresolved_conflict(order):
    run = assemble(conflict_case(order))

    oil = [u for e in run.events for u in e.uses if u.name == "oil"]
    assert len(oil) == 1, "one pour, read twice, is one use"
    assert oil[0].amount.status == "conflict"
    assert oil[0].amount.value is None and oil[0].amount.range is None
    units = {a.unit for a in oil[0].amount.alternatives}
    assert units == {"tsp", "tbsp"}, "both readings must be offered"
    assert set(oil[0].amount.evidence_ids) == {"c1", "c2"}


def test_the_conflict_does_not_depend_on_reading_order():
    left = assemble(conflict_case("tsp-first"))
    right = assemble(conflict_case("tbsp-first"))
    one = next(u for e in left.events for u in e.uses if u.name == "oil")
    two = next(u for e in right.events for u in e.uses if u.name == "oil")
    assert one.amount.status == two.amount.status
    assert one.amount.value == two.amount.value
    assert sorted(a.unit for a in one.amount.alternatives) == \
        sorted(a.unit for a in two.amount.alternatives)


def test_two_genuinely_separate_pours_stay_separate():
    run = assemble([
        record("p1", "OIL - 1 tsp", role="ingredient", at=20_000,
               numeric_support=3),
        record("p2", "MIX WELL", role="action", at=40_000),
        record("p3", "OIL - 1 tsp", role="ingredient", at=90_000,
               numeric_support=3),
    ])
    oil = [u for e in run.events for u in e.uses if u.name == "oil"]
    assert len(oil) == 2, "the same amount twice, minutes apart, is two pours"
    assert all(u.amount.is_published for u in oil)


# --- 3. one sentence, two ingredients ---------------------------------------

def test_a_list_gives_each_ingredient_its_own_amount():
    run = assemble([
        record("l1", "2 carrots and 4 garlic cloves", role="ingredient",
               at=15_000, numeric_support=3),
    ])
    amounts = {u.name: u.amount for e in run.events for u in e.uses}
    assert set(amounts) == {"carrot", "garlic"}
    assert amounts["carrot"].value == "2"
    assert amounts["garlic"].value == "4"


def test_a_missing_amount_and_a_timer_do_not_borrow_each_other():
    run = assemble([
        record("l2", "add onion and 2 tomatoes, cook 10 minutes",
               role="ingredient", at=15_000, numeric_support=3),
    ])
    amounts = {u.name: u.amount for e in run.events for u in e.uses}
    assert amounts["onion"].value is None, "no number was stated for onion"
    assert amounts["tomato"].value == "2"
    assert all(u.amount.unit != "min" for e in run.events for u in e.uses), \
        "a cooking time is not a quantity of anything"
    durations = [p for e in run.events for p in e.parameters
                 if p.kind == "duration"]
    assert durations and durations[0].value == "10"


# --- 4. a setting, an ambiguity and a sponsor -------------------------------

def test_temperature_and_duration_attach_to_the_action():
    run = assemble([
        record("b1", "Bake at 180°C for 20 minutes", role="action", at=30_000,
               numeric_support=3),
    ])
    bake = next(e for e in run.events if "b1" in e.evidence_ids)
    kinds = {p.kind: p for p in bake.parameters}
    assert kinds["temperature"].value == "180"
    assert kinds["temperature"].unit == "C"
    assert kinds["duration"].value == "20"
    assert not bake.uses, "nothing was added here"


def test_an_ambiguous_spoken_number_is_asked_not_chosen():
    run = assemble([
        record("s1", "add 15 grams of sugar", source="speech",
               role="ingredient", at=40_000, reader="transcribe",
               flags=["low_confidence", "shaky_numbers"]),
    ], competing={"s1": ["add 15 grams of sugar", "add 50 grams of sugar"]})
    sugar = next(u for e in run.events for u in e.uses if u.name == "sugar")
    assert not sugar.amount.is_published
    assert {a.value for a in sugar.amount.alternatives} == {"15", "50"}
    assert any("sugar" in q.prompt for q in run.questions)


def test_a_package_weight_on_a_sponsor_card_is_not_an_ingredient():
    run = assemble([
        record("x1", "SPONSORED BY ACME GHEE - NET WT 500 g", role="ingredient",
               at=50_000, numeric_support=3),
        record("x2", "GHEE - 2 tbsp", role="ingredient", at=60_000,
               numeric_support=3),
    ])
    ghee = [u for e in run.events for u in e.uses if u.name == "ghee"]
    assert len(ghee) == 1, "the sponsor card is not a second use of ghee"
    assert ghee[0].amount.value == "2" and ghee[0].amount.unit == "tbsp"
    assert "500" not in all_text(run)


# --- the rule that holds all four up ----------------------------------------

def test_nothing_published_is_unsupported_in_any_of_these():
    for case in (whistle_case(), conflict_case("tsp-first"),
                 [record("z1", "2 carrots and 4 garlic cloves",
                         role="ingredient", at=15_000, numeric_support=3)]):
        run = assemble(case)
        assert not [p for p in validate.check(run, apply_fixes=False)
                    if p.severity == "degrade"]


# --- readings the cook has to settle ----------------------------------------

def test_a_setting_whose_count_was_never_read_is_still_a_step():
    run = assemble([
        record("o1", "DAL - 1 cup", role="ingredient", at=10_000,
               numeric_support=3),
        record("o2", "WHISTLE", role="setting", at=40_000,
               support=1, numeric_support=0, flags=["single_frame"]),
    ])
    stage = next(e for e in run.events if "o2" in e.evidence_ids)
    setting = next(p for p in stage.parameters if p.kind == "setting")
    assert setting.status == "review"
    assert setting.unit == "whistle"
    assert setting.value is None
    assert any("whistle" in q.prompt.lower() for q in run.questions), (
        "a pressure stage with an unread count is worth one question")


def test_a_typed_answer_is_read_by_the_same_grammar_as_the_captions():
    run = assemble([
        record("o1", "DAL - 1 cup", role="ingredient", at=10_000,
               numeric_support=3),
        record("o2", "WHISTLE", role="setting", at=40_000,
               support=1, numeric_support=0),
    ])
    question = next(q for q in run.questions if "whistle" in q.prompt.lower())
    assert timeline.answer(run, question.id,
                           timeline.read_answer("three whistles"))
    assert ("setting", "3") in published(run)
    assert not validate.check(run, apply_fixes=False)


def test_a_typed_answer_with_no_amount_in_it_settles_nothing():
    assert timeline.read_answer("I really cannot tell") is None


def test_a_word_the_reader_mangled_is_offered_and_never_published():
    run = assemble([
        record("o1", "TURMERIC - naif tsp", role="ingredient_mention",
               at=20_000, support=6, numeric_support=6),
    ])
    turmeric = next(u for e in run.events for u in e.uses
                    if u.name == "turmeric")
    assert turmeric.amount.value is None, "the caption did not say half"
    assert turmeric.amount.status == "review"
    assert [(a.value, a.unit) for a in turmeric.amount.alternatives] == \
        [("1/2", "tsp")]
    assert "naif" in turmeric.amount.alternatives[0].raw
    assert "1/2" not in all_text(run)


def test_doing_something_to_an_ingredient_is_not_adding_it_again():
    run = assemble([
        record("o1", "TOOR DAL - half cup, rinsed", role="ingredient",
               at=16_000, numeric_support=4),
        record("o2", "WHISK SMOOTH - dal cooked", role="action", at=40_000,
               numeric_support=4),
    ])
    dals = [u for e in run.events for u in e.uses if "dal" in u.name]
    assert len(dals) == 1, "the dal went in once and was whisked once"
    assert dals[0].amount.value == "1/2"
    whisk = next(e for e in run.events if "o2" in e.evidence_ids)
    assert not whisk.uses, "whisking what is already in the pan adds nothing"


def test_a_published_count_is_not_printed_twice():
    run = assemble([
        record("o1", "DAL - 1 cup", role="ingredient", at=10_000,
               numeric_support=3),
        record("o2", "FIVE WHISTLE", role="setting", at=35_000,
               numeric_support=4),
    ])
    stage = next(e for e in run.events if "o2" in e.evidence_ids)
    assert stage.action.lower().count("whistle") == 1, (
        f"the card already says it: {stage.action!r}")
    assert ("setting", "5") in published(run)
