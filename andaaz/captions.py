"""Reading the text that is in the picture.

A lot of Indian cooking videos have no narration at all. The instructions are
drawn onto the frames, and the soundtrack is music. Amazon Transcribe has
nothing to work with; the recipe is sitting there in the pixels.

This module reads it locally, with Tesseract, before any cloud call happens.
It does not decide what the text means - it only records, for each moment,
what was legible, how sure the reader was, and which frame to show the cook
if they want to check.

Two things it deliberately does not do:

  * It does not vote. Four readings of one caption are one witness seen four
    times. When they disagree about a digit, both digits survive as competing
    readings rather than the common one winning.
  * It does not repair. "174 tsp" stays "174 tsp" and is marked unusable.
    Turning it into "1/4 tsp" would be a guess wearing a number's clothes.
"""
from __future__ import annotations

import csv
import io
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PIL import Image, ImageFilter

from .attach import attach
from . import lexicon as L
from . import quantities as Q
from .media import Frame
from .models import Evidence

READER = "tesseract-local"

# How alike two strings must be before we call them the same caption.
SAME_TEXT = 0.85
# How far apart two readings may be and still be one caption, in ms.
SAME_GAP_MS = 1000


class TesseractMissing(RuntimeError):
    pass


def available() -> bool:
    return shutil.which("tesseract") is not None


def languages() -> list[str]:
    """Which Tesseract language packs are actually installed here."""
    if not available():
        return []
    out = subprocess.run(["tesseract", "--list-langs"],
                         capture_output=True, text=True)
    lines = [ln.strip() for ln in out.stdout.splitlines()[1:] if ln.strip()]
    return lines


def language_arg(preferred: list[str] | None = None) -> str:
    """Use a pack only if it is installed. Never silently fall back.

    Asking Tesseract for `hin` when the Hindi data is missing does not degrade
    gracefully - it fails. The caller is told what is missing instead.
    """
    have = set(languages())
    wanted = [p for p in (preferred or ["eng"]) if p in have]
    return "+".join(wanted) if wanted else "eng"


# --- image preparation -----------------------------------------------------
# Captions in these videos are nearly always white type. Two preparations
# cover most of it, and a third is kept in reserve for the hard frames where
# white text sits on something that is itself almost white - steam, a steel
# lid, a flour-dusted board.


def _white_mask(img: Image.Image, threshold: int = 215) -> Image.Image:
    arr = np.asarray(img.convert("RGB")).astype(np.int16)
    hit = (arr >= threshold).all(axis=2)
    return Image.fromarray(np.where(hit, 0, 255).astype(np.uint8), mode="L")


def _local_contrast(img: Image.Image, k: int = 28) -> Image.Image:
    """Subtract the background, keep what stands out from it.

    White letters on bright steam have almost no absolute contrast but plenty
    of local contrast. Blurring the frame gives an estimate of the background
    at every pixel; what survives the subtraction is the lettering.
    """
    gray = img.convert("L")
    background = gray.filter(ImageFilter.GaussianBlur(12))
    delta = np.asarray(gray).astype(np.int16) - np.asarray(background).astype(np.int16)
    return Image.fromarray(np.where(delta >= k, 0, 255).astype(np.uint8), mode="L")


@dataclass(frozen=True)
class Variant:
    name: str
    psm: int
    band: Optional[tuple[float, float]] = None   # vertical slice, as fractions
    prepare: str = "white"
    threshold: int = 215

    def render(self, img: Image.Image) -> tuple[Image.Image, int]:
        top = 0
        if self.band:
            lo, hi = self.band
            top = int(img.height * lo)
            img = img.crop((0, top, img.width, int(img.height * hi)))
        if self.prepare == "white":
            return _white_mask(img, self.threshold), top
        return _local_contrast(img, self.threshold), top


# The first pass. Cheap, and between them they find most captions: the band
# because subtitles live at the bottom, the full frame because plenty of
# creators put the important ones in the middle.
BASE_VARIANTS = [
    Variant("band-white", psm=6, band=(0.805, 0.975), prepare="white", threshold=215),
    Variant("full-white", psm=6, prepare="white", threshold=215),
]

# The retry pass, run only where the first pass found nothing or found a
# number it could not trust. Rechecking everything with these would triple
# the work for a handful of extra captions.
RETRY_VARIANTS = [
    Variant("full-white-strict", psm=11, prepare="white", threshold=230),
    Variant("full-contrast", psm=11, prepare="contrast", threshold=28),
]


# --- running the reader ----------------------------------------------------

@dataclass
class Reading:
    """One line of text, from one frame, by one variant."""
    frame_id: str
    frame_index: int
    time_ms: int
    text: str
    conf: float
    bbox: tuple[int, int, int, int]
    variant: str


def _tesseract_tsv(image: Image.Image, psm: int, lang: str) -> list[dict]:
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "page.png"
        image.save(png)
        out = subprocess.run(
            ["tesseract", str(png), "stdout", "-l", lang, "--psm", str(psm), "tsv"],
            capture_output=True, text=True,
        )
    if out.returncode != 0:
        return []
    rows = list(csv.DictReader(io.StringIO(out.stdout), delimiter="\t",
                               quoting=csv.QUOTE_NONE))
    return rows


def _lines_from_tsv(rows: list[dict], y_offset: int) -> list[tuple[str, float, tuple]]:
    """Group words into lines, keeping each line's box and mean confidence."""
    grouped: dict[tuple, list[dict]] = {}
    for row in rows:
        text = (row.get("text") or "").strip()
        if not text:
            continue
        try:
            conf = float(row.get("conf", -1))
        except ValueError:
            continue
        if conf < 0:
            continue
        key = (row.get("block_num"), row.get("par_num"), row.get("line_num"))
        grouped.setdefault(key, []).append({**row, "conf": conf, "text": text})

    lines = []
    for words in grouped.values():
        text = " ".join(w["text"] for w in words)
        if not text.strip():
            continue
        confs = [w["conf"] for w in words]
        try:
            lefts = [int(w["left"]) for w in words]
            tops = [int(w["top"]) for w in words]
            rights = [int(w["left"]) + int(w["width"]) for w in words]
            bottoms = [int(w["top"]) + int(w["height"]) for w in words]
        except (ValueError, KeyError):
            continue
        bbox = (min(lefts), min(tops) + y_offset, max(rights), max(bottoms) + y_offset)
        lines.append((text, sum(confs) / len(confs), bbox))
    return lines


def _join_stacked(lines: list[tuple[str, float, tuple]]) -> list[tuple[str, float, tuple]]:
    """Stack lines that belong to one caption card.

    Creators put "FIVE" over "WHISTLE" as two lines of one instruction.
    Read separately they are a number with nothing to count and a unit with
    no number; read together they are a step.
    """
    usable = [ln for ln in lines if not _looks_like_junk(ln[0])]
    usable.sort(key=lambda ln: (ln[2][1], ln[2][0]))
    out: list[tuple[str, float, tuple]] = list(lines)
    used: set[int] = set()
    for i, (text_a, conf_a, box_a) in enumerate(usable):
        if i in used:
            continue
        group = [(text_a, conf_a, box_a)]
        for j in range(i + 1, len(usable)):
            if j in used:
                continue
            text_b, conf_b, box_b = usable[j]
            prev = group[-1][2]
            height = max(prev[3] - prev[1], 1)
            gap = box_b[1] - prev[3]
            overlap = min(prev[2], box_b[2]) - max(prev[0], box_b[0])
            width = max(min(prev[2] - prev[0], box_b[2] - box_b[0]), 1)
            if 0 <= gap <= 1.5 * height and overlap / width >= 0.4:
                group.append((text_b, conf_b, box_b))
                used.add(j)
        if len(group) > 1:
            used.add(i)
            text = " ".join(g[0] for g in group)
            conf = sum(g[1] for g in group) / len(group)
            box = (min(g[2][0] for g in group), min(g[2][1] for g in group),
                   max(g[2][2] for g in group), max(g[2][3] for g in group))
            out.append((text, conf, box))
    return out


def _read_one(frame: Frame, variants: list[Variant], lang: str) -> list[Reading]:
    try:
        img = Image.open(frame.path).convert("RGB")
    except Exception:
        return []
    out: list[Reading] = []
    for variant in variants:
        prepared, y_offset = variant.render(img)
        rows = _tesseract_tsv(prepared, variant.psm, lang)
        lines = _lines_from_tsv(rows, y_offset)
        for text, conf, bbox in _join_stacked(lines):
            if len(_norm(text)) < 3:
                continue
            out.append(Reading(frame.id, frame.index, frame.time_ms,
                               text, conf, bbox, variant.name))
    return out


def _norm(text: str) -> str:
    """Fold for comparison only. Digits, slashes and dots are never dropped."""
    text = L.normalise(text).lower()
    text = re.sub(r"[^a-z0-9./ऀ-ॿ஀-௿]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _looks_like_junk(text: str) -> bool:
    """Reject strings that are mostly OCR noise rather than words."""
    norm = _norm(text)
    if len(norm) < 3:
        return True
    letters = sum(c.isalnum() for c in norm)
    if letters / max(len(norm), 1) < 0.55:
        return True
    # A line with no run of three letters is almost always edge noise.
    return not re.search(r"[a-zऀ-ॿ஀-௿]{3}", norm)


def _needs_retry(readings: list[Reading]) -> bool:
    """Should this frame get the expensive treatment?"""
    usable = [r for r in readings if not _looks_like_junk(r.text)]
    if not usable:
        return True
    for reading in usable:
        for amount in Q.scan(reading.text):
            if amount.flags or reading.conf < 70:
                return True
    return False


# --- merging ---------------------------------------------------------------

@dataclass
class CaptionRead:
    """One caption, as it was read across however many frames carried it."""
    text: str
    start_ms: int
    end_ms: int
    frame_ids: list[str] = field(default_factory=list)
    best_frame_id: str = ""
    conf: float = 0.0
    bbox: tuple[int, int, int, int] = (0, 0, 0, 0)
    variants: list[str] = field(default_factory=list)
    competing: list[str] = field(default_factory=list)
    quality_flags: list[str] = field(default_factory=list)
    # How many distinct frames read the published text's numbers the same
    # way. One frame agreeing with itself is not corroboration.
    numeric_support: int = 0
    # (text, frame_ids) for every individual read folded in here.
    raw_reads: list[tuple[str, list[str]]] = field(default_factory=list)

    @property
    def support(self) -> int:
        """Distinct frames, not distinct readings. Four reads of one frame is one."""
        return len(set(self.frame_ids))


def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def _numeric_tokens(text: str) -> list[str]:
    return re.findall(r"\d+(?:[./]\d+)?", L.normalise(text))


def _boxes_overlap(a: tuple, b: tuple) -> bool:
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def _region_match(a: tuple, b: tuple) -> bool:
    """Same patch of screen? Captions do not jump around between frames."""
    if not _boxes_overlap(a, b):
        return False
    overlap_x = min(a[2], b[2]) - max(a[0], b[0])
    overlap_y = min(a[3], b[3]) - max(a[1], b[1])
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return smaller > 0 and (overlap_x * overlap_y) / smaller >= 0.3


# Loose enough to pull a mangled read of one card together with a clean one,
# tight enough to keep TOMATO and CARROT - which follow each other in the
# same strip, a second apart - as two separate instructions.
SAME_CARD = 0.55
# Folding whole records together is a stronger claim than folding single
# reads, so it needs a stronger match.
SAME_CARD_STRICT = 0.75


def _different_subjects(a: str, b: str) -> bool:
    """Two captions that name different ingredients are two captions.

    Bottom-strip captions all sit in the same rectangle and follow each other
    a second apart, so region and time cannot separate them. The ingredient
    can, and must: merging TURMERIC into OIL would silently delete a step.
    """
    left = {name for name, _s, _e in L.find_ingredients(a)}
    right = {name for name, _s, _e in L.find_ingredients(b)}
    if not left or not right:
        return False
    if left == right:
        return False
    # One read lost a word off a compound name. Same ingredient, worse read.
    if len(left) == 1 and len(right) == 1:
        return not L.same_subject(next(iter(left)), next(iter(right)))
    return True


def merge(readings: list[Reading], interval_ms: int = 500) -> list[CaptionRead]:
    """Collapse repeated reads of one caption card into one record.

    Grouping is by screen region and time first, text second, and compared
    against the group's clearest read rather than its most recent one - a
    chain of progressively worse reads should not drag a card apart.

    It never votes on a number. When reads of one card disagree about a
    digit, every variant survives in `competing`, because a 1 misread as a 7
    is exactly the failure this project exists to catch.
    """
    usable = sorted(
        (r for r in readings if not _looks_like_junk(r.text)),
        key=lambda r: (r.time_ms, -r.conf),
    )
    groups: list[list[Reading]] = []
    anchors: list[Reading] = []
    for reading in usable:
        for position in range(len(groups) - 1, -1, -1):
            group = groups[position]
            if reading.time_ms - max(r.time_ms for r in group) > SAME_GAP_MS:
                continue
            anchor = anchors[position]
            if not _region_match(reading.bbox, anchor.bbox):
                continue
            if _different_subjects(reading.text, anchor.text):
                continue
            if _similar(reading.text, anchor.text) < SAME_CARD:
                continue
            group.append(reading)
            if reading.conf > anchor.conf:
                anchors[position] = reading
            break
        else:
            groups.append([reading])
            anchors.append(reading)

    out: list[CaptionRead] = []
    for group in groups:
        best_text, _best_conf = _best_text([(r.text, r.conf) for r in group])
        best = next(r for r in group if r.text == best_text)
        texts = [r.text for r in group]
        numeric_variants = {tuple(_numeric_tokens(t)) for t in texts}
        competing: list[str] = []
        if len(numeric_variants) > 1:
            seen: set[str] = set()
            for text in texts:
                key = str(tuple(_numeric_tokens(text)))
                if key not in seen:
                    seen.add(key)
                    competing.append(text)
        read = CaptionRead(
            text=best.text,
            start_ms=min(r.time_ms for r in group),
            end_ms=max(r.time_ms for r in group) + interval_ms,
            frame_ids=[r.frame_id for r in group],
            best_frame_id=best.frame_id,
            conf=sum(r.conf for r in group) / len(group),
            bbox=best.bbox,
            variants=sorted({r.variant for r in group}),
            competing=competing,
        )
        read.raw_reads = [(r.text, [r.frame_id]) for r in group]
        if read.conf < 70:
            read.quality_flags.append("low_confidence")
        if competing:
            read.quality_flags.append("unstable_numbers")
        out.append(read)
    return sorted(out, key=lambda r: r.start_ms)


def _best_text(items: list[tuple[str, float]]) -> tuple[str, float]:
    """The clearest *complete* read of a card.

    Two failure modes to avoid, pulling in opposite directions.

    A fragment is never the answer: "tsp" read at 97% confidence is cleaner
    than "TURMERIC - 1/4 tsp" at 48%, and publishing it turns an ingredient
    into a stray unit. So a short read swallowed by a longer one is dropped.

    Nor is the longest read: the full-frame pass drags in whatever the scene
    behind the caption happened to look like, which is how you get "\\ oat hoe
    eee WATER - 1.5 cup". So what remains is scored on how well it agrees
    with every other read of the same card. Scene noise appears once; the
    caption appears in all of them.
    """
    candidates = [
        (text, conf) for text, conf in items
        if not any(_contains(other, text)
                   and len(_norm(text)) < 0.6 * len(_norm(other))
                   for other, _c in items)
    ] or items

    def agreement(text: str) -> float:
        scores = [_similar(text, other) for other, _c in items]
        return sum(scores) / max(len(scores), 1)

    return max(candidates,
               key=lambda item: (item[1] * agreement(item[0]), len(_norm(item[0]))))


def _contains(outer: str, inner: str) -> bool:
    outer_n, inner_n = _norm(outer), _norm(inner)
    return len(inner_n) < len(outer_n) and inner_n in outer_n


def coalesce(reads: list[CaptionRead]) -> list[CaptionRead]:
    """Fold overlapping records of the same card together.

    Four preparations of one frame disagree about where a caption starts and
    what exactly it says, which leaves a static title card split across a
    dozen near-identical records. They are one caption. Fragments swallowed
    by a longer read of the same card go with them.
    """
    merged = sorted(reads, key=lambda r: (r.start_ms, -r.support))
    changed = True
    while changed:
        changed = False
        out: list[CaptionRead] = []
        for read in merged:
            for kept in out:
                # Strictly overlapping, not merely touching: one caption
                # ending as the next begins is the normal case, not a match.
                overlaps = read.start_ms < kept.end_ms and kept.start_ms < read.end_ms
                if not overlaps or not _region_match(read.bbox, kept.bbox):
                    continue
                if _different_subjects(read.text, kept.text):
                    continue
                if (_similar(read.text, kept.text) >= SAME_CARD_STRICT
                        or _contains(kept.text, read.text)
                        or _contains(read.text, kept.text)):
                    _absorb(kept, read)
                    changed = True
                    break
            else:
                out.append(read)
        merged = out
    for read in merged:
        _finish(read)
    return sorted(merged, key=lambda r: r.start_ms)


def _absorb(kept: CaptionRead, other: CaptionRead) -> None:
    winner, _conf = _best_text([(kept.text, kept.conf), (other.text, other.conf)])
    if winner == other.text and winner != kept.text:
        kept.text, kept.bbox, kept.best_frame_id = other.text, other.bbox, other.best_frame_id
    total = kept.support + other.support
    if total:
        kept.conf = (kept.conf * kept.support + other.conf * other.support) / total
    kept.start_ms = min(kept.start_ms, other.start_ms)
    kept.end_ms = max(kept.end_ms, other.end_ms)
    kept.frame_ids = kept.frame_ids + other.frame_ids
    kept.variants = sorted(set(kept.variants) | set(other.variants))
    kept.competing = kept.competing + [c for c in other.competing if c not in kept.competing]
    kept.raw_reads = getattr(kept, "raw_reads", []) + getattr(other, "raw_reads", [])


def _finish(read: CaptionRead) -> None:
    """Recount flags after coalescing, including how well the numbers hold up."""
    reads = getattr(read, "raw_reads", None) or [(read.text, read.frame_ids[:1])]
    published = tuple(_numeric_tokens(read.text))
    frames_agreeing = {
        frame_id
        for text, frame_ids in reads
        if tuple(_numeric_tokens(text)) == published
        for frame_id in frame_ids
    }
    read.numeric_support = len(frames_agreeing)
    variants = {tuple(_numeric_tokens(t)) for t, _ in reads}
    read.quality_flags = []
    if read.conf < 70:
        read.quality_flags.append("low_confidence")
    if len(variants) > 1:
        read.quality_flags.append("unstable_numbers")
        read.competing = []
        seen: set[tuple] = set()
        for text, _ in reads:
            key = tuple(_numeric_tokens(text))
            if key not in seen:
                seen.add(key)
                read.competing.append(text)
    if read.support < 2:
        read.quality_flags.append("single_frame")
    if published and read.numeric_support < 2:
        read.quality_flags.append("number_unconfirmed")


# Telling an instruction card from a fixture in the room.
#
# A kitchen set has a chalkboard on the wall. One of ours reads "Freshers /
# Coolers / Summer Beverages", and Tesseract makes "Fry hpi", "fry", "Fry
# heh" and "Fry hoist" of it. Each contains a cooking verb, so each became a
# step - thirteen of them in one video.
#
# Measured on the two videos we have, the separation is in how cleanly the
# text reads, and it is wide:
#
#   furniture, Gajar Ka Halwa    21.1 to 62.8, never higher
#   real cards, sambar clip      MIX WELL 95.1 and 94.2, COOKED WELL 93.4,
#                                WHISK SMOOTH 91.4
#
# Support is the weaker signal here and nearly led us wrong. `read_frames`
# skips near-identical consecutive frames on purpose, so support counts
# distinct-looking frames rather than seconds on screen: a card held for
# three seconds over a locked-off camera can score 1. Requiring support
# alone suppressed every instruction card in a synthetic reel test at 0.5,
# 1, 2 and 3 seconds.
#
# So either will do. A clean read is a card someone was meant to read; many
# agreeing reads are the same thing said a different way.
INSTRUCTION_CONF = 80.0
INSTRUCTION_SUPPORT = 5


def select(reads: list[CaptionRead]) -> tuple[list[CaptionRead], int]:
    """Keep what a reader could actually have meant; count what we threw away.

    Two ways in. Either several distinct frames carried the same text - real
    captions sit on screen for seconds - or the text contains a word we
    recognise as being about cooking. A single blurry frame of letters that
    match nothing is edge noise, and publishing it as a "caption note" would
    be worse than silence.

    The discarded count is reported, not hidden: it is how the cook knows
    parts of the clip were hard to read.
    """
    kept: list[CaptionRead] = []
    dropped = 0
    for read in reads:
        names = bool(L.find_ingredients(read.text))
        vague = L.is_vague(read.text) is not None
        verb = (L.has_any_word(read.text, L.ACTION_WORDS) is not None
                or L.has_any_word(read.text, L.STATE_WORDS) is not None
                or L.has_any_word(read.text, L.SETTING_WORDS) is not None)
        if names or vague:
            has_content = True
        elif L.find_unit(read.text)[0] in L.COUNTED_SETTINGS:
            # "WHISTLE" names a pressure stage even read once. It is a far
            # more specific thing to find than a bare verb, and a kitchen
            # set does not have one written on the wall.
            has_content = True
        elif verb:
            # Nothing here but a cooking word, which is all a misread of the
            # furniture ever has. It needs to read cleanly, or to have been
            # seen the same way across several distinct frames.
            has_content = (read.conf >= INSTRUCTION_CONF
                           or read.support >= INSTRUCTION_SUPPORT)
        else:
            has_content = False
        tokens = [t for t in _norm(read.text).split() if len(t) > 1]
        legible = read.support >= 2 and read.conf >= 70 and len(tokens) >= 2
        if has_content or legible:
            kept.append(read)
        else:
            dropped += 1

    # A short record sitting wholly inside a longer one that says the same
    # thing is the same caption read twice, not a second instruction.
    final: list[CaptionRead] = []
    for read in sorted(kept, key=lambda r: (-(r.end_ms - r.start_ms), -r.support)):
        swallowed = any(
            other.start_ms <= read.start_ms and read.end_ms <= other.end_ms
            and not _different_subjects(read.text, other.text)
            and _similar(read.text, other.text) >= SAME_CARD_STRICT
            for other in final
        )
        if swallowed:
            dropped += 1
        else:
            final.append(read)
    return sorted(final, key=lambda r: r.start_ms), dropped


# --- roles -----------------------------------------------------------------

def tag_role(text: str) -> str:
    """What kind of text this is. Wrong guesses here invent ingredients."""
    low = L.normalise(text).lower()
    if L.has_any(low, L.INCIDENTAL_MARKERS):
        return "incidental"
    if L.TIMER_PATTERN.search(low):
        return "timer"
    # Asked through attach, so that a card naming something the lexicon has
    # never met - "BUTTER - 100 g" - is still an ingredient card. Deciding
    # this on the lexicon alone meant our vocabulary silently decided what
    # counted as an ingredient at all.
    mentions, _leftover = attach(low)
    ingredients = L.find_ingredients(low)
    has_amount = bool(Q.scan(low)) or L.is_vague(low) is not None
    if mentions and has_amount:
        return "ingredient"
    if L.has_any_word(low, L.SETTING_WORDS) and Q.scan(low):
        return "setting"
    if L.find_unit(low)[0] in L.COUNTED_SETTINGS:
        # "WHISTLE" with the count unread is still a pressure stage.
        return "setting"
    # Action before state: "WHISK SMOOTH" is something to do, not something
    # to notice, and it is the doing that earns a frame of the pan.
    if L.has_any_word(low, L.ACTION_WORDS):
        return "action"
    if L.has_any_word(low, L.STATE_WORDS):
        return "state"
    if ingredients or mentions:
        return "ingredient_mention"
    if has_amount and len({c for _w, _a, c in L.near_ingredients(low)}) == 1:
        # An amount, and one word a couple of look-alike characters from an
        # ingredient we know. "1 thsp Desi Chee" is a tablespoon of ghee.
        # Calling it a mention is what gets it as far as being asked about;
        # it is never published on this basis.
        return "ingredient_mention"
    return "note"


# --- the branch ------------------------------------------------------------

def read_frames(frames: list[Frame], lang: str = "eng",
                on_progress: Callable[[str], None] = lambda _m: None,
                workers: int = 8, change_threshold: float = 0.004) -> list[Reading]:
    """Run the reader over a decoded clip.

    Near-identical consecutive frames are skipped, because a caption that sits
    still for three seconds does not need reading six times. One frame in
    every eight is read regardless, so a static camera with changing text is
    never missed.
    """
    if not available():
        raise TesseractMissing(
            "Tesseract is not installed. Install it with:  brew install tesseract"
        )

    scan: list[Frame] = []
    previous: Optional[np.ndarray] = None
    for position, frame in enumerate(frames):
        try:
            thumb = Image.open(frame.path).convert("L").resize((96, 54))
        except Exception:
            continue
        current = np.asarray(thumb).astype(np.int16)
        forced = position % 8 == 0 or position in (0, len(frames) - 1)
        if previous is None or forced:
            scan.append(frame)
        else:
            changed = float(np.mean(np.abs(current - previous) > 12))
            if changed > change_threshold:
                scan.append(frame)
        previous = current

    on_progress(f"Reading {len(scan)} of {len(frames)} frames")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        base = list(pool.map(lambda f: _read_one(f, BASE_VARIANTS, lang), scan))

    retry_frames = [f for f, readings in zip(scan, base) if _needs_retry(readings)]
    on_progress(f"Rechecking {len(retry_frames)} difficult frames")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        extra = list(pool.map(lambda f: _read_one(f, RETRY_VARIANTS, lang), retry_frames))

    readings: list[Reading] = []
    for batch in base:
        readings.extend(batch)
    for batch in extra:
        readings.extend(batch)
    return readings


def to_evidence(reads: list[CaptionRead], lang: str = "eng",
                track_id: str = "overlay") -> list[Evidence]:
    """Turn merged readings into immutable records the rest of the app cites."""
    out: list[Evidence] = []
    for n, read in enumerate(reads, start=1):
        flags = list(read.quality_flags)
        out.append(Evidence(
            id=f"o{n}",
            source="overlay",
            raw=read.text,
            # Burned-in text is one physical source per caption card. Every
            # frame that shows it is the same witness, which is why the
            # lineage is shared and support is counted separately.
            lineage_id=f"card{n}",
            track_id=track_id,
            origin="original",
            start_ms=read.start_ms,
            end_ms=read.end_ms,
            anchor_ms=read.start_ms,
            language=lang,
            script="Latn",
            role=tag_role(read.text),
            frame_ids=sorted(set(read.frame_ids)),
            bbox=read.bbox,
            quality_flags=flags,
            reader=READER,
            support=read.support,
            numeric_support=read.numeric_support,
        ))
    return out


def parse_srt(text: str, track_id: str, language: str = "und",
              origin: str = "unknown", prefix: str = "s") -> list[Evidence]:
    """Embedded subtitles, with their own timings kept exactly as given."""
    blocks = re.split(r"\n\s*\n", text.strip())
    out: list[Evidence] = []
    for n, block in enumerate(blocks, start=1):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        times = next((ln for ln in lines if "-->" in ln), None)
        if not times:
            continue
        try:
            start_raw, end_raw = [p.strip() for p in times.split("-->")[:2]]
            start_ms, end_ms = _srt_ms(start_raw), _srt_ms(end_raw)
        except (ValueError, IndexError):
            continue
        body = " ".join(ln for ln in lines if ln is not times and "-->" not in ln
                        and not ln.strip().isdigit()).strip()
        if not body:
            continue
        out.append(Evidence(
            id=f"{prefix}{n}", source="subtitle", raw=body,
            lineage_id=f"{track_id}:{n}", track_id=track_id, origin=origin,
            start_ms=start_ms, end_ms=end_ms, anchor_ms=start_ms,
            language=language, role=tag_role(body), reader="ffmpeg-srt",
        ))
    return out


def _srt_ms(stamp: str) -> int:
    stamp = stamp.replace(",", ".")
    hours, minutes, seconds = stamp.split(":")
    return int(round((int(hours) * 3600 + int(minutes) * 60 + float(seconds)) * 1000))
