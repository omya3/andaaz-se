"""The recipe schema.

The whole point of this project is honesty about what dadi actually said,
so every quantity carries its original phrase and a confidence level.
"""
from dataclasses import dataclass, field, asdict
from typing import Literal, Optional

Confidence = Literal["stated", "estimated", "unknown"]


@dataclass
class Ingredient:
    name: str
    # What she literally said, e.g. "thoda sa" or "do chammach".
    said: str
    # Our best rendering. None when we genuinely cannot say.
    amount: Optional[str] = None
    confidence: Confidence = "unknown"
    # Why we estimated what we did. Shown in the UI, never hidden.
    note: str = ""

    @property
    def is_vague(self) -> bool:
        return self.confidence != "stated"


@dataclass
class Checkpoint:
    """A moment where she pointed at the pan instead of describing it.

    This is the feature that makes the project worth building: we pull the
    actual video frame at `t_seconds` so the reader can see what she meant.
    """
    t_seconds: float
    # Her words that triggered it, e.g. "ab aisa dikhna chahiye".
    cue: str
    # What the reader should be looking for.
    look_for: str
    image_path: Optional[str] = None


@dataclass
class Step:
    number: int
    instruction: str
    t_seconds: float
    checkpoints: list[Checkpoint] = field(default_factory=list)


@dataclass
class Recipe:
    title: str
    serves: str = ""
    ingredients: list[Ingredient] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    source_video: str = ""
    transcript_language_mix: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def vague_count(self) -> int:
        return sum(1 for i in self.ingredients if i.is_vague)

    @property
    def checkpoint_count(self) -> int:
        return sum(len(s.checkpoints) for s in self.steps)


# ---------------------------------------------------------------------------
# Evidence layer
#
# Everything above this line is the first-week schema: a recipe, rendered.
# Everything below is what the recipe is *made of*. The rule is that no field
# above may be filled in without a record below that supports it.
#
# The projection runs one way only: evidence -> events -> recipe. Nothing
# reads back the other way.
# ---------------------------------------------------------------------------

SourceKind = Literal["speech", "subtitle", "overlay", "visual", "user"]
Origin = Literal["original", "automatic", "translation", "dubbed", "unknown"]
ClaimStatus = Literal[
    "explicit",   # a source stated it plainly
    "vague",      # a source said it, but not as a number ("thoda sa")
    "unknown",    # nobody said it
    "conflict",   # two sources we trust equally disagree
    "review",     # we read something, but not well enough to publish
    "confirmed",  # the cook checked it
]
Scope = Literal["main", "component", "variant", "ratio", "background"]
NumberRole = Literal[
    "ingredient_use",    # how much went in
    "reference_ratio",   # proportions, not this batch
    "stated_duration",   # "for 7 to 8 minutes"
    "timer_display",     # a stopwatch in shot
    "visible_count",     # four pods on a palm
    "setting",           # five whistles, medium flame
    "background",        # a number in a story
    "unknown",
]
ResultKind = Literal["draft", "partial", "notes", "insufficient", "error"]
BranchState = Literal["ok", "empty", "skipped", "unavailable", "failed", "partial"]


@dataclass
class Evidence:
    """One thing one reader observed at one moment.

    Immutable once created. `raw` is kept exactly as read - no cleanup, no
    normalising, no translation. Everything downstream points back here by id.
    """
    id: str
    source: SourceKind
    raw: str
    # Which physical source this came from. Two records that share a lineage
    # are one witness seen twice, not two witnesses. An auto-caption of a
    # sentence carries the lineage of the speech it was generated from.
    lineage_id: str = ""
    track_id: str = ""
    derived_from: Optional[str] = None
    origin: Origin = "unknown"
    # Times are integer milliseconds on the media clock. A reading with no
    # known span (a reported observation, a note) carries anchor_ms instead.
    start_ms: Optional[int] = None
    end_ms: Optional[int] = None
    anchor_ms: Optional[int] = None
    language: str = "und"
    script: str = ""
    role: str = ""                 # title, ingredient, action, setting, state...
    frame_ids: list[str] = field(default_factory=list)
    bbox: Optional[tuple[int, int, int, int]] = None
    quality_flags: list[str] = field(default_factory=list)
    reader: str = ""               # tesseract-5.5.0, transcribe, nova-lite, user
    support: int = 1               # how many distinct frames carried this read
    # Of those frames, how many read the published numbers the same way.
    numeric_support: int = 0

    @property
    def time_ms(self) -> Optional[int]:
        """Best single point in time for this record, if it has one."""
        if self.anchor_ms is not None:
            return self.anchor_ms
        return self.start_ms

    @property
    def is_derived(self) -> bool:
        return self.derived_from is not None


@dataclass
class Alternative:
    """A reading we did not publish, kept so the cook can pick it."""
    source_id: str
    raw: str
    value: Optional[str] = None
    unit: Optional[str] = None


@dataclass
class Claim:
    """A number (or the honest absence of one) and what holds it up.

    `value` is non-null only when `status` is explicit or confirmed. Vague,
    unknown, conflict and review all publish nothing - that is the point.
    """
    kind: str = "quantity"         # quantity, duration, setting, count, yield
    raw_phrase: Optional[str] = None
    value: Optional[str] = None
    unit: Optional[str] = None
    range: Optional[list[str]] = None
    status: ClaimStatus = "unknown"
    role: NumberRole = "unknown"
    scope: Scope = "main"
    basis: Optional[str] = None    # ratios are meaningless without one
    evidence_ids: list[str] = field(default_factory=list)
    # Kept apart because the number and its unit can come from different
    # readers: a cook says "quarter spoon", the label says "1/4 Tsp".
    value_evidence_ids: list[str] = field(default_factory=list)
    unit_evidence_ids: list[str] = field(default_factory=list)
    alternatives: list[Alternative] = field(default_factory=list)
    note: str = ""

    @property
    def is_published(self) -> bool:
        return self.status in ("explicit", "confirmed") and (
            self.value is not None or self.range is not None
        )


@dataclass
class IngredientUse:
    name: str
    # Stable for the life of the run, because `name` is not: the cook can
    # rename this, and a question that points at the old name points at
    # nothing afterwards. Empty on records saved before this existed.
    use_id: str = ""
    amount: Claim = field(default_factory=Claim)
    identity_status: Literal["stated", "uncertain", "unknown"] = "stated"
    name_evidence_ids: list[str] = field(default_factory=list)
    preparation: str = ""          # "rinsed", "cubed", "chopped"
    event_id: Optional[str] = None  # null for list-only items


@dataclass
class Event:
    """One thing that happened in the pan, with everything that witnessed it.

    `action` is generated from fields that have evidence behind them. `quote`
    is the source text it was generated from, kept verbatim and labelled as a
    quotation, because raw text read off a video is untrusted input and must
    never be rendered as something the app is telling the reader to do.
    """
    id: str
    action: str
    quote: str = ""
    stage: str = "unknown"
    start_ms: Optional[int] = None
    end_ms: Optional[int] = None
    evidence_ids: list[str] = field(default_factory=list)
    uses: list[IngredientUse] = field(default_factory=list)
    parameters: list[Claim] = field(default_factory=list)
    checkpoint_frame_id: Optional[str] = None
    order_flags: list[str] = field(default_factory=list)
    # The component this step belongs to, when the video makes more than one
    # thing. Empty means the dish itself.
    component: str = ""


@dataclass
class Question:
    """Something we could not settle, put to the cook instead of guessed."""
    id: str
    field_path: str
    prompt: str
    options: list[Alternative] = field(default_factory=list)
    source_ids: list[str] = field(default_factory=list)
    # Why this could not be settled, in words the cook can act on.
    why: str = ""
    response: Optional[str] = None
    history: list[str] = field(default_factory=list)


@dataclass
class BranchStatus:
    """Why a reader produced nothing.

    `empty` and `failed` must never be collapsed. "She didn't say anything"
    and "the speech service timed out" look identical in a recipe and are
    opposite facts about the video.
    """
    state: BranchState = "skipped"
    reason: str = ""
    retryable: bool = False


@dataclass
class Run:
    run_id: str
    schema_version: int = 1
    duration_ms: Optional[int] = None
    result_kind: ResultKind = "error"
    reason: str = ""
    branches: dict[str, BranchStatus] = field(default_factory=dict)
    presence: dict[str, str] = field(default_factory=dict)  # speech/overlay/visual
    coverage: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    evidence: list[Evidence] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    # frame id -> path on disk. Only frames that were written and reopened
    # successfully get in here, so photo_count never overstates.
    photos: dict[str, str] = field(default_factory=dict)
    # evidence id -> a cropped picture of exactly what was read there, so a
    # question can show its own source rather than a frame from nearby.
    crops: dict[str, str] = field(default_factory=dict)
    source_video: str = ""
    workdir: str = ""

    def by_id(self, evidence_id: str) -> Optional[Evidence]:
        for ev in self.evidence:
            if ev.id == evidence_id:
                return ev
        return None

    @property
    def published_quantities(self) -> int:
        n = 0
        for e in self.events:
            n += sum(1 for u in e.uses if u.amount.is_published)
            n += sum(1 for p in e.parameters if p.is_published)
        return n

    @property
    def photo_count(self) -> int:
        """Only frames that are actually on disk are counted."""
        return sum(1 for e in self.events
                   if e.checkpoint_frame_id and e.checkpoint_frame_id in self.photos)

    def to_dict(self) -> dict:
        return asdict(self)
