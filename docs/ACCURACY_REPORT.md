# Accuracy work: what changed, measured

Baseline revision `080bd19`, 129 tests passing. Everything below was done
offline. No AWS call was made, no infrastructure, credentials or `.env` was
touched, and no media left this machine.

## The thing that was actually wrong

There were two decision engines.

`timeline.build_events` decided what a live run could publish.
`reconcile.reconcile` decided what the review fixtures could publish. They
disagreed, and nothing compared them:

| | fixture path | live path |
|---|---|---|
| An automatic caption is not an independent witness | knew this | did not |
| Corroboration across frames before publishing | did not | knew this |
| More than one ingredient per sentence | knew this | took the first only |
| Two sources that disagree | conflict, no default | first decoded won |
| A duration or a temperature | kept apart from ingredients | temperature was not parsed at all |

The twenty-four fixture tests passed, so the project looked tested. What they
tested was a module the app did not use for this.

`andaaz/decide.py` is now the only place that answers "may this be
published", and `timeline`, `reconcile` and `validate` all call it. The
twenty-four fixtures pass against it unchanged, which is the first time they
have said anything about the code a cook runs.

## The four required outcomes

Written as failing tests first, in `tests/test_decisions.py`, then fixed.
Against `080bd19`, 14 of that file's 19 tests fail; all 19 pass now.

**1. A cooker setting read off one blurry frame.** `WHISTLE. 4`, four frames
of support, one of which read the number that way, flagged
`low_confidence`/`unstable_numbers`/`number_unconfirmed`.

Before: published as `4`, in the step text, with no question asked —
`validate` passed it because the string "WHISTLE. 4" does contain a 4.
After: the cooker step survives, the count does not reach any surface, and the
cook is asked with the crop that reading came from. Answering `1` updates the
step text, the recipe projection, the download and the published count.

**2. Two readings of one pour**, `1 tsp` and `1 tbsp`, a second apart.

Before: whichever was decoded first won, silently. Swapping the order changed
the answer.
After: one unresolved conflict, both readings offered as alternatives with
their own source ids, no default value, and the same result whichever
arrives first. Two genuinely separate pours minutes apart still stay separate.

**3. `2 carrots and 4 garlic cloves` in one caption.**

Before: the carrots, and the garlic silently dropped — only the first
ingredient in any observation was ever read.
After: both, each with its own amount. Also fixed on the way: a unit could
reach across another number to find a value, so "add onion and 2 tomatoes,
cook 10 minutes" gave the onion two minutes. A noun no longer takes a number
that is standing in front of a different noun, so the onion correctly ends
with no amount at all.

**4. `Bake at 180°C for 20 minutes`, an ambiguous spoken number, a sponsor
card.**

Before: temperature was not a unit, so both numbers were lost. A sponsor
card's package weight became an ingredient.
After: temperature and duration attach to the action and never to an
ingredient; the ambiguous spoken `15`/`50` goes to the cook with both
readings; the sponsor card is excluded and its `500 g` appears nowhere.

## Measured on the sambar clip

Same clip, same reference, same scorer both times — the new scorer was run
against a worktree at `080bd19` to get the "before" column, so the
measurement is identical on both sides.

```
.venv/bin/python scripts/score_clip.py samples/sambar_clip.mp4 docs/sambar_reference.csv
```

| | before (`080bd19`) | after |
|---|---|---|
| Local capture | 22/27 | 22/27 |
| Ingredient recovery | 20/20 | 20/20 |
| Quantities, as produced | precision 14/14, recall 14/18 | precision 14/14, recall 14/18 |
| Quantities, after corrections | precision 16/16, recall 16/18 | **precision 18/18, recall 18/18** |
| Wrong published values | 0 | 0 |
| Unsupported output | 0 | 0 |
| Traceability | 14/14 → 16/16 | 14/14 → 18/18 |
| Settings | recall 0/2, **both missed silently** | recall 0/2, 1 missed, 1 asked about |
| Gaps surfaced as questions | 2 | 5 |
| False additions / duplicate steps | 0 / 0 | 0 / 0 |
| Runtime | ~16 s | ~15 s |

The recipe a cook can reach after a minute in the review panel went from 16
of 18 quantities to 18 of 18. Nothing was published wrongly in either column;
the difference is three gaps that used to be silently blank and are now
questions with the crop beside them.

**Settings were invisible before.** The old scorer counted ingredient
quantities only, so a wrong whistle count could not appear in any total — the
field most likely to be wrong was the one field nobody counted. It is scored
separately now, and the honest result is that local OCR still recovers
neither whistle card: `C08 FIVE WHISTLE` is missed entirely, and `C28 ONE
WHISTLE` is read as the bare word `WHISTLE`, which is now kept as a pressure
stage with an unread count rather than dropped as a note.

### Recognition, three recoveries

- `ONION - halt, petals` and `TURMERIC - naif tsp` contain no number and a
  word sitting exactly where one belongs. A word within two look-alike
  character swaps of a number word (`l`/`t`, `n`/`h`, `i`/`l`, …) is offered
  as a possible reading, labelled with the word the caption actually had, and
  **never published**. On this clip that is two more questions and, once
  answered, two more correct quantities.
- A card reading just `WHISTLE` was dropped as a note. It is a pressure stage
  whose count could not be read.
- Those questions have nothing to choose between, so the review panel takes a
  typed answer, read by the same grammar that read the captions —
  "three whistles" and "3 whistle" land in the same place, and
  "I'm not sure" settles nothing.

### Still open

Nothing published is wrong, and these remain unread by local OCR:

```
C05 TURMERIC - 1/4th tsp      the superscript "th" merges with the 4
C08 FIVE WHISTLE              never captured; Bedrock recovers it
C10 ONION - half, petals      read as "halt"; now asked about
C25 TURMERIC - half tsp       read as "naif"; now asked about
C28 ONE WHISTLE               the word is read, the count is not
```

## The other samples, offline

```
.venv/bin/python scripts/smoke_test.py --offline
```

| clip | result | published | note |
|---|---|---|---|
| `pour_b.mp4` (label blacked out) | insufficient | 0 | reason names every stream nobody opened |
| `pour_a.mp4` (label visible) | partial | 1 — `1.5 cup water` | the same two seconds of footage |
| `halwa_15_75.mp4` | partial | 2 — `4 cup carrot`, `3/4 cup sugar` | verified by eye against the frame; the caption really does say "4 cup" |
| `halwa_sugar_48_63.mp4` | partial | 1 — `3/4 cup sugar` | |

`pour_b` was run before `pour_a`, in separate processes. Removing the label
removes the quantity and the identity: the project's whole claim, still
holding with the cloud branches off.

**A result is only a draft when every stream was examined.** The halwa clips
used to come back `draft` — a finished recipe — with nobody having listened
to the audio. They now say `partial`, naming the gap: "no subtitle track was
read, nobody listened to the audio and nobody looked at the pictures". The
quantities may well have been spoken; we did not listen, and saying so is not
the same as saying they were not there.

## Coverage added

`tests/test_streams.py`, 38 tests, all offline:

- All eight combinations of usable speech / written text / visible action.
  With nothing: `insufficient`. With only the camera: steps, nothing named,
  nothing measured. In every one, nothing unsupported comes out.
- A stream that starts late, a stream that stops, a failed Transcribe that
  leaves speech `unknown` while the other branches finish.
- An embedded subtitle and a burned-in label read as two witnesses; a
  subtitle *generated from* the speech read as one.
- Hindi/English code-switching, `do chammach` staying a spoon, a label
  allowed to say what size the spoon was, an unsupported script reported
  rather than claimed.
- Speech and a label disagreeing, the cook settling it, and every surface
  following — with no second look at the video.
- Shapes the sambar clip does not have: a music-only portrait baking short
  (oven setting, end card excluded, an ingredient the lexicon has never met),
  a bilingual two-pan dish, a talking-head podcast with an anecdote about
  forty kilos of carrots, a mid-recipe fragment, a plated dish.
- The six review fixtures run through the **live** assembly, observations
  only, plus a test that the two paths publish the same amounts.

Total at the time of this report: 129 → 186 tests, all offline, network
blocked by `tests/conftest.py`. The suite has grown since; see
[FINAL_VALIDATION.md](FINAL_VALIDATION.md) for the current count.

## Ingredients the lexicon has never met

`BUTTER - 100 g` used to be lost: the vocabulary was built from five videos,
and anything outside it was not an ingredient at all. A card in label shape —
a short noun phrase, then an amount — now keeps the caption's own words as
the name. Deliberately narrow: subject-then-amount only, no verb, no state,
no setting, no title word, at most three words. `3 INGREDIENT COOKIES` parses
identically to `100 g butter` and is a title, so the amount-then-noun form is
not accepted for a word we do not know. `100 g butter` is therefore a known
miss, and a safe one.

## Untrusted text no longer renders as our own instruction

`event.action` used to carry raw OCR text straight to the screen. It is now
generated from fields that have evidence behind them, and the source text is
kept beside it in `event.quote`, rendered as a quotation. A number we
declined to publish leaves a dash in the step rather than a figure — the
`WHISTLE. 4` card reads `WHISTLE. —` until someone settles it. The app no
longer builds this sentence a second time by its own rules, so the screen and
the download cannot disagree about what the recipe says.

The blanket "14 of 18 quantities have a source" is replaced by counts that
mean different things: supported, disputed, read but not settled, nobody
stated.

## Commands

```bash
.venv/bin/python -m pytest -q
.venv/bin/python scripts/smoke_test.py --offline
.venv/bin/python scripts/score_clip.py samples/sambar_clip.mp4 docs/sambar_reference.csv
```

`--cloud` and `--probe-model` were not used.

## Limitations, and what still needs live testing

- **One real video.** Every number above is one downloaded clip with studio
  audio and English captions. 22/27 was tuned on it. It is not an accuracy
  claim for video in general and the scorer says so in its own output.
- **No kitchen footage has been filmed.** The visual-only path is exercised
  on a 2.5-second synthetic clip and in tests. Thirty seconds of someone
  silently chopping would test more than any further test file.
- **Transcribe has never run.** The branch is written and unit-tested against
  mocks including `SubscriptionRequiredException`; zero service calls have
  ever been made. Speech handling is unverified against the real service.
- **Bedrock was not called in this work.** The vision branch is unchanged and
  was exercised only against saved `run.json` files. The whistle recovery it
  gave previously is not in any number above.
- **Only the `eng` Tesseract pack is installed.** Devanagari is reported
  unread and never guessed; that path is tested, not observed.
- **Stage matching is not scored.** The reference names stages (`dal`,
  `vegetables`, `seasoning`) and the app numbers them, so the scorer matches
  on subject and time only. Repeated additions are shown with their stages
  for a human to check, but a step placed in the wrong stage would not be
  counted wrong.
- **The near-miss repair is two character swaps wide.** It was tuned to
  recover `halt` and `naif` on this clip. On other fonts it will both miss
  and over-offer; it cannot publish, so the cost of over-offering is an extra
  question.
- **`andaaz/extract.py` is still orphaned** — an old Bedrock text call, not
  in the pipeline.
- `out/` holds 342 run folders, 3.6 GB. Not cleaned up here.
