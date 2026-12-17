"""A realistic stand-in for a real run.

Lets whoever is building the front end work at full speed while the AWS side
is still being wired up. Shaped exactly like real output, vague quantities
and visual cues included.
"""
from ..models import Checkpoint, Ingredient, Recipe, Step

# What Transcribe would hand back for a Hindi/English code-switched clip.
SEGMENTS = [
    {"start": 2.1, "end": 7.4, "lang": "hi-IN",
     "text": "haan toh aaj hum gajar ka halwa banayenge"},
    {"start": 7.9, "end": 14.2, "lang": "hi-IN",
     "text": "aadha kilo gajar hai, isko kaddukas kar lo"},
    {"start": 15.0, "end": 21.6, "lang": "hi-IN",
     "text": "ab kadhai mein thoda sa ghee daalo, zyada nahi"},
    {"start": 22.3, "end": 29.8, "lang": "en-IN",
     "text": "now let it cook on low flame, keep stirring"},
    {"start": 31.2, "end": 38.5, "lang": "hi-IN",
     "text": "dekho, ab aisa dikhna chahiye, rang badal gaya hai"},
    {"start": 39.1, "end": 46.0, "lang": "hi-IN",
     "text": "ab doodh daalo, ek litre, aur isko pakne do"},
    {"start": 47.2, "end": 55.3, "lang": "hi-IN",
     "text": "cheeni andaaz se daalni hai, apne hisaab se"},
    {"start": 56.0, "end": 63.4, "lang": "hi-IN",
     "text": "jab tak aise gaadha na ho jaye tab tak chalate raho"},
]


def recipe() -> Recipe:
    return Recipe(
        title="Gajar ka Halwa",
        serves="4 people",
        transcript_language_mix="hi-IN 88%, en-IN 12%",
        source_video="samples/dadi-demo.mp4",
        ingredients=[
            Ingredient(name="Carrots, grated", said="aadha kilo gajar",
                       amount="500 g", confidence="stated"),
            Ingredient(
                name="Ghee", said="thoda sa ghee, zyada nahi",
                amount="1-2 tbsp", confidence="estimated",
                note="She didn't specify. This is typical for 500 g of carrots, "
                     "and she explicitly said not too much."),
            Ingredient(name="Full-fat milk", said="ek litre doodh",
                       amount="1 litre", confidence="stated"),
            Ingredient(
                name="Sugar", said="cheeni andaaz se, apne hisaab se",
                amount="4-6 tbsp", confidence="estimated",
                note="She left this to taste on purpose. Start at 4 tbsp and "
                     "adjust once the milk has reduced."),
            Ingredient(name="Cardamom", said="", amount=None,
                       confidence="unknown",
                       note="She adds it in the video but never names a quantity."),
        ],
        steps=[
            Step(number=1, t_seconds=7.9,
                 instruction="Grate 500 g of carrots."),
            Step(number=2, t_seconds=15.0,
                 instruction="Heat ghee in a kadhai and add the grated carrots."),
            Step(number=3, t_seconds=22.3,
                 instruction="Cook on a low flame, stirring, until the carrots "
                             "darken and release their water.",
                 checkpoints=[Checkpoint(
                     t_seconds=33.0, cue="dekho, ab aisa dikhna chahiye",
                     look_for="Carrots have deepened to a darker orange and "
                              "the pan looks wet, not dry.")]),
            Step(number=4, t_seconds=39.1,
                 instruction="Pour in 1 litre of milk and let it cook down."),
            Step(number=5, t_seconds=47.2,
                 instruction="Add sugar to taste and keep stirring.",
                 checkpoints=[Checkpoint(
                     t_seconds=58.0, cue="jab tak aise gaadha na ho jaye",
                     look_for="Mixture pulls away from the sides of the pan "
                              "and holds its shape briefly when you drag the "
                              "spoon through it.")]),
        ],
    )
