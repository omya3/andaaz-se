# Submission

Paste-ready text for the form, plus the checklist that has to be true first.

---

## Short description

**Andaaz Se — a cooking video becomes a recipe you can check.**

Indian family recipes were never written in numbers. *Thoda sa.* *Do
chammach.* *Andaaz se* — by feel. And half the instruction was never spoken:
she pointed at the pan. Every tool that turns a video into a recipe fills
those gaps with a plausible number, and a plausible number you cannot check
is worse than a blank.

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

**Measured, on a 120 s development clip, read locally:** 20/20 ingredients
placed in the right step, 14 of 18 stated quantities published correctly and
18 of 18 after the open questions are answered, with **zero wrong values and
zero output that no source supports** in both passes. The evidence we have
shows Bedrock improves **coverage of visible actions and hard-to-read
cards** — we are not claiming it improves measurement accuracy, because our
tests do not show that.

199 tests, all offline, with sockets blocked so a test cannot call out or
bill anything.

Built with Claude Code (Claude Opus 5). Amazon Transcribe is implemented and
unit-tested against mocks, but our account returns
`SubscriptionRequiredException`; a support case is open, and the branch is
marked unverified rather than demonstrated.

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
| Bedrock returns the step on the same clip | `test_silent_pour` (recorded response) | **needs the fresh run** |
| Bedrock cannot name an ingredient into a step | `test_silent_pour` | verified offline |
| 20/20, 14/18 → 18/18, zero wrong | `scripts/score_clip.py` | verified offline |
| Coverage gain, not accuracy gain | replay of saved runs | verified offline |
| 199 tests offline | `pytest -q` | verified offline |
| Transcribe unverified | stated as a limitation | honest by construction |

**Do not promote the one "needs the fresh run" line to verified until a live
Bedrock call has been made and recorded.** If that run does not happen, the
truthful fallback is in the checklist.

---

## Submission checklist

### Repository
- [ ] `LICENSE` added (none present; default copyright applies until then)
- [ ] Pushed to a public repository — **needs approval, not done**
- [ ] Repo opens in a signed-out browser
- [ ] README setup steps followed on a second machine
- [ ] No `.env`, no credentials, no sample media *(audited clean)*
- [ ] `PROJECT_DUMP.md` kept or dropped — 309 KB of internal scaffolding

### Demo video
- [ ] Replacement silent clip filmed (team-owned, no watermark)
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
