"""Vocabulary. Words in, canonical names out.

This is a dictionary, not a set of answers. Nothing here is keyed to a test
case, a file or a dish - it maps words that appear in Indian cooking videos
onto canonical names, in the scripts those videos actually use. Coverage is
honestly partial: it was built from the sambar clip and the four reviewed
videos, so it will miss ingredients nobody in those said out loud.

A miss is safe. An unrecognised word means "unknown ingredient", which is a
correct answer. It is never a licence to guess.
"""
from __future__ import annotations

import re
import unicodedata

# --- numbers ---------------------------------------------------------------

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
TAMIL_DIGITS = str.maketrans("௦௧௨௩௪௫௬௭௮௯", "0123456789")

VULGAR = {
    "½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3", "⅔": "2/3",
    "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8", "⅕": "1/5",
}

# Word numbers. Values are exact rationals written as strings so the parser
# can keep "1/4" as a fraction rather than 0.25.
WORD_NUMBERS: dict[str, str] = {
    # English
    "a": "1", "an": "1", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "ten": "10", "eleven": "11", "twelve": "12", "fifteen": "15",
    "twenty": "20", "half": "1/2", "quarter": "1/4",
    # Hindi, romanised and Devanagari
    "ek": "1", "एक": "1",
    "do": "2", "दो": "2",
    "teen": "3", "तीन": "3",
    "char": "4", "chaar": "4", "चार": "4",
    "paanch": "5", "panch": "5", "पांच": "5", "पाँच": "5",
    "chhe": "6", "che": "6", "छह": "6",
    "saat": "7", "सात": "7",
    "aath": "8", "आठ": "8",
    "nau": "9", "नौ": "9",
    "das": "10", "दस": "10",
    "aadha": "1/2", "adha": "1/2", "aadhi": "1/2", "आधा": "1/2", "आधी": "1/2",
    "derh": "3/2", "dedh": "3/2", "डेढ़": "3/2", "डेढ": "3/2",
    "dhai": "5/2", "ढाई": "5/2",
    "sawa": "5/4", "सवा": "5/4",
    "paune": "3/4", "पौने": "3/4",
    "chauthai": "1/4", "चौथाई": "1/4",
    # Tamil
    "ஒரு": "1", "ஒண்ணு": "1",
    "ரெண்டு": "2", "இரண்டு": "2",
    "மூணு": "3", "மூன்று": "3",
    "நாலு": "4", "நான்கு": "4",
    "அஞ்சு": "5", "ஐந்து": "5",
    "அரை": "1/2", "கால்": "1/4", "முக்கால்": "3/4",
}

# --- units -----------------------------------------------------------------
# canonical -> aliases. Order matters: longer, more specific aliases are
# matched first so "tablespoon" never gets read as "spoon".

UNIT_ALIASES: dict[str, list[str]] = {
    "tbsp": ["tablespoons", "tablespoon", "table spoon", "tbsps", "tbsp", "tbs",
             "टेबलस्पून", "बड़ा चम्मच", "டேபிள்ஸ்பூன்", "டேபிள் ஸ்பூன்"],
    "tsp": ["teaspoons", "teaspoon", "tea spoon", "tsps", "tsp",
            "टीस्पून", "छोटा चम्मच", "டீஸ்பூன்"],
    # Deliberately separate from tsp and tbsp. "do chammach" is two spoonfuls
    # of an unstated size, and converting it would invent precision.
    "spoon": ["spoonfuls", "spoonful", "spoons", "spoon", "chammach", "chamach",
              "चम्मच", "ஸ்பூன்"],
    "cup": ["cups", "cup", "कप", "கப்"],
    "katori": ["katoris", "katori", "कटोरी"],
    "glass": ["glasses", "glass", "गिलास"],
    "kg": ["kilograms", "kilogram", "kilos", "kilo", "kgs", "kg",
           "किलो", "கிலோ"],
    "g": ["grams", "gram", "gms", "gm", "g", "ग्राम", "கிராம்"],
    "l": ["litres", "liters", "litre", "liter", "ltr", "l", "लीटर"],
    "ml": ["millilitres", "milliliters", "mls", "ml", "एमएल"],
    "whistle": ["whistles", "whistle", "seeti", "सीटी", "விசில்"],
    "min": ["minutes", "minute", "mins", "min", "मिनट", "நிமிடம்"],
    "sec": ["seconds", "second", "secs", "sec", "सेकंड"],
    "inch": ["inches", "inch"],
    "count": ["pieces", "piece", "nos", "pcs", "no."],
    # Oven settings. Never converted between scales: 180C and 350F are
    # the same oven and not the same statement, and only one was made.
    "C": ["degrees celsius", "degree celsius", "celsius", "\u00b0c", "c"],
    "F": ["degrees fahrenheit", "degree fahrenheit", "fahrenheit",
          "\u00b0f", "f"],
}

# Units whose size nobody stated. Keep them; never convert them.
INFORMAL_UNITS = {"spoon", "katori", "glass", "count"}

# Settings that are counted. A card reading just "WHISTLE" has told us a
# pressure stage happened and not how long it lasted, which is a step with
# an unread setting rather than nothing at all.
COUNTED_SETTINGS = {"whistle"}

# A single addition larger than this is almost certainly a misread.
PLAUSIBLE_MAX: dict[str, float] = {
    "tsp": 24, "tbsp": 24, "spoon": 24, "cup": 20, "katori": 10, "glass": 10,
    "kg": 20, "g": 5000, "l": 20, "ml": 5000,
    "whistle": 15, "min": 300, "sec": 600, "inch": 24, "count": 200,
    "C": 300, "F": 600,
}

# --- vagueness -------------------------------------------------------------
# Phrases that are a real answer about quantity, just not a numeric one.
# They must survive to the screen in the cook's own words.

VAGUE_PHRASES = [
    "thoda sa", "thodasa", "thoda", "थोड़ा सा", "थोडा सा", "थोड़ा",
    "as needed", "as required", "to taste", "swad anusar", "स्वादानुसार",
    "a pinch of", "a pinch", "pinch of", "pinch", "चुटकी",
    "a handful of", "a handful", "handful", "a fistful", "fistful", "mutthi",
    "मुट्ठी", "a few", "few", "some", "a little", "little bit", "a bit of",
    "andaaz", "andaz", "अंदाज़", "अंदाज",
    "sufficient", "enough", "required quantity",
    "கொஞ்சம்", "தேவையான",
]

# "few" inside "a few minutes" is still vague, but these are not quantities
# at all and must not be mistaken for one.
NOT_QUANTITY = {"of your choice", "of choice", "optional"}

# --- roles -----------------------------------------------------------------

VARIANT_MARKERS = [
    "style", "instead", "alternatively", "alternative", "variation", "variant",
    "you can also", "you may also", "or you can", "optional", "optionally",
    "ready-made", "readymade", "shortcut",
]

NARRATIVE_MARKERS = [
    "anecdote", "childhood", "used to", "back then", "those days", "remember",
    "my mother", "my grandmother", "we would", "at a time", "story",
]

TIMER_PATTERN = re.compile(r"\b\d{1,2}:\d{2}(?:[.:]\d{1,2})?\b")

VISIBLE_MARKERS = [
    "visible", "in a palm", "on a spoon", "in shot", "on screen", "reads",
    "shown", "demonstrates", "appears",
]

# Text that is in the picture but has nothing to do with the recipe.
INCIDENTAL_MARKERS = [
    "subscribe", "like and share", "follow us", "copyright", "all rights",
    "sponsored", "mrp", "net wt", "net weight", "best before",
    "www.", "http", ".com", "@",
]

ACTION_WORDS = [
    "mix", "stir", "whisk", "saute", "sauté", "fry", "roast", "boil", "simmer",
    "add", "pour", "grind", "blend", "knead", "chop", "cut", "peel", "soak",
    "temper", "garnish", "serve", "cook", "heat", "bake", "steam", "rest",
    "switch off", "flame off",
    "turn off", "close the lid", "open the lid", "mash", "strain",
]

STATE_WORDS = [
    "comes to boil", "cooked well", "golden", "thick", "smooth", "soft",
    "tender", "crisp", "done", "ready", "set aside", "well cooked",
]

SETTING_WORDS = ["whistle", "flame", "heat", "pressure", "lid", "medium",
                 "low", "high", "oven", "preheat", "degrees"]

# Words that name a thing you make separately and then use. A card carrying
# one of these, with no amount and no verb, is a heading for a component
# rather than a step in the one in progress - "Homemade Masala Making"
# before a video stops cooking sambar and starts making the powder for it.
#
# These are kinds of preparation, not dishes. Nothing here names a recipe,
# and nothing here is keyed to a video we have.
COMPONENT_MARKERS = [
    "making", "preparation", "preparing", "prepare", "recipe",
    "powder", "paste", "masala", "chutney", "batter", "dough",
    "stuffing", "filling", "marinade", "syrup", "tempering", "tadka",
    "base", "gravy", "sauce", "dressing", "garnish", "topping",
]

PREP_WORDS = [
    "chopped", "cubed", "sliced", "diced", "grated", "minced", "rinsed",
    "washed", "soaked", "boiled", "roasted", "ground", "crushed", "peeled",
    "petals", "halved", "quartered", "julienned", "shredded", "fried",
]

# --- ingredients -----------------------------------------------------------
# canonical -> aliases, lowercase. Multiple scripts for the same thing so a
# Tamil utterance and an English label can be recognised as one ingredient.

INGREDIENTS: dict[str, list[str]] = {
    "toor dal": ["toor dal", "tuvar dal", "tuar dal", "arhar dal", "toovar dal",
                 "பருப்பு", "तूर दाल", "अरहर"],
    "dal": ["dal", "daal", "lentils", "दाल"],
    "urad dal": ["urad dal", "ulundu", "உளுத்தம்பருப்பு", "उड़द"],
    "turmeric": ["turmeric powder", "turmeric", "haldi", "हल्दी",
                 "மஞ்சள் தூள்", "மஞ்சள்"],
    "oil": ["cooking oil", "oil", "tel", "तेल", "எண்ணெய்"],
    "coconut oil": ["coconut oil", "நல்லெண்ணெய்"],
    "ghee": ["ghee", "घी", "நெய்"],
    "water": ["water", "pani", "paani", "पानी", "தண்ணீர்"],
    "onion": ["onions", "onion", "pyaaz", "pyaz", "प्याज", "வெங்காயம்"],
    "tomato": ["tomatoes", "tomato", "tamatar", "टमाटर", "தக்காளி"],
    "carrot": ["carrots", "carrot", "gajar", "गाजर", "கேரட்"],
    "beans": ["green beans", "beans", "பீன்ஸ்"],
    "potato": ["potatoes", "potato", "aloo", "आलू", "உருளைக்கிழங்கு"],
    "drumstick": ["drumsticks", "drumstick", "முருங்கைக்காய்", "सहजन"],
    "brinjal": ["brinjal", "eggplant", "aubergine", "baingan", "बैंगन",
                "கத்தரிக்காய்"],
    "curry leaves": ["curry leaves", "kadi patta", "करी पत्ता", "கறிவேப்பிலை"],
    "chilli": ["green chilli", "green chillies", "chillies", "chilli", "chili",
               "mirchi", "मिर्च", "மிளகாய்"],
    "garlic": ["garlic gloves", "garlic cloves", "garlic", "lehsun", "लहसुन",
               "பூண்டு"],
    "ginger": ["ginger", "adrak", "अदरक", "இஞ்சி"],
    "tamarind extract": ["tamarind extract", "tamarind water", "tamarind pulp",
                         "imli", "इमली", "புளி"],
    "tamarind": ["tamarind", "புளி"],
    "sambar powder": ["sambar powder", "sambhar powder", "சாம்பார் பொடி"],
    "masala powder": ["masala powder", "homemade masala powder", "मसाला पाउडर"],
    "jaggery": ["jaggery", "gur", "gud", "गुड़", "வெல்லம்"],
    "salt": ["salt", "namak", "नमक", "உப்பு"],
    "sugar": ["sugar", "cheeni", "chini", "शुगर", "चीनी", "சர்க்கரை"],
    "mustard seeds": ["mustard seeds", "mustard", "rai", "sarson", "राई",
                      "கடுகு"],
    "cumin": ["cumin seeds", "cumin", "jeera", "जीरा", "சீரகம்"],
    "asafoetida": ["asafoetida", "hing", "हींग", "பெருங்காயம்"],
    "coriander": ["coriander leaves", "coriander", "dhaniya", "धनिया",
                  "கொத்தமல்லி"],
    "semolina": ["semolina", "sooji", "suji", "rava", "सूजी", "रवा"],
    "milk": ["hot milk", "milk", "doodh", "दूध", "பால்"],
    "saffron": ["saffron", "kesar", "केसर"],
    "cardamom": ["cardamom pods", "cardamom", "elaichi", "इलायची", "एलाची"],
    "nuts": ["mixed nuts", "nuts", "dry fruits", "मेवा"],
    "khoya": ["khoya", "mawa", "खोया"],
    "rose water": ["rose water", "gulab jal", "गुलाब जल"],
    "flour": ["wheat flour", "atta", "flour", "आटा"],
    "vegetables": ["vegetables", "veggies", "sabzi", "सब्जी", "காய்கறி"],
    "tempering": ["tempering", "tadka", "thalippu", "तड़का", "தாளிப்பு"],
    "sugar syrup": ["sugar syrup", "chashni", "चाशनी", "शुगर सिरप"],
}

_ING_LOOKUP: list[tuple[str, str]] = sorted(
    ((alias.lower(), canon) for canon, aliases in INGREDIENTS.items()
     for alias in aliases),
    key=lambda p: -len(p[0]),
)

_UNIT_LOOKUP: list[tuple[str, str]] = sorted(
    ((alias.lower(), canon) for canon, aliases in UNIT_ALIASES.items()
     for alias in aliases),
    key=lambda p: -len(p[0]),
)


def normalise(text: str) -> str:
    """Fold for matching only. The original string is always kept elsewhere."""
    text = unicodedata.normalize("NFC", text)
    text = text.translate(DEVANAGARI_DIGITS).translate(TAMIL_DIGITS)
    for glyph, plain in VULGAR.items():
        text = text.replace(glyph, " " + plain + " ")
    text = text.replace("‍", "").replace("‌", "")
    return re.sub(r"\s+", " ", text).strip()


def fold_punctuation(text: str) -> str:
    """Flatten stray marks, but never the ones holding a number together.

    OCR turns "TAMARIND EXTRACT" into "TAMARIND. EXTRACT" often enough that
    matching the raw string invents a second ingredient called tamarind. The
    same blunt fold applied to "1/2" or "4-5" would destroy a fraction and a
    range, so a dot, slash or dash keeps its place only between two digits.
    """
    text = normalise(text)
    text = re.sub(r"(?<=\d)\s*([./\u2013-])\s*(?=\d)", r"\1", text)
    text = re.sub(r"[^\w\s./\u2013\-\u0900-\u097f\u0b80-\u0bff]+", " ", text)
    text = re.sub(r"(?<!\d)[./\u2013-]|[./\u2013-](?!\d)", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def find_ingredients(text: str) -> list[tuple[str, int, int]]:
    """Canonical ingredient names found in `text`, with their spans.

    Longest alias wins, and spans never overlap, so "coconut oil" is not also
    reported as "oil" and "toor dal" is not also reported as "dal".
    """
    low = fold_punctuation(text).lower()
    found: list[tuple[str, int, int]] = []
    taken: list[tuple[int, int]] = []
    for alias, canon in _ING_LOOKUP:
        start = 0
        while True:
            idx = low.find(alias, start)
            if idx < 0:
                break
            end = idx + len(alias)
            if _word_bounded(low, idx, end) and not any(
                idx < t_end and end > t_start for t_start, t_end in taken
            ):
                found.append((canon, idx, end))
                taken.append((idx, end))
            start = idx + 1
    return sorted(found, key=lambda f: f[1])


def _word_bounded(text: str, start: int, end: int) -> bool:
    before = text[start - 1] if start > 0 else " "
    after = text[end] if end < len(text) else " "
    return not (before.isalnum() or after.isalnum())


def find_unit(text: str) -> tuple[str | None, int, int]:
    """The nearest unit word, preferring the longest alias at that position.

    Nearest, not longest overall: in "1 Kilo carrots ... 1.5 litres milk" the
    longest alias in range is "litres", and letting it win hands the carrots
    a volume.
    """
    low = normalise(text).lower()
    best: tuple[int, int, str] | None = None
    for alias, canon in _UNIT_LOOKUP:
        idx = low.find(alias)
        while idx >= 0:
            if _word_bounded(low, idx, idx + len(alias)):
                candidate = (idx, -len(alias), canon)
                if best is None or candidate < best:
                    best = candidate
                break
            idx = low.find(alias, idx + 1)
    if best is None:
        return None, -1, -1
    idx, negative_length, canon = best
    return canon, idx, idx - negative_length


def find_vague(text: str) -> tuple[str, int, int] | None:
    """The vague phrase in `text` and where it sits, if there is one."""
    low = normalise(text).lower()
    if any(m in low for m in NOT_QUANTITY):
        return None
    for phrase in sorted(VAGUE_PHRASES, key=len, reverse=True):
        idx = low.find(phrase.lower())
        if idx >= 0 and _word_bounded(low, idx, idx + len(phrase)):
            return phrase, idx, idx + len(phrase)
    return None


def is_vague(text: str) -> str | None:
    """The vague phrase in `text`, if there is one."""
    found = find_vague(text)
    return found[0] if found else None


def same_subject(left: str, right: str) -> bool:
    """Are these two canonical names talking about the same thing?

    A garbled read of "TOOR DAL" that only yields "DAL" is the same
    ingredient seen badly, not a second one - and the specific name should
    win. "coconut oil" and "oil" behave the same way. "water" and "tomato"
    do not, which is the whole point of checking words rather than letters.
    """
    if left == right:
        return True
    left_words, right_words = set(left.split()), set(right.split())
    return left_words < right_words or right_words < left_words


def more_specific(left: str, right: str) -> str:
    return left if len(left.split()) >= len(right.split()) else right


def has_any(text: str, markers: list[str]) -> str | None:
    """Substring match. For word-shaped markers prefer `has_any_word`."""
    low = normalise(text).lower()
    for m in markers:
        if m in low:
            return m
    return None


def has_any_verb(text: str, verbs: list[str]) -> str | None:
    """Whole-word match that tolerates how English conjugates.

    A model describing a frame writes "Pouring water into a pot", not
    "pour". Matching only the bare stem means a video of someone cooking
    reads as a video of nobody doing anything.

    The doubled consonant is deliberate: stir/stirring, chop/chopped.
    """
    low = normalise(text).lower()
    for verb in verbs:
        pattern = (rf"(?<![a-z0-9]){re.escape(verb)}"
                   rf"(?:{re.escape(verb[-1])})?(?:e?s|ed|ing)?(?![a-z0-9])")
        if re.search(pattern, low):
            return verb
    return None


def has_any_word(text: str, markers: list[str]) -> str | None:
    """Whole-word match.

    The difference matters: "Pressure Cooker" contains "cook", and letting
    that count turns a section heading into a cooking instruction.
    """
    low = normalise(text).lower()
    for m in markers:
        if re.search(rf"(?<![a-z0-9]){re.escape(m)}(?![a-z0-9])", low):
            return m
    return None


def preparation_words(text: str) -> list[str]:
    low = normalise(text).lower()
    return [w for w in PREP_WORDS if re.search(rf"\b{w}\b", low)]


# --- near misses -----------------------------------------------------------
# Characters Tesseract swaps for one another on the fonts these videos use.
# This is a list of shapes, not of words: nothing here knows what a recipe
# contains, and nothing it produces is ever published.

CONFUSIONS = [
    ("l", "t"), ("l", "i"), ("l", "1"), ("i", "t"), ("n", "h"), ("m", "rn"),
    ("o", "0"), ("s", "5"), ("c", "e"), ("f", "t"), ("u", "v"), ("a", "o"),
    ("g", "9"), ("b", "6"), ("r", "n"), ("w", "v"),
    # Measured on real cards: "Desi Ghee" read as "Desi Chee", "1 tbsp"
    # read as "1 thsp" and as "1 Ubsp".
    ("c", "g"), ("h", "b"), ("u", "t"), ("d", "a"), ("k", "h"),
]
_SWAPS: set[frozenset] = {frozenset(pair) for pair in CONFUSIONS}

# How many character swaps a word may be away from a number and still be
# offered as a possible reading of it. Two, because "naif" is "half" with an
# n for the h and an i for the l, and that is one caption, not a guess about
# what the recipe probably says.
MAX_SWAPS = 2


def _swappable(left: str, right: str) -> bool:
    return frozenset((left, right)) in _SWAPS


def _within_swaps(word: str, target: str) -> bool:
    """Same length, differing only in characters that look alike."""
    if len(word) != len(target) or word == target:
        return False
    wrong = [(a, b) for a, b in zip(word, target) if a != b]
    return len(wrong) <= MAX_SWAPS and all(_swappable(a, b) for a, b in wrong)


# Words that look like a number and are not one. A caption that says "few"
# is vague on purpose, and one that says "mix" is an instruction.
_NOT_A_MISREAD = set(VAGUE_PHRASES) | set(ACTION_WORDS) | set(STATE_WORDS) | {
    alias for aliases in UNIT_ALIASES.values() for alias in aliases
} | {alias for aliases in INGREDIENTS.values() for alias in aliases}


def near_word_numbers(text: str) -> list[tuple[str, str]]:
    """Words in `text` that a number may have been misread as.

    Offered to the cook as a possible reading beside the crop it came from,
    and never published: "ONION - halt, petals" stays exactly as it was read,
    with "half" as something they can confirm in one click. Repairing it
    silently would be the app deciding what the caption said.
    """
    found: list[tuple[str, str]] = []
    for word in re.findall(r"[^\W\d_]+", normalise(text).lower()):
        if word in WORD_NUMBERS or word in _NOT_A_MISREAD or len(word) < 3:
            continue
        for number in WORD_NUMBERS:
            if len(number) < 3 or not _within_swaps(word, number):
                continue
            if (word, number) not in found:
                found.append((word, number))
    return found


# Only words this long are worth proposing a correction for. Below it the
# confusion map matches almost anything.
MIN_NEAR_LEN = 4


def near_vocabulary(text: str, vocabulary: dict[str, list[str]]
                    ) -> list[tuple[str, str, str]]:
    """Words in `text` that may be misreads of something in `vocabulary`.

    Returns (word as read, the alias it may be, the canonical name). Used
    for ingredient names and unit words, the same way `near_word_numbers`
    is used for numbers, and with the same rule: these are candidates put
    to the cook, never a correction applied behind their back.
    """
    known = {alias.lower() for aliases in vocabulary.values()
             for alias in aliases}
    found: list[tuple[str, str, str]] = []
    for word in re.findall(r"[^\W\d_]+", normalise(text).lower()):
        if len(word) < MIN_NEAR_LEN or word in known:
            continue
        for canon, aliases in vocabulary.items():
            for alias in aliases:
                low = alias.lower()
                if len(low) < MIN_NEAR_LEN or " " in low:
                    continue
                if _within_swaps(word, low) and (word, low, canon) not in found:
                    found.append((word, low, canon))
    return found


def near_ingredients(text: str) -> list[tuple[str, str, str]]:
    return near_vocabulary(text, INGREDIENTS)


def near_units(text: str) -> list[tuple[str, str, str]]:
    return near_vocabulary(text, UNIT_ALIASES)
