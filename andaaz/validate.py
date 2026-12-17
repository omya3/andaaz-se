"""Deterministic checks on a finished run.

Everything upstream tries to be careful. This assumes it failed somewhere and
goes looking, using only arithmetic and set membership - no model, no
heuristics, nothing that can itself be wrong in an interesting way.

It runs on every result, including local ones, and it is allowed to take a
field away. A quantity whose evidence does not contain it is removed and
marked for review rather than shown, because a number on screen that no
source supports is the one failure this project cannot live with. A gap is
survivable; a confident wrong answer is not.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from . import decide as D
from . import quantities as Q
from .models import Run

Severity = Literal["degrade", "warn"]


@dataclass
class Problem:
    severity: Severity
    where: str
    what: str

    def __str__(self) -> str:
        return f"[{self.severity}] {self.where}: {self.what}"


def supported_by(raw: str, claim) -> bool:
    """Does this source text actually carry this number, with this unit?

    Delegated to the decision layer so there is one answer to this question
    in the codebase. "The OCR text contains a 1" and "this source supports
    1 tbsp" are different claims, and the gap between them is where a
    published tablespoon of oil came from a caption that said teaspoon.
    """
    return D.supports(raw, claim.value, claim.unit, claim.range)


def check(run: Run, apply_fixes: bool = True) -> list[Problem]:
    """Find everything wrong with this run; optionally take the bad bits out."""
    problems: list[Problem] = []
    known = {record.id for record in run.evidence}
    duration = run.duration_ms or 0

    for event in run.events:
        for use in event.uses:
            problems += _check_claim(run, event, use.name, use.amount,
                                     known, apply_fixes)
        for parameter in event.parameters:
            problems += _check_claim(run, event, event.action, parameter,
                                     known, apply_fixes)

        if duration:
            for field_name in ("start_ms", "end_ms"):
                value = getattr(event, field_name)
                if value is not None and not (0 <= value <= duration + 1000):
                    problems.append(Problem(
                        "warn", event.id,
                        f"{field_name} {value} is outside the clip"))

        frame_id = event.checkpoint_frame_id
        if frame_id:
            path = run.photos.get(frame_id)
            if not path or not Path(path).exists():
                problems.append(Problem(
                    "degrade", event.id,
                    "a photo was referenced that is not on disk"))
                if apply_fixes:
                    event.checkpoint_frame_id = None
                    run.photos.pop(frame_id, None)

    for question in run.questions:
        missing = [i for i in question.source_ids if i not in known]
        if missing:
            problems.append(Problem(
                "warn", question.id,
                f"asks about records that do not exist: {missing}"))

    return problems


def _check_claim(run: Run, event, subject: str, claim,
                 known: set[str], apply_fixes: bool) -> list[Problem]:
    problems: list[Problem] = []
    if claim.status not in ("explicit", "confirmed"):
        return problems

    missing = [i for i in claim.evidence_ids if i not in known]
    if missing:
        problems.append(Problem(
            "degrade", f"{event.id}.{subject}",
            f"cites records that do not exist: {missing}"))
        if apply_fixes:
            _take_back(claim, "the source it cited is not in this run")
        return problems

    cited = [run.by_id(i) for i in claim.evidence_ids]
    if claim.value or claim.range:
        # A number a model described rather than read is not a measurement.
        if cited and all(c and c.source == "visual" for c in cited):
            problems.append(Problem(
                "degrade", f"{event.id}.{subject}",
                "the only source is something a model saw, not something "
                "anyone stated"))
            if apply_fixes:
                _take_back(claim, "nobody stated this; it was only seen")
            return problems

        # The same corroboration rule the assembly used, applied again to
        # whatever actually reached the end. A field that arrived here
        # published on a single shaky frame did not come through decide(),
        # and this is where that is caught rather than shipped.
        firm = [c for c in cited if c and not D.Reading(
            evidence=c, amount=_as_amount(claim)).shaky]
        if not firm:
            problems.append(Problem(
                "degrade", f"{event.id}.{subject}",
                "every source for this reading was too shaky to publish from"))
            if apply_fixes:
                _take_back(claim, "no source read this clearly enough")
            return problems

        if all(c and c.is_derived for c in cited):
            problems.append(Problem(
                "degrade", f"{event.id}.{subject}",
                "the only sources are generated from something we never heard"))
            if apply_fixes:
                _take_back(claim, "only a generated caption carried this")
            return problems

        if not any(c and supported_by(c.raw, claim) for c in cited):
            shown = "-".join(claim.range) if claim.range else claim.value
            problems.append(Problem(
                "degrade", f"{event.id}.{subject}",
                f"published {shown} {claim.unit or ''}".rstrip()
                + ", which none of its sources contain"))
            if apply_fixes:
                _take_back(claim, "no source we kept contains this number")
    return problems


def _as_amount(claim) -> Q.Amount:
    """The claim as the decision layer sees it, for re-checking only."""
    return Q.Amount(raw=claim.raw_phrase or "", value=claim.value,
                    unit=claim.unit, range=claim.range, status=claim.status)


def _take_back(claim, reason: str) -> None:
    claim.value = None
    claim.range = None
    claim.unit = None
    claim.status = "review"
    claim.note = (claim.note + "; " if claim.note else "") + reason


def summary(problems: list[Problem]) -> str:
    if not problems:
        return "nothing unsupported"
    degraded = sum(1 for p in problems if p.severity == "degrade")
    return (f"{degraded} field(s) withdrawn, "
            f"{len(problems) - degraded} warning(s)")
