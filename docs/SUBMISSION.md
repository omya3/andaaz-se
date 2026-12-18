# Submission

Paste-ready text for the form, plus the checklist that has to be true first.

---

## Short description

**Andaaz Se — a cooking video becomes a recipe you can check.**

Winter is when the recipes nobody wrote down actually get cooked — gajar ka
halwa when the red carrots come in, sarson da saag, gond ke laddoo. Made
once a year, from memory.

And they were never written in numbers. *Thoda sa.* *Do chammach.* *Andaaz
se* — by feel. Half the instruction was never spoken at all: she pointed at
the pan. Every tool that turns a video into a recipe fills those gaps with a
plausible number, and a plausible number you cannot check is worse than a
blank.

Andaaz Se refuses to. Every published amount carries the frame and timestamp
it was read from. Anything it could not read stays empty, with the exact crop
beside a question the cook answers in one click. A quantity is published only
when several distinct frames agree on it — the reader's own confidence does
not count, because Tesseract was 97% certain a caption read `174 tsp` when it
said `1/4th tsp`.

The first pass is entirely local — ffmpeg, Tesseract, and the matching in
Python — because many of these videos have no narration at all and the recipe
is sitting in the pixels.

**Where AWS fits.** Amazon Bedrock (Nova Lite) reads what local OCR cannot:
stylised caption cards, and moments where there is no text at all. On a
silent clip of someone pouring a liquid into a pot, the local pass returns
*insufficient — nobody looked at the pictures*; with Bedrock it returns the
step. What Bedrock returns enters the same evidence layer as one witness, so
it can add a visible action or raise a question, but it cannot publish a
quantity on its own and it is never allowed to name an ingredient into the
recipe. The model says "water". That goes to the cook as a question and stays
out of the step.

**Measured against the one hand-marked reference we have** — a 120 s clip,
read locally. This is the only number in this submission that is a
measurement. The other six recordings have no reference, so what we report
for them is what we inspected, not a score: 20/20 ingredients
placed in the right step, 14 of 18 stated quantities published correctly and
18 of 18 after the open questions are answered, with **zero wrong values and
zero output that no source supports** in both passes. The evidence we have
shows Bedrock improves **coverage of visible actions and hard-to-read
cards** — we are not claiming it improves measurement accuracy, because our
tests do not show that.

256 tests, all offline, with sockets blocked so a test cannot call out or
bill anything.

Built with Claude Code (Claude Opus 5). **Amazon Transcribe is integrated
but has never completed a transcription job**: our account returns
`SubscriptionRequiredException`, including on a read-only job listing, and a
support case is open. The branch is unit-tested against mocked responses —
that exception included — and when it fails it fails as itself: speech is
reported `failed`, presence stays `unknown`, and every other branch finishes
normally. We are marking it unverified rather than demonstrating it.

---

## One-sentence version

> Amazon Bedrock (Nova Lite) reads what local OCR cannot — stylised caption
> cards and moments with no text at all — and every observation it returns
> enters the same evidence layer as a single witness, so it can add a step or
> raise a question but can never publish a quantity on its own.

---

## Claims audit

Every claim above, and whether a test backs it.

| Claim | Backed by | Status |
|---|---|---|
| Amounts carry frame and timestamp | `test_decisions`, `test_streams` | verified offline |
| Unreadable amounts become questions with the crop | `test_silent_pour`, review panel | verified offline |
| Several frames must agree before publishing | `decide.Reading.shaky`, `test_timeline` | verified offline |
| "174 tsp" was really read that way | `docs/RESEARCH.md`, run output | observed |
| Local pass needs no account | `test_pipeline`, clean-checkout run | verified offline |
| Local returns *insufficient* on the silent clip | `test_silent_pour` | verified offline |
| Bedrock returns the step on the same clip | live run, 18 Dec: 1 call, 1 image | **verified live** |
| Bedrock names nothing into the recipe | same run: "water" in evidence and question only | **verified live** |
| Bedrock cannot name an ingredient into a step | `test_silent_pour` | verified offline |
| 20/20, 14/18 → 18/18, zero wrong | `scripts/score_clip.py` | verified offline |
| Coverage gain, not accuracy gain | replay of saved runs | verified offline |
| 256 tests offline | `pytest -q` | verified offline |
| No wrong value found on 7 videos | `docs/FINAL_VALIDATION.md` | **spot-checked, not a benchmark** |
| Repeated additions stay separate | full sambar: 4 coconut-oil additions | verified offline |
| Set decoration never becomes a step | Gajar Ka Halwa: 22 events to 5 | verified offline |
| Transcribe unverified | stated as a limitation | honest by construction |

Every line in this table is now backed. The live Bedrock run was made on
18 December: one Converse request, one image, and the result is recorded in
[FINAL_VALIDATION.md](FINAL_VALIDATION.md). No replay or mock is being
presented as a live call anywhere.

---

## Published

**https://github.com/omya3/andaaz-se** — public, `master`, 18 Dec 2026.

Verified in a signed-out browser: the repo loads, shows as Public, the
README renders (headings, code blocks and tables), and the file list has no
`.env` and no media. Pushed after the pre-flight below.

## Publication plan — as approved

| | |
|---|---|
| **Repo name** | `andaaz-se` |
| **Visibility** | public |
| **Branch to publish** | `master` — kept, on the team's instruction |
| **Files** | 54 tracked, 672 KB total |
| **Media included** | **none.** No `.mp4`, `.mov`, `.jpg`, `.png` or `.wav` is tracked at all |
| **History** | all commits 17–18 Dec 2026, inside the window. Not to be rewritten |

Audited over the **whole history**, not just the working tree: no AWS keys,
no `aws_secret_access_key`, no 12-digit account id, no bucket name, no ARN,
no presigned URL, no `X-Amz-Signature`, no absolute local path. `.env` is
untracked and git-ignored. `samples/` and `out/` are ignored, so no
third-party footage is redistributed.

`PROJECT_DUMP.md` has been removed from the tree — 312 KB of stale AI
context scaffolding that predated `decide.py` and the silent-pour tests.
The README covers setup and layout and `docs/CLAUDE_HANDOFF.md` section 2
covers the architecture, so nothing was lost. It stays in history.

**One thing left to note, decided: keep it.**

1. **The saved Bedrock fixture names a channel.**
   `tests/fixtures/silent_pour_observations.json` contains the string
   `hebbars kitchen` — a watermark Nova Lite read off a frame. It is two
   words of incidental data in a test that exists to prove we *exclude*
   such text, and the test alongside it checks three other brand names to
   show it is not a special case. Kept, on the team's instruction: it is a
   real recorded response, and editing it would make it not one.

**No footage is being filmed.** The team has decided to finish with the
clips we already have, so the repository stays media-free and the demo uses
third-party footage. The licensing question that creates is set out in
[FOOTAGE.md](FOOTAGE.md) and is not yet resolved.

### After approval, verify

- [x] `https://github.com/omya3/andaaz-se` opens in a signed-out browser
- [x] README renders (tables, code fences)
- [x] `git clone` into a clean directory, then README steps verbatim
- [x] No `.env` visible in the GitHub file list

---

## Submission checklist

### Repository
- [x] `LICENSE` added — MIT, pending all three members' confirmation
- [x] Pushed to a public repository — https://github.com/omya3/andaaz-se
- [ ] Repo opens in a signed-out browser
- [ ] README setup steps followed on a second machine
- [ ] No `.env`, no credentials, no sample media *(audited clean)*

### Demo video
- [ ] Footage licensing decided — see FOOTAGE.md
- [ ] Both clips pre-processed before recording
- [ ] Recorded at 1280×720+, light theme
- [ ] Under 3:00
- [ ] Uploaded to YouTube, public or unlisted
- [ ] Link opens in a signed-out browser

### Write-up
- [ ] Short description pasted
- [ ] AI coding tools listed (Claude Code / Claude Opus 5)
- [ ] AWS role stated as coverage, not accuracy

### Eligibility
- [ ] Every team member's AWS Builder Center student verification done
- [ ] Confirm no code predates 17 Dec 2026, 08:00 IST — commit timestamps
      alone do not establish this
- [ ] One submission for the team

### Timing
- [ ] Submitted by **mid-afternoon IST Sunday 20 Dec**, not at midnight

---

## Who does what

Three people, two days. Nothing is being filmed, so the only thing blocking
track 1 is one approval.

### Track 1 — app verification
*Blocked on: the clip, then one approval.*

- [x] Clips chosen: `pour_a.mp4` / `pour_b.mp4`, verified as a pair
- [x] Approval given for one Bedrock Converse request
- [x] Run made: 1 call, 1 image, 18 attempts left, no audio branch
- [x] All pass conditions checked, UI **and** exported JSON
- [ ] Save both runs side by side for the recording
- [x] Claims audit updated — every row is backed

### Track 2 — repo publishing
*Blocked on: approval only. Everything else is done.*

- [ ] Decide `PROJECT_DUMP.md` (recommendation: remove)
- [x] MIT added; **all three members must confirm**, and the copyright
      line currently reads "the Andaaz Se team" — replace with names if wanted
- [ ] Confirm eligibility: no code predates 17 Dec 08:00 IST
- [x] Create the public repo, push `master`
- [x] Verify signed-out, README renders, no `.env` listed

### Track 3 — recording and submission
*Can start now on states A, B, C; D–H need track 1.*

- [ ] Record states A, B, C (caption clip — ready today)
- [ ] Record D–H once the Bedrock run is verified
- [ ] Credit both source channels on screen and in the description
- [ ] Edit to under 3:00, check text is legible at 720p
- [ ] Upload to YouTube, public or unlisted
- [ ] Verify the link signed out
- [ ] Paste the write-up, list AI tools
- [ ] All three members: AWS Builder Center student verification
- [ ] Submit **mid-afternoon IST Sunday**, not midnight

---

## If the fresh Bedrock run does not happen

Do not present a replay or a mock as a live AWS call. The truthful fallback,
which is still a real AWS result:

Use the **recorded Bedrock response** in
`tests/fixtures/silent_pour_observations.json` — a genuine Nova Lite reply
from 17 Dec 2026 — and say so on screen: *"recorded Bedrock response from an
earlier run."* The step, the question and the withheld name are all real, and
the test that replays it is in the repository.

What you must not do is film the app with AWS switched off and narrate it as
though Bedrock were running.
