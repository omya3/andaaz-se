"""Turn a timestamped transcript into a structured, honest recipe.

Design rule for this whole file: we would rather say "she didn't specify"
than print a confident wrong number. A recipe that lies is worse than no
recipe, and the honesty is the thing judges will remember.
"""
import json
import re

import boto3

from . import config
from .models import Checkpoint, Ingredient, Recipe, Step

SYSTEM_PROMPT = """\
You are helping preserve a family recipe. The transcript below is an elderly \
Indian home cook narrating while she cooks. She switches between Hindi and \
English, she rarely gives exact measurements, and she often points at the pan \
instead of describing it.

Your job is to turn her commentary into a recipe a first-timer can follow, \
WITHOUT inventing precision she never gave.

Three rules you must not break:

1. QUANTITIES. For every ingredient, record what she literally said in `said`.
   - If she gave a real measure ("do chammach", "ek cup"), set confidence
     "stated" and put the converted amount in `amount`.
   - If she was vague ("thoda sa", "andaaz se", "zaroorat ke hisaab se"), set
     confidence "estimated", put a sensible RANGE in `amount` (e.g. "1-2 tbsp"),
     and in `note` explain the basis, e.g. "she didn't specify; typical for
     500 g carrots". Never present an estimate as if she said it.
   - If you genuinely cannot tell, set confidence "unknown" and amount null.

2. VISUAL CHECKPOINTS. She will say things like "ab aisa dikhna chahiye",
   "is tarah", "dekho", "jab tak aise na ho jaye", "bas itna". These are
   moments where the information is in what she is SHOWING, not saying.
   For each one, emit a checkpoint with the timestamp, her exact cue, and
   `look_for`: what a beginner should be checking at that moment.
   Be generous here - these are the most valuable part of the recipe.

3. STEPS. Keep her order. Each step gets the timestamp where it begins, so
   the reader can jump back to that point in the video.

Return ONLY valid JSON matching this shape, no prose, no markdown fence:

{
  "title": "string, the dish name",
  "serves": "string, e.g. '4 people' or '' if she never said",
  "ingredients": [
    {"name": "...", "said": "...", "amount": "..." or null,
     "confidence": "stated"|"estimated"|"unknown", "note": "..."}
  ],
  "steps": [
    {"number": 1, "instruction": "...", "t_seconds": 12.4,
     "checkpoints": [
       {"t_seconds": 18.0, "cue": "ab aisa dikhna chahiye",
        "look_for": "carrots should have darkened and released their water"}
     ]}
  ]
}
"""


def _client():
    return boto3.client("bedrock-runtime", region_name=config.AWS_REGION)


def _format_transcript(segments: list[dict]) -> str:
    lines = []
    for s in segments:
        lang = f" [{s['lang']}]" if s.get("lang") else ""
        lines.append(f"[{s['start']:.1f}s]{lang} {s['text']}")
    return "\n".join(lines)


def _parse_json(text: str) -> dict:
    """Models sometimes wrap JSON in a fence despite being told not to."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"No JSON object in model output:\n{text[:500]}")
    return json.loads(text[start : end + 1])


def extract_recipe(segments: list[dict], source_video: str = "") -> Recipe:
    model_id = config.require("BEDROCK_MODEL_ID", config.BEDROCK_MODEL_ID)

    response = _client().converse(
        modelId=model_id,
        system=[{"text": SYSTEM_PROMPT}],
        messages=[{"role": "user", "content": [{"text": _format_transcript(segments)}]}],
        inferenceConfig={"maxTokens": 4096, "temperature": 0.2},
    )
    raw = response["output"]["message"]["content"][0]["text"]
    data = _parse_json(raw)

    ingredients = [
        Ingredient(
            name=i.get("name", ""),
            said=i.get("said", ""),
            amount=i.get("amount"),
            confidence=i.get("confidence", "unknown"),
            note=i.get("note", ""),
        )
        for i in data.get("ingredients", [])
    ]

    steps = []
    for s in data.get("steps", []):
        checkpoints = [
            Checkpoint(
                t_seconds=float(c.get("t_seconds", 0)),
                cue=c.get("cue", ""),
                look_for=c.get("look_for", ""),
            )
            for c in s.get("checkpoints", [])
        ]
        steps.append(
            Step(
                number=int(s.get("number", len(steps) + 1)),
                instruction=s.get("instruction", ""),
                t_seconds=float(s.get("t_seconds", 0)),
                checkpoints=checkpoints,
            )
        )

    return Recipe(
        title=data.get("title", "Untitled"),
        serves=data.get("serves", ""),
        ingredients=ingredients,
        steps=steps,
        source_video=source_video,
    )
