"""Deciding what a set of observations adds up to, with no media involved.

Everything upstream of this - OCR, speech, a model looking at a frame - is
recognition, and recognition is where the interesting failures are assumed
to live. They are not. Given a perfect transcript, a perfect caption read and
a perfect description of the picture, you can still produce a wrong recipe by
counting one sentence twice, by believing an automatic caption over the voice
it was generated from, or by turning a childhood story about forty kilos of
carrots into an ingredient.

This module is only those decisions. It takes observations as given and takes
no file, no network and no model, which is what makes it testable: the six
fixtures in tests/fixtures/video_reviews.json run here in milliseconds and
fail loudly when a rule slips.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from . import lexicon as L
from . import quantities as Q
from .attach import attach
from .models import Alternative, BranchStatus, Claim, Event, Evidence, IngredientUse, Run

DEFAULT_COLUMNS = ["id", "anchor_s", "track_id", "content"]

# Two mentions of one ingredient closer than this are one addition.
SAME_USE_MS = 15_000
# How far apart a cue and the view of what it meant may sit.
LINK_WINDOW_MS = 10_000
# A single observation carrying this many priced ingredients is a list.
BUNDLE = 3


@dataclass
class ReportClaim:
    """A reconciled quantity, with everything needed to argue about it."""
    subject: str
    value: Optional[str] = None
    range: Optional[list[str]] = None
    unit: Optional[str] = None
    status: str = "unknown"
    scope: str = "main"
    role: str = "ingredient_use"
    basis: Optional[str] = None
    source_ids: list[str] = field(default_factory=list)
    less_specific_source: Optional[str] = None
    spoken_unit: Optional[str] = None
    rejected_as_authority: list[str] = field(default_factory=list)
    raw_phrase: Optional[str] = None
    preparation: str = ""
    note: str = ""


@dataclass
class Reconciliation:
    run: Run
    claims: list[ReportClaim] = field(default_factory=list)
    same_statement: list[list[str]] = field(default_factory=list)
    flag_discrepancy: list[list[str]] = field(default_factory=list)
    candidate_links: list[list[str]] = field(default_factory=list)
    visible_counts: list[dict] = field(default_factory=list)
    excluded_as_instruction: list[str] = field(default_factory=list)
    ratio_groups: list[dict] = field(default_factory=list)
    variant_groups: list[dict] = field(default_factory=list)
    mentions_without_amount: list[str] = field(default_factory=list)
    distinct_uses: list[list[str]] = field(default_factory=list)
    source_types: list[str] = field(default_factory=list)

    def claim_for(self, subject: str) -> Optional[ReportClaim]:
        for claim in self.claims:
            if claim.subject == subject:
                return claim
        return None


# --- reading the input -----------------------------------------------------

def _root_track(tracks: dict, track_id: str, seen: Optional[set] = None) -> str:
    """Follow derived_from to whatever this track was made from.

    An automatic caption of a sentence and the sentence are one witness. The
    root is how two records announce that they are the same statement.
    """
    seen = seen or set()
    while track_id in tracks and track_id not in seen:
        seen.add(track_id)
        parent = tracks[track_id].get("derived_from")
        if not parent:
            break
        track_id = parent
    return track_id


_ORIGIN = {
    "automatic": "automatic",
    "translation": "translation",
    "dubbed": "dubbed",
    "possibly_translated": "unknown",
}


def build_evidence(payload: dict, columns: Optional[list[str]] = None) -> list[Evidence]:
    columns = columns or DEFAULT_COLUMNS
    tracks = payload.get("tracks", {}) or {}
    out: list[Evidence] = []
    for row in payload.get("observations", []) or []:
        record = dict(zip(columns, row))
        track_id = str(record.get("track_id", ""))
        track = tracks.get(track_id, {})
        languages = track.get("languages") or []
        anchor_s = record.get("anchor_s")
        anchor_ms = int(round(float(anchor_s) * 1000)) if anchor_s is not None else None
        content = str(record.get("content", ""))
        flags: list[str] = []
        # Square brackets are the reviewer describing the moment, not the
        # cook speaking. It is reported, and must never be quoted as said.
        if "[" in content and "]" in content:
            flags.append("reported_paraphrase")
        out.append(Evidence(
            id=str(record.get("id", "")),
            source=track.get("source", "user"),
            raw=content,
            lineage_id=f"{_root_track(tracks, track_id)}@{anchor_ms}",
            track_id=track_id,
            derived_from=track.get("derived_from"),
            origin=_ORIGIN.get(track.get("kind", ""), "original"),
            anchor_ms=anchor_ms,
            language=track.get("language") or (languages[0] if languages else "und"),
            script=track.get("script", ""),
            role=_role_of(content, track.get("source", "user")),
            quality_flags=flags,
            reader="supplied-observation",
        ))
    return out


def _role_of(text: str, source: str) -> str:
    if source == "visual":
        return "visual"
    if L.TIMER_PATTERN.search(L.normalise(text)):
        return "timer"
    mentions, _left = attach(text)
    if mentions:
        return "ingredient"
    if L.has_any_word(text, L.ACTION_WORDS):
        return "action"
    if L.has_any_word(text, L.STATE_WORDS):
        return "state"
    return "note"


# --- what kind of number is this ------------------------------------------

def _is_narrative(text: str) -> bool:
    return L.has_any(text, L.NARRATIVE_MARKERS) is not None


def _is_variant(text: str) -> bool:
    return L.has_any(text, L.VARIANT_MARKERS) is not None


def _looks_like_bundle(text: str) -> bool:
    mentions, _left = attach(text)
    return sum(1 for m in mentions if m.amount and m.amount.is_numeric) >= BUNDLE


# --- reconciling one ingredient -------------------------------------------

@dataclass
class _Candidate:
    evidence: Evidence
    amount: Q.Amount
    preparation: str


def _reconcile_group(subject: str, candidates: list[_Candidate],
                     report: Reconciliation) -> ReportClaim:
    """Settle one ingredient's amount across every source that mentioned it."""
    claim = ReportClaim(subject=subject,
                        source_ids=[c.evidence.id for c in candidates],
                        preparation=next((c.preparation for c in candidates
                                          if c.preparation), ""))

    numeric = [c for c in candidates if c.amount.is_numeric]
    vague = [c for c in candidates if c.amount.status == "vague"]
    if not numeric:
        if vague:
            claim.status = "vague"
            claim.raw_phrase = vague[0].amount.raw
            claim.source_ids = [c.evidence.id for c in vague]
        else:
            claim.status = "unknown"
            report.mentions_without_amount.append(subject)
        return claim

    independent = [c for c in numeric if not c.evidence.is_derived]
    derived = [c for c in numeric if c.evidence.is_derived]

    if not independent:
        # Only a generated caption said this. It is a reading of something
        # we never heard, so it is a proposal, not an amount.
        chosen = derived[0]
        claim.status = "review"
        claim.note = "only a derived caption carried this number"
        _publish(claim, chosen, [c.evidence.id for c in derived])
        return claim

    chosen, supporting, conflicting = _choose(independent, claim)
    _publish(claim, chosen, supporting)
    claim.status = "explicit"

    if conflicting:
        # Two sources we have no reason to rank. Publishing either one would
        # be a coin toss presented as a fact.
        claim.status = "conflict"
        claim.value = claim.range = claim.unit = None
        claim.note = "sources disagree and neither is better placed"
        for other in conflicting:
            claim.alternatives_note(other) if False else None
        claim.source_ids = supporting + [c.evidence.id for c in conflicting]
        return claim

    for candidate in derived:
        if Q.equivalent(candidate.amount, chosen.amount) or \
                Q.compatible_precision(candidate.amount, chosen.amount) or \
                Q.compatible_precision(chosen.amount, candidate.amount):
            pair = sorted([candidate.evidence.id, chosen.evidence.id])
            if pair not in report.same_statement:
                report.same_statement.append(pair)
        else:
            # A caption generated from speech cannot outvote the speech. It
            # also cannot be ignored: the disagreement is the finding.
            report.flag_discrepancy.append(
                [candidate.evidence.id] + supporting)
            claim.rejected_as_authority.append(candidate.evidence.id)
            claim.status = "review"
            claim.note = ("an automatic caption of this line read a different "
                          "amount")
    return claim


def _choose(independent: list[_Candidate], claim: ReportClaim
            ) -> tuple[_Candidate, list[str], list[_Candidate]]:
    """Pick between sources that each saw the thing for themselves."""
    chosen = independent[0]
    supporting = [chosen.evidence.id]
    conflicting: list[_Candidate] = []
    for other in independent[1:]:
        if Q.equivalent(other.amount, chosen.amount):
            supporting.append(other.evidence.id)
        elif Q.compatible_precision(chosen.amount, other.amount):
            # "Quarter spoon" and "1/4 Tsp" agree; the label is simply more
            # specific, and the spoon size is the label's claim, not the cook's.
            claim.less_specific_source = chosen.evidence.id
            claim.spoken_unit = chosen.amount.unit
            chosen = other
            supporting.append(other.evidence.id)
        elif Q.compatible_precision(other.amount, chosen.amount):
            claim.less_specific_source = other.evidence.id
            claim.spoken_unit = other.amount.unit
            supporting.append(other.evidence.id)
        else:
            conflicting.append(other)
    return chosen, supporting, conflicting


def _publish(claim: ReportClaim, candidate: _Candidate, source_ids: list[str]) -> None:
    claim.value = candidate.amount.value
    claim.range = candidate.amount.range
    # "2 carrots" has no unit word, and the unit is not missing - it is a
    # count of whole things. Leaving it blank reads as an unknown measure.
    claim.unit = candidate.amount.unit or "count"
    claim.raw_phrase = candidate.amount.raw
    claim.source_ids = source_ids


def _alternatives_note(*_args, **_kwargs) -> None:
    return None


ReportClaim.alternatives_note = _alternatives_note  # type: ignore[attr-defined]


# --- the whole case --------------------------------------------------------

def reconcile(payload: dict, columns: Optional[list[str]] = None) -> Reconciliation:
    """Observations in, a decided result out.

    Only the `input` half of a fixture ever reaches here. The case id, the
    URL and the expectations stay in the test, because a reconciler that can
    see the answer is not being tested.
    """
    evidence = build_evidence(payload, columns)
    run = Run(run_id="offline", evidence=evidence)
    report = Reconciliation(run=run)

    access = payload.get("access", {}) or {}
    reachable = {k for k, v in access.items() if v == "available"}
    report.source_types = sorted({e.source for e in evidence})

    if not evidence and not reachable:
        # Nothing was ever inspected. Saying the video has no narration here
        # would be a claim about footage we could not open.
        run.result_kind = "error"
        run.reason = "access_insufficient"
        run.presence = {"speech": "unknown", "overlay": "unknown", "visual": "unknown"}
        run.branches = {
            name: BranchStatus("unavailable", "the media could not be reached",
                               retryable=True)
            for name in ("speech", "overlay", "visual")
        }
        return report

    for name, key in (("speech", "audio"), ("overlay", "captions"), ("visual", "frames")):
        state = access.get(key, "unknown")
        seen = [e for e in evidence if e.source in _SOURCES_FOR[name]]
        if state == "available":
            run.branches[name] = BranchStatus("ok" if seen else "empty",
                                              "" if seen else "inspected, nothing usable")
            run.presence[name] = "present" if seen else "absent"
        elif state == "unavailable":
            run.branches[name] = BranchStatus("unavailable", "not reachable",
                                              retryable=True)
            run.presence[name] = "unknown"
        else:
            run.branches[name] = BranchStatus("skipped", "no record of this source")
            run.presence[name] = "unknown"

    groups: dict[str, list[list[_Candidate]]] = {}
    durations: list[tuple[Evidence, Q.Amount]] = []

    # What each statement is about, learned from the sources that saw it for
    # themselves. A caption generated from speech often carries only the
    # number - "दो टेबलस्पून" with no noun - and without this it would look
    # like a quantity of nothing and be thrown away, taking the disagreement
    # it was about to reveal with it.
    subject_of: dict[str, list] = {}
    for record in evidence:
        if record.is_derived:
            continue
        found, _left = attach(record.raw)
        if found:
            subject_of.setdefault(record.lineage_id, []).extend(found)

    for record in sorted(evidence, key=lambda e: (e.time_ms or 0, e.id)):
        mentions, leftover = attach(record.raw)
        if record.is_derived and not mentions and leftover:
            parents = subject_of.get(record.lineage_id, [])
            inherited = []
            for parent, amount in zip(parents, leftover):
                if amount.kind in ("quantity", "count"):
                    copy = type(parent)(name=parent.name, raw_span=record.raw,
                                        amount=amount, preparation="")
                    inherited.append(copy)
            if inherited:
                mentions, leftover = inherited, leftover[len(inherited):]
        narrative = _is_narrative(record.raw)
        variant = _is_variant(record.raw)
        bundle = _looks_like_bundle(record.raw)

        if record.source == "visual" or record.role == "timer":
            _visual(record, mentions, report)
            continue
        if narrative:
            # A number inside a story is not a measurement. Keeping it would
            # put forty kilos of carrots in a recipe for six.
            report.excluded_as_instruction.append(record.id)
            continue
        if variant:
            report.variant_groups.append({
                "source_id": record.id,
                "name": _variant_name(record.raw),
                "items": [m.name for m in mentions],
            })
            continue
        if bundle and not reachable & {"frames"}:
            # A bundle of amounts read off a caption, with no footage to show
            # any of them going in, describes proportions. Which batch it
            # describes is exactly what nobody said.
            report.ratio_groups.append(_ratio(record, mentions))
            continue

        for amount in leftover:
            if amount.kind in ("duration", "setting"):
                durations.append((record, amount))
            else:
                # A number with no ingredient anywhere near it is not an
                # amount of anything.
                if record.id not in report.excluded_as_instruction:
                    report.excluded_as_instruction.append(record.id)

        for mention in mentions:
            if mention.amount is None:
                report.mentions_without_amount.append(mention.name)
                continue
            candidate = _Candidate(record, mention.amount, mention.preparation)
            _place(groups.setdefault(mention.name, []), candidate)

    for subject, uses in groups.items():
        if len(uses) > 1:
            report.distinct_uses.append(
                [group[0].evidence.id for group in uses])
        for group in uses:
            report.claims.append(_reconcile_group(subject, group, report))

    for record, amount in durations:
        report.claims.append(ReportClaim(
            subject=_describe(record), value=amount.value, range=amount.range,
            unit=amount.unit, status="explicit",
            role="stated_duration" if amount.kind == "duration" else "setting",
            source_ids=[record.id], raw_phrase=amount.raw,
        ))

    _instruction_only(evidence, report)
    _link_views(evidence, report)
    _build_events(run, report)
    run.result_kind, run.reason = _classify(run, report, reachable)
    return report


_SOURCES_FOR = {
    "speech": {"speech"},
    "overlay": {"overlay", "subtitle"},
    "visual": {"visual"},
}


def _visual(record: Evidence, mentions, report: Reconciliation) -> None:
    """What the camera showed is an observation, never an instruction.

    Four pods on a palm is a photograph of four pods. It tells a reader
    something useful and it does not establish a dose, and a stopwatch on the
    counter is not a cooking time.
    """
    report.excluded_as_instruction.append(record.id)
    if record.role == "timer" or L.TIMER_PATTERN.search(L.normalise(record.raw)):
        return
    for mention in mentions:
        if mention.amount and mention.amount.is_numeric:
            report.visible_counts.append({
                "source_id": record.id,
                "value": mention.amount.value,
                "subject": mention.name,
            })


def _variant_name(text: str) -> str:
    """"Halwai style", not "style" - the qualifier is the whole point."""
    marker = L.has_any(text, L.VARIANT_MARKERS)
    if not marker:
        return "variant"
    folded = L.fold_punctuation(text)
    index = folded.lower().find(marker)
    before = folded[:index].split()
    return f"{before[-1]} {marker}".strip() if before else marker


def _ratio(record: Evidence, mentions) -> dict:
    priced = [m for m in mentions if m.amount and m.amount.is_numeric]
    first = priced[0]
    basis = " ".join(x for x in [
        "per", first.amount.value, first.amount.unit, first.name] if x)
    group = {
        "source_id": record.id,
        "basis": basis,
        "actual_batch_size": None,
        "items": [],
    }
    for mention in priced[1:]:
        group["items"].append({
            "subject": mention.name,
            "value": mention.amount.value,
            "range": mention.amount.range,
            "unit": mention.amount.unit,
        })
    return group


def _place(uses: list[list[_Candidate]], candidate: _Candidate) -> None:
    """Same ingredient, same moment: one use. Minutes apart: two."""
    when = candidate.evidence.time_ms or 0
    for group in uses:
        if any(abs((c.evidence.time_ms or 0) - when) <= SAME_USE_MS for c in group):
            group.append(candidate)
            return
    uses.append([candidate])


def _describe(record: Evidence) -> str:
    """A short subject for a claim that is about the step, not an ingredient."""
    action = L.has_any_word(record.raw, L.ACTION_WORDS)
    state = L.has_any_word(record.raw, L.STATE_WORDS)
    return action or state or "step"


def _instruction_only(evidence: list[Evidence], report: Reconciliation) -> None:
    """Keep an instruction that carries no number, so it is not lost."""
    for record in evidence:
        if record.source == "visual" or record.id in report.excluded_as_instruction:
            continue
        if record.role not in ("action", "state"):
            continue
        if any(record.id in claim.source_ids for claim in report.claims):
            continue
        report.claims.append(ReportClaim(
            subject=record.raw.strip(), status="unknown", role="unknown",
            source_ids=[record.id],
            note="an instruction with nothing to measure",
        ))


def _link_views(evidence: list[Evidence], report: Reconciliation) -> None:
    """Offer a nearby view for a cue, without claiming they are the same moment.

    A candidate link is a suggestion for a reader to check, which is why it
    never becomes a shared timestamp. A transcript mentioning a pan gives no
    verified time for a visible pan.
    """
    views = [e for e in evidence if e.source == "visual"]
    for record in evidence:
        if record.source == "visual" or record.role == "timer":
            continue
        for view in views:
            if view.role == "timer" or L.TIMER_PATTERN.search(L.normalise(view.raw)):
                continue
            gap = abs((record.time_ms or 0) - (view.time_ms or 0))
            # A stated time with a view of the step beside it is worth
            # offering too: "seven to eight minutes" says nothing about what
            # the pan should look like, and the frame might.
            timed = any(a.kind in ("duration", "setting")
                        for a in Q.scan(record.raw))
            if gap <= LINK_WINDOW_MS and (timed or _compatible(record.raw, view.raw)):
                pair = [record.id, view.id]
                if pair not in report.candidate_links:
                    report.candidate_links.append(pair)

    # A written instruction and a spoken one that say the same thing, on
    # separate clocks, are the same instruction seen twice.
    spoken = [e for e in evidence if e.source == "speech"]
    written = [e for e in evidence if e.source == "overlay"]
    for left in written:
        for right in spoken:
            if left.lineage_id == right.lineage_id:
                continue
            gap = abs((left.time_ms or 0) - (right.time_ms or 0))
            action = L.has_any_word(left.raw, L.ACTION_WORDS)
            if gap <= LINK_WINDOW_MS and action and \
                    L.has_any_word(right.raw, L.ACTION_WORDS) == action:
                pair = [left.id, right.id]
                if pair not in report.candidate_links:
                    report.candidate_links.append(pair)


def _compatible(text: str, view: str) -> bool:
    """Does this view plausibly show what that line was talking about?"""
    left = {n for n, _s, _e in L.find_ingredients(text)}
    right = {n for n, _s, _e in L.find_ingredients(view)}
    if left & right:
        return True
    action = L.has_any_word(text, L.ACTION_WORDS)
    return bool(action and L.has_any_word(view, L.ACTION_WORDS + L.STATE_WORDS))


def _build_events(run: Run, report: Reconciliation) -> None:
    """Group the settled claims into things that happened, in order."""
    by_time: dict[int, list[ReportClaim]] = {}
    for claim in report.claims:
        if claim.role not in ("ingredient_use", "stated_duration", "setting"):
            continue
        times = [run.by_id(i).time_ms for i in claim.source_ids if run.by_id(i)]
        times = [t for t in times if t is not None]
        by_time.setdefault(min(times) if times else 0, []).append(claim)

    for index, (when, claims) in enumerate(sorted(by_time.items()), start=1):
        uses = []
        parameters = []
        for claim in claims:
            if claim.role == "ingredient_use":
                uses.append(IngredientUse(
                    name=claim.subject,
                    amount=Claim(
                        raw_phrase=claim.raw_phrase, value=claim.value,
                        unit=claim.unit, range=claim.range, status=claim.status,
                        scope=claim.scope, role=claim.role,
                        evidence_ids=claim.source_ids,
                        alternatives=[Alternative(source_id=i, raw="")
                                      for i in claim.rejected_as_authority],
                        note=claim.note,
                    ),
                    name_evidence_ids=claim.source_ids,
                    preparation=claim.preparation,
                    event_id=f"e{index}",
                ))
            else:
                parameters.append(Claim(
                    kind="duration" if claim.role == "stated_duration" else "setting",
                    raw_phrase=claim.raw_phrase, value=claim.value,
                    unit=claim.unit, range=claim.range, status=claim.status,
                    role=claim.role, evidence_ids=claim.source_ids,
                ))
        run.events.append(Event(
            id=f"e{index}", action="add " + ", ".join(u.name for u in uses)
            if uses else "step",
            stage="unknown", start_ms=when, end_ms=when,
            evidence_ids=sorted({i for c in claims for i in c.source_ids}),
            uses=uses, parameters=parameters,
        ))


def _classify(run: Run, report: Reconciliation, reachable: set) -> tuple[str, str]:
    useful = [c for c in report.claims if c.role == "ingredient_use"]
    actions = [e for e in run.evidence if e.role in ("action", "state")]
    if not useful and not actions:
        # Looked at, and there was nothing there. Different from not looking.
        return "insufficient", "the parts we inspected carried no cooking content"
    if not useful:
        return "notes", "actions were visible but nothing identifiable was added"
    if "frames" not in reachable or report.source_types == ["subtitle"]:
        return "partial", "only part of the recording could be read"
    unsettled = sum(1 for c in useful if c.status in ("review", "conflict", "unknown"))
    if unsettled:
        return "partial", f"{unsettled} amounts still need checking"
    return "draft", ""
