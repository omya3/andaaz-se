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
