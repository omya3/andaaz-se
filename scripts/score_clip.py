#!/usr/bin/env python3
"""Score a local run against a hand-marked reference.

    python scripts/score_clip.py samples/sambar_clip.mp4 docs/sambar_reference.csv

The reference is read here and nowhere else. Nothing in `andaaz/` can see it,
there is no path from a filename to a recipe, and the extractor is handed the
video alone - otherwise this measures the test rather than the app.

Three things this is careful about, because the previous version was not:

- A setting is scored. A wrong whistle count used to be invisible in the
  totals, which meant the one field most likely to be wrong was the one
  field nobody counted.
- Each prediction matches at most one reference row and each row at most one
  prediction, so a step emitted twice is a duplicate rather than two hits.
- Precision and recall are both reported, with their denominators. "14
  correct" says nothing without knowing 14 out of how many offered and how
  many existed.

Everything is scored twice: as the app produced it, and again after the open
questions are answered from the reference, which is what a cook sitting in
front of the review panel would do. A blank answer is not a pass.

These numbers describe one clip. They are not an accuracy claim for video in
general, and the only way to get one of those is more footage.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from andaaz import lexicon as L  # noqa: E402
from andaaz import pipeline, timeline  # noqa: E402
from andaaz.models import Alternative  # noqa: E402
from andaaz.quantities import parse, scan  # noqa: E402

# How far a caption may lead or lag the moment it describes. From
# docs/ACCEPTANCE.md: inside the interval, or within 1.5 s of its nearest end.
MATCH_WINDOW_MS = 1500


def fold(text: str) -> str:
    """Lowercase, keep digits, decimal points and fraction slashes, drop the rest."""
    text = L.normalise(text).lower()
    text = re.sub(r"(?<![0-9])[./](?![0-9])", " ", text)
    text = re.sub(r"[^a-z0-9./]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# --- what the reference says -----------------------------------------------

@dataclass
class Truth:
    id: str
    kind: str                 # quantity | setting | step
    subject: str
    anchor_ms: int
    value: str = ""
    unit: str = ""
    stage: str = ""
    caption: str = ""


def read_reference(path: Path) -> tuple[list[dict], list[Truth]]:
    rows = list(csv.DictReader(path.open()))
    truths: list[Truth] = []
    for row in rows:
        if row["role"] in ("preview", "heading"):
            continue
        anchor = int(float(row["anchor_s"]) * 1000)
        if row["role"] == "ingredient" and row["quantity"]:
            truths.append(Truth(row["id"], "quantity", row["subject"], anchor,
                                row["quantity"], row["unit"], row["stage"],
                                row["caption"]))
        elif row["role"] == "setting" and row["quantity"]:
            truths.append(Truth(row["id"], "setting",
                                L.find_unit(row["unit"])[0] or row["unit"],
                                anchor, row["quantity"], row["unit"],
                                row["stage"], row["caption"]))
        else:
            truths.append(Truth(row["id"], "step", row["subject"], anchor,
                                stage=row["stage"], caption=row["caption"]))
    return rows, truths


# --- what the app produced -------------------------------------------------

@dataclass
class Guess:
    kind: str
    subject: str
    start_ms: int
    end_ms: int
    status: str
    value: Optional[str] = None
    unit: Optional[str] = None
    event_id: str = ""
    identity: str = "stated"
    matched: Optional[str] = None     # the truth id it was spent on

    @property
    def published(self) -> bool:
        return self.status in ("explicit", "confirmed") and self.value is not None


def guesses(run) -> list[Guess]:
    out: list[Guess] = []
    for event in run.events:
        start = event.start_ms or 0
        end = event.end_ms or start
        for use in event.uses:
            out.append(Guess("quantity", use.name, start, end,
                             use.amount.status, use.amount.value,
                             use.amount.unit, event.id, use.identity_status))
        for claim in event.parameters:
            if claim.kind == "duration":
                continue
            out.append(Guess("setting", claim.unit or claim.kind, start, end,
                             claim.status, claim.value, claim.unit, event.id))
    return out


def same_amount(guess: Guess, truth: Truth) -> bool:
    """Equal as amounts, and in the same unit family. A blank never passes."""
    if guess.value is None or not truth.value:
        return False
    wanted = parse(f"{truth.value} {truth.unit}".strip())
    got = parse(f"{guess.value} {guess.unit or ''}".strip())
    if wanted.value_num is None or got.value_num is None:
        return False
    if abs(wanted.value_num - got.value_num) > 1e-9:
        return False
    want_unit = (L.find_unit(truth.unit)[0] or "count") if truth.unit else "count"
    return (guess.unit or "count") == want_unit


def holds(raw: str, claim) -> bool:
    """Does this source text carry this number, with this unit?

    Worked out here rather than asked of the app, so that the measurement
    is independent of the judgement being measured. The app has its own
    opinion about this in `decide.supports`; if the two ever disagree, one
    of them is wrong and it is worth knowing which.
    """
    wanted = [claim.value] if claim.value else list(claim.range or [])
    if not wanted:
        return True
    numbers, units = set(), set()
    for amount in scan(raw):
        for piece in ([amount.value] if amount.value else list(amount.range or [])):
            if piece:
                numbers.add(parse(piece).value_num)
                units.add(amount.unit)
    if not all(parse(w).value_num in numbers for w in wanted):
        return False
    if claim.unit and claim.unit != "count" and units and claim.unit not in units:
        # A spoon the cook never sized may be named by a label that does.
        return "spoon" in units and claim.unit in ("tsp", "tbsp")
    return True


def in_window(guess: Guess, truth: Truth) -> bool:
    return (guess.start_ms - MATCH_WINDOW_MS <= truth.anchor_ms
            <= guess.end_ms + MATCH_WINDOW_MS)


def pair_up(truths: list[Truth], found: list[Guess], kind: str) -> dict:
    """One prediction per reference row, one row per prediction.

    Closest in time wins, so a step the app emitted twice spends one guess on
    the row and leaves the other to be counted as a duplicate rather than
    quietly confirming the same fact a second time.
    """
    pairs: dict[str, Guess] = {}
    pool = [g for g in found if g.kind == kind and g.matched is None]
    for truth in sorted(truths, key=lambda t: t.anchor_ms):
        if truth.kind != kind:
            continue
        near = [g for g in pool
                if g.matched is None
                and L.same_subject(g.subject, truth.subject)
                and in_window(g, truth)]
        if not near:
            continue
        best = min(near, key=lambda g: abs(g.start_ms - truth.anchor_ms))
        best.matched = truth.id
        pairs[truth.id] = best
    return pairs


# --- the report ------------------------------------------------------------

@dataclass
class Tally:
    correct: list[str] = field(default_factory=list)
    wrong: list[str] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    missed: list[str] = field(default_factory=list)

    @property
    def offered(self) -> int:
        """How many the app was willing to publish: the precision denominator."""
        return len(self.correct) + len(self.wrong)

    @property
    def existed(self) -> int:
        return (len(self.correct) + len(self.wrong)
                + len(self.unresolved) + len(self.missed))

    def line(self, label: str) -> str:
        precision = f"{len(self.correct)}/{self.offered}" if self.offered else "0/0"
        recall = f"{len(self.correct)}/{self.existed}" if self.existed else "0/0"
        return (f"{label:<22} precision {precision:<8} recall {recall:<8} "
                f"wrong {len(self.wrong)}  unresolved {len(self.unresolved)}  "
                f"missed {len(self.missed)}")


def tally_for(truths: list[Truth], found: list[Guess], kind: str) -> Tally:
    pairs = pair_up(truths, found, kind)
    tally = Tally()
    for truth in truths:
        if truth.kind != kind:
            continue
        guess = pairs.get(truth.id)
        if guess is None:
            tally.missed.append(f"{truth.id} {truth.subject} "
                                f"{truth.value} {truth.unit}".strip())
        elif not guess.published:
            tally.unresolved.append(f"{truth.id} {truth.subject} "
                                    f"[{guess.status}]")
        elif same_amount(guess, truth):
            tally.correct.append(truth.id)
        else:
            tally.wrong.append(
                f"{truth.id} {truth.subject}: published "
                f"{guess.value} {guess.unit or ''} - reference "
                f"{truth.value} {truth.unit}".strip())
    return tally


def score(run, rows: list[dict], truths: list[Truth], seconds: float) -> dict:
    found = guesses(run)
    report: dict = {"runtime_seconds": round(seconds, 1)}

    # 1. did the reader see the caption at all, at roughly the right time
    cooking = [r for r in rows if r["role"] not in ("preview", "heading")]
    seen, missed = 0, []
    for row in cooking:
        anchor = float(row["anchor_s"]) * 1000
        wanted = fold(row["caption"])
        hit = any(wanted in fold(e.raw)
                  and (e.start_ms or 0) - MATCH_WINDOW_MS <= anchor
                  <= (e.end_ms or 0) + MATCH_WINDOW_MS
                  for e in run.evidence)
        seen += hit
        if not hit:
            missed.append(f'{row["id"]} {row["caption"]}')
    report["local_capture"] = {"got": seen, "of": len(cooking),
                               "target": 20, "missed": missed}

    # 2. the right ingredient in a step at the right moment, amount aside
    ingredients = [r for r in cooking if r["role"] == "ingredient"]
    named = [Truth(r["id"], "quantity", r["subject"],
                   int(float(r["anchor_s"]) * 1000), stage=r["stage"])
             for r in ingredients]
    placed = pair_up(named, [Guess(g.kind, g.subject, g.start_ms, g.end_ms,
                                   g.status, g.value, g.unit, g.event_id,
                                   g.identity) for g in found], "quantity")
    report["ingredient_recovery"] = {
        "got": len(placed), "of": len(named), "target": 18,
        "missed": [f'{t.id} {t.subject}' for t in named if t.id not in placed],
    }

    # 3. the amounts and the settings, counted apart
    for guess in found:
        guess.matched = None
    quantities = tally_for(truths, found, "quantity")
    for guess in found:
        if guess.kind == "setting":
            guess.matched = None
    settings = tally_for(truths, found, "setting")
    report["quantities"] = vars(quantities)
    report["settings"] = vars(settings)

    # 4. what the app said that the reference does not have
    spare = [g for g in found if g.matched is None]
    report["false_additions"] = [
        f"{g.subject} at {g.start_ms / 1000:.1f}s "
        f"({g.value} {g.unit or ''})".strip()
        for g in spare
        if g.kind == "quantity" and g.published and g.identity == "stated"
    ]
    report["unnamed_additions"] = sum(
        1 for g in found if g.kind == "quantity" and g.identity == "unknown")
    seen_steps: dict[tuple, int] = {}
    for guess in found:
        key = (guess.kind, guess.subject, guess.matched)
        if guess.matched is not None:
            seen_steps[key] = seen_steps.get(key, 0) + 1
    report["duplicate_steps"] = sum(n - 1 for n in seen_steps.values() if n > 1)

    # 5. nothing published that its own sources do not hold
    unsupported, traced, total_claims = [], 0, 0
    for event in run.events:
        for claim in [u.amount for u in event.uses] + list(event.parameters):
            if not claim.is_published:
                continue
            total_claims += 1
            sources = [run.by_id(i) for i in claim.evidence_ids]
            if not sources or not any(s for s in sources):
                unsupported.append(f"{event.id} {claim.value}")
                continue
            if any(s and holds(s.raw, claim) for s in sources):
                traced += 1
            else:
                unsupported.append(
                    f"{event.id} {claim.value} {claim.unit or ''}".strip())
    report["unsupported_output"] = unsupported
    report["traceability"] = {"got": traced, "of": total_claims}

    # 6. the preview must never become a step
    preview_ids = {r["id"] for r in rows if r["role"] in ("preview", "heading")}
    leaked = []
    for row in rows:
        if row["id"] not in preview_ids:
            continue
        anchor = float(row["anchor_s"]) * 1000
        for event in run.events:
            if not event.uses:
                continue
            if (event.start_ms or 0) - MATCH_WINDOW_MS <= anchor \
                    <= (event.end_ms or 0) + MATCH_WINDOW_MS:
                leaked.append(f'{row["id"]} -> {event.id}')
    report["preview_leaked"] = leaked

    report["result"] = {"kind": run.result_kind, "reason": run.reason}
    report["questions"] = [q.prompt for q in run.questions
                           if q.response is None]
    report["coverage"] = dict(run.coverage)
    report["branches"] = {k: v.state for k, v in run.branches.items()}
    report["repeats"] = [
        f"{u.name:<10} {e.stage:<9} {(e.start_ms or 0) / 1000:6.1f}s  "
        f"{u.amount.value} {u.amount.unit or ''} [{u.amount.status}]"
        for e in run.events for u in e.uses
        if sum(1 for e2 in run.events for u2 in e2.uses
               if u2.name == u.name) > 1
    ]
    return report


# --- answering from the reference ------------------------------------------

def answer_from_reference(run, truths: list[Truth]) -> int:
    """Settle the open questions the way a cook with the video would.

    This is the second score: how good the recipe is once someone has spent
    a minute in the review panel. The reference is allowed in here and
    nowhere upstream, and an answer only counts when one of the readings the
    app actually offered is the right one - inventing the correct value and
    handing it back would be scoring a conversation with ourselves.
    """
    settled = 0
    for question in list(run.questions):
        if question.response is not None:
            continue
        when = 0
        for source_id in question.source_ids:
            record = run.by_id(source_id)
            if record is not None and record.time_ms is not None:
                when = record.time_ms
                break
        wanted = [t for t in truths
                  if t.value and abs(t.anchor_ms - when) <= 4000]
        picked: Optional[Alternative] = None
        for truth in wanted:
            for option in question.options:
                if option.value is None:
                    continue
                guess = Guess("quantity", truth.subject, when, when,
                              "explicit", option.value, option.unit)
                if same_amount(guess, truth):
                    picked = option
                    break
            if picked:
                break
        if picked is not None and timeline.answer(run, question.id, picked):
            settled += 1
    return settled


# --- printing --------------------------------------------------------------

def show(name: str, report: dict, heading: str) -> None:
    print()
    print("=" * 72)
    print(f"{name} - {heading}")
    print("=" * 72)
    capture = report["local_capture"]
    print(f"{'Local capture':<22} {capture['got']}/{capture['of']} captions "
          f"(target >= {capture['target']})")
    recovery = report["ingredient_recovery"]
    print(f"{'Ingredient recovery':<22} {recovery['got']}/{recovery['of']} "
          f"(target >= {recovery['target']})")
    print(Tally(**report["quantities"]).line("Quantities"))
    print(Tally(**report["settings"]).line("Settings"))
    traced = report["traceability"]
    print(f"{'Traceability':<22} {traced['got']}/{traced['of']} published "
          f"claims carry a source that holds them")
    print(f"{'Unsupported output':<22} {len(report['unsupported_output'])} "
          f"(target 0)")
    print(f"{'False additions':<22} {len(report['false_additions'])}")
    print(f"{'Duplicate steps':<22} {report['duplicate_steps']}")
    print(f"{'Unnamed additions':<22} {report['unnamed_additions']}")
    print(f"{'Preview leaked in':<22} {len(report['preview_leaked']) or 'none'}")
    print(f"{'Open questions':<22} {len(report['questions'])}")
    print(f"{'Runtime':<22} {report['runtime_seconds']}s")
    print(f"{'Result':<22} {report['result']['kind']} "
          f"- {report['result']['reason']}")

    for label, key in (("Wrong", "wrong"), ("Missed", "missed"),
                       ("Unresolved", "unresolved")):
        for group in ("quantities", "settings"):
            items = report[group][key]
            if items:
                print(f"\n{label} {group}:")
                for item in items:
                    print(f"    {item}")
    if report["false_additions"]:
        print("\nPublished with no reference row:")
        for item in report["false_additions"]:
            print(f"    {item}")
    if report["repeats"]:
        print("\nRepeated ingredients, kept apart:")
        for item in report["repeats"]:
            print(f"    {item}")
    if report["questions"]:
        print("\nStill open, put to the cook:")
        for item in report["questions"]:
            print(f"    {item}")
    if report["local_capture"]["missed"]:
        print("\nCaptions missed entirely:")
        for item in report["local_capture"]["missed"]:
            print(f"    {item}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video")
    parser.add_argument("reference")
    parser.add_argument("--cloud", action="store_true",
                        help="allow the AWS branches (costs money)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    video, reference = Path(args.video), Path(args.reference)
    if not video.exists() or not reference.exists():
        print("need both a video and a reference csv", file=sys.stderr)
        return 2

    rows, truths = read_reference(reference)
    started = time.monotonic()
    run = pipeline.preview(video, lambda m: print(f"  . {m}", file=sys.stderr),
                           allow_cloud=args.cloud)
    elapsed = time.monotonic() - started

    before = score(run, rows, truths, elapsed)
    settled = answer_from_reference(run, truths)
    after = score(run, rows, truths, elapsed)
    after["answered"] = settled

    if args.json:
        print(json.dumps({"before_edits": before, "after_corrections": after},
                         indent=2, ensure_ascii=False))
        return 0

    show(video.name, before, "as the app produced it")
    show(video.name, after,
         f"after answering {settled} of {len(before['questions'])} questions "
         f"from the reference")
    print("\nOne clip. Not an accuracy claim for video in general.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
