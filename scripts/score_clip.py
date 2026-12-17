#!/usr/bin/env python3
"""Score a local run against a hand-marked reference.

    python scripts/score_clip.py samples/sambar_clip.mp4 docs/sambar_reference.csv

The reference is read here and nowhere else. Nothing in `andaaz/` can see it,
there is no path from a filename to a recipe, and the extractor is handed the
video alone - otherwise this measures the test rather than the app.

What it reports is what the acceptance plan asks for, plus the two numbers
that matter more than any of it: how much the app published that no source
supports, and how much it left open.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from andaaz import lexicon as L  # noqa: E402
from andaaz import pipeline  # noqa: E402
from andaaz.quantities import parse, scan  # noqa: E402

MATCH_WINDOW_MS = 1500


def fold(text: str) -> str:
    """Lowercase, keep digits, decimal points and fraction slashes, drop the rest."""
    text = L.normalise(text).lower()
    text = re.sub(r"(?<![0-9])[./](?![0-9])", " ", text)
    text = re.sub(r"[^a-z0-9./]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def load_reference(path: Path) -> list[dict]:
    return list(csv.DictReader(path.open()))


def score(run, rows: list[dict]) -> dict:
    cooking = [r for r in rows if r["role"] not in ("preview", "heading")]
    previews = [r for r in rows if r["role"] in ("preview", "heading")]
    ingredients = [r for r in cooking if r["role"] == "ingredient"]
    priced = [r for r in ingredients if r["quantity"]]

    evidence = run.evidence
    report: dict = {}

    # 1. did the reader see the caption at all, at roughly the right time
    seen, missed = 0, []
    for row in cooking:
        anchor = float(row["anchor_s"]) * 1000
        wanted = fold(row["caption"])
        hit = any(
            wanted in fold(e.raw)
            and (e.start_ms or 0) - MATCH_WINDOW_MS <= anchor
            <= (e.end_ms or 0) + MATCH_WINDOW_MS
            for e in evidence
        )
        seen += hit
        if not hit:
            missed.append(f'{row["id"]} {row["caption"]}')
    report["local_capture"] = {"got": seen, "of": len(cooking),
                               "target": 20, "missed": missed}

    # 2. did the right ingredient end up in a step at the right moment
    uses = [(e, u) for e in run.events for u in e.uses]
    found, absent = 0, []
    for row in ingredients:
        anchor = float(row["anchor_s"]) * 1000
        match = [
            (e, u) for e, u in uses
            if u.name == row["subject"]
            and (e.start_ms or 0) - MATCH_WINDOW_MS <= anchor
            <= (e.end_ms or 0) + MATCH_WINDOW_MS
        ]
        found += bool(match)
        if not match:
            absent.append(f'{row["id"]} {row["subject"]}')
    report["ingredient_recovery"] = {"got": found, "of": len(ingredients),
                                     "target": 18, "missed": absent}

    # 3. of the quantities that were stated, how many did we publish correctly,
    #    and - the number that actually matters - how many did we get wrong
    right, wrong, open_items = 0, [], 0
    for row in priced:
        anchor = float(row["anchor_s"]) * 1000
        match = [
            u for e, u in uses
            if u.name == row["subject"]
            and (e.start_ms or 0) - MATCH_WINDOW_MS <= anchor
            <= (e.end_ms or 0) + MATCH_WINDOW_MS
        ]
        if not match:
            continue
        amount = match[0].amount
        if amount.status not in ("explicit", "confirmed"):
            open_items += 1
            continue
        expected = parse(f'{row["quantity"]} {row["unit"]}'.strip())
        got_value = amount.value
        same_value = (
            got_value == row["quantity"]
            or (expected.value_num is not None
                and parse(f"{got_value} {amount.unit or ''}").value_num
                == expected.value_num)
        )
        same_unit = (amount.unit or "count") == (
            L.find_unit(row["unit"])[0] or "count" if row["unit"] else "count")
        if same_value and same_unit:
            right += 1
        else:
            wrong.append(
                f'{row["id"]} {row["subject"]}: published '
                f'{got_value} {amount.unit}, reference '
                f'{row["quantity"]} {row["unit"]}'
            )
    report["explicit_quantities"] = {
        "correct": right, "of": len(priced), "target": 14,
        "wrong": wrong, "left_open": open_items,
    }

    # 4. anything published that no source supports
    report["unsupported"] = unsupported(run)

    # 5. every published claim points at a record that contains it
    traced, untraced = 0, []
    for event, use in uses:
        amount = use.amount
        if amount.status not in ("explicit", "confirmed"):
            continue
        sources = [run.by_id(i) for i in amount.evidence_ids]
        shown = "-".join(amount.range) if amount.range else amount.value
        if any(s and supports(s.raw, amount) for s in sources):
            traced += 1
        else:
            untraced.append(f"{use.name} = {shown}")
    report["traceability"] = {"traced": traced,
                              "of": traced + len(untraced),
                              "untraced": untraced}

    # 6. a photo only counts if it opens
    report["checkpoints"] = {"photos": run.photo_count,
                             "steps_wanting_one": sum(
                                 1 for e in run.events
                                 if "needs_view" in e.order_flags)}

    # 7. the repeats that a name-based merge would have destroyed
    report["settings"] = [
        {"at": round((e.start_ms or 0) / 1000, 1), "action": e.action,
         "value": p.value, "unit": p.unit}
        for e in run.events for p in e.parameters if p.kind == "setting"
    ]
    report["repeats"] = {
        name: [
            {"stage": e.stage, "at": round((e.start_ms or 0) / 1000, 1),
             "amount": u.amount.value, "unit": u.amount.unit,
             "status": u.amount.status}
            for e, u in uses if u.name == name
        ]
        for name in ("water", "turmeric")
    }

    # 8. nothing from the preview became a step
    leaked = [r["id"] for r in previews
              if any(fold(r["caption"]) in fold(run.by_id(i).raw or "")
                     for e in run.events for i in e.evidence_ids
                     if run.by_id(i))]
    report["preview_leaked_into_steps"] = leaked

    report["result_kind"] = run.result_kind
    report["reason"] = run.reason
    report["open_questions"] = [q.prompt for q in run.questions]
    report["branches"] = {k: f"{v.state}: {v.reason}" if v.reason else v.state
                          for k, v in run.branches.items()}
    report["coverage"] = run.coverage
    return report


def supports(raw: str, amount) -> bool:
    """Does this source text actually carry this number?

    Compared as values, not as strings. A caption reading "half cup" does
    support a published 1/2 cup - that is a rendering of what it says, not an
    addition to it. A caption reading "1 tsp" does not support 2 tsp however
    the strings line up.
    """
    wanted = [amount.value] if amount.value else list(amount.range or [])
    if not wanted:
        return False
    numbers = []
    for found in scan(raw):
        numbers.extend([found.value] if found.value else list(found.range or []))
    as_numbers = {parse(n).value_num for n in numbers if n}
    return all(parse(w).value_num in as_numbers for w in wanted)


def unsupported(run) -> dict:
    """Numbers and names on screen that no record backs up.

    The target is zero, and a non-zero answer here is the only kind of
    failure this project cannot live with: everything else is a gap, and a
    gap is allowed to exist.
    """
    raw = " ".join(fold(e.raw) for e in run.evidence)
    invented_numbers, invented_names = [], []
    for event in run.events:
        for use in event.uses:
            amount = use.amount
            if amount.status in ("explicit", "confirmed"):
                shown = "-".join(amount.range) if amount.range else amount.value
                cited = [run.by_id(i) for i in amount.evidence_ids]
                if not any(s and supports(s.raw, amount) for s in cited):
                    invented_numbers.append(f"{use.name}: {shown}")
            if not any(use.name.split()[0] in fold(run.by_id(i).raw)
                       for i in use.name_evidence_ids if run.by_id(i)):
                invented_names.append(use.name)
        for parameter in event.parameters:
            cited = [run.by_id(i) for i in parameter.evidence_ids]
            if parameter.value and not any(s and supports(s.raw, parameter)
                                           for s in cited):
                invented_numbers.append(f"{event.action}: {parameter.value}")
    return {"numbers": invented_numbers, "names": invented_names,
            "total": len(invented_numbers) + len(invented_names)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("reference", type=Path, nargs="?",
                        default=Path("docs/sambar_reference.csv"))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--cloud", action="store_true",
                        help="also use the configured AWS branches (billed)")
    args = parser.parse_args()

    run = pipeline.preview(
        args.video, allow_cloud=args.cloud,
        on_progress=lambda m: print(f"  · {m}", file=sys.stderr))
    result = score(run, load_reference(args.reference))

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    def line(label, body):
        print(f"{label:<28} {body}")

    print(f"\n{'=' * 72}\n{args.video.name} - measured, not estimated\n{'=' * 72}")
    capture = result["local_capture"]
    line("Local capture", f"{capture['got']}/{capture['of']} captions "
                          f"(target >= {capture['target']})")
    recovery = result["ingredient_recovery"]
    line("Ingredient recovery", f"{recovery['got']}/{recovery['of']} "
                                f"(target >= {recovery['target']})")
    quantities = result["explicit_quantities"]
    line("Correct quantities", f"{quantities['correct']}/{quantities['of']} "
                               f"(target >= {quantities['target']}), "
                               f"{len(quantities['wrong'])} wrong, "
                               f"{quantities['left_open']} left open")
    line("Unsupported output", f"{result['unsupported']['total']} (target 0)")
    traceability = result["traceability"]
    line("Traceability", f"{traceability['traced']}/{traceability['of']}")
    checkpoints = result["checkpoints"]
    line("Checkpoint photos", f"{checkpoints['photos']} of "
                              f"{checkpoints['steps_wanting_one']} steps")
    line("Preview leaked in", result["preview_leaked_into_steps"] or "none")
    line("Result", f"{result['result_kind']} - {result['reason']}")
    if run.usage.get("bedrock_calls"):
        line("AWS used", f"{run.usage['bedrock_calls']} Bedrock calls, "
                         f"{run.usage['images_sent']} images, "
                         f"{run.usage['input_tokens']:,} in / "
                         f"{run.usage['output_tokens']:,} out tokens")

    print("\nPressure stages found:")
    for item in result["settings"] or [{"at": 0, "value": "none", "unit": ""}]:
        print(f"    {item['at']:6.1f}s  {item['value']} {item['unit'] or ''}")

    print("\nRepeated ingredients, kept apart:")
    for name, rows in result["repeats"].items():
        for row in rows:
            print(f"    {name:10} {row['stage']:9} {row['at']:6.1f}s  "
                  f"{row['amount']} {row['unit'] or ''} [{row['status']}]")

    if quantities["wrong"]:
        print("\nWRONG published values:")
        for item in quantities["wrong"]:
            print("   ", item)
    if result["unsupported"]["total"]:
        print("\nUNSUPPORTED output:")
        for item in result["unsupported"]["numbers"] + result["unsupported"]["names"]:
            print("   ", item)

    print("\nStill open, put to the cook:")
    for prompt in result["open_questions"] or ["(none)"]:
        print("   ", prompt)
    print("\nCaptions missed entirely:")
    for item in capture["missed"] or ["(none)"]:
        print("   ", item)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
