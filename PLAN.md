# Andaaz Se — build plan

Team `slow_horses` · Omkar (lead), Abdulla, Rajarshi
Submissions close **Sun 20 Dec, midnight IST**. Form opens 08:00 that morning.

---

## The one-sentence pitch

> Record your dadi cooking. Andaaz Se turns her commentary into a recipe a
> first-timer can follow — and when she points at the pan instead of
> describing it, we pull that frame out of the video.

## The three things that win this

Everything else is scaffolding. If you are short on time, protect these.

1. **Honest quantities.** "Thoda sa" becomes `1–2 tbsp · she didn't specify;
   typical for 500 g carrots`, never a fake confident number. Every quantity
   shows what she actually said next to what we inferred.
2. **Visual checkpoints.** Detect `"ab aisa dikhna chahiye"`, take the
   timestamp, pull the frame. **This is the demo.** Nothing else in the
   project will make a judge sit up like a gesture turning into a photo.
3. **Code-switching survives.** Transcribe's `IdentifyMultipleLanguages`
   handles her switching between Hindi and English mid-sentence.

## Scope

**Build**
- Upload a video → recipe with ingredients, steps, visual checkpoints
- Confidence labels on every quantity
- Frame extraction at cue timestamps
- One clean screen that makes the honesty legible

**Do not build** — each of these has killed a hackathon team before
- User accounts, login, saved recipe libraries
- Sharing, social features, comments
- Translation into other languages
- Nutrition info, shopping lists, scaling portions
- A mobile app
- Real-time / streaming transcription

> One feature that runs beats five that almost do. That is a direct quote
> from the judging criteria.

---

## Who does what

| | Owner | Scope |
|---|---|---|
| **AWS + pipeline** | Abdulla | Account, bucket, Bedrock access, `transcribe.py`, `extract.py`, prompt tuning |
| **Frontend + UX** | Rajarshi | `app.py`, layout, the honesty design, polish. **Unblocked now** — use demo mode, no AWS needed |
| **The hard part + video** | Omkar | Cue detection quality, keyframe accuracy, then own the demo video from Saturday morning |

Demo mode means nobody waits on anybody:

```bash
source .venv/bin/activate && streamlit run app.py
```

Sidebar → **Load demo recipe** → the full UI renders with canned data.

---

## Schedule

### Thursday 17 Dec — today, and it is a go/no-go day

Nothing else matters until the transcription question is answered.

1. **AWS account + $200 credits** (Abdulla). Create the account, make an S3
   bucket in `ap-south-1`, request Bedrock model access. Model access can
   take a few minutes to approve — **start this first**.
2. **Record a 2-minute test clip** (Omkar). Someone actually cooking, actually
   talking, in a real kitchen with real noise. Not a clean read-aloud — that
   proves nothing.
3. **Run the preflight:**
   ```bash
   cp .env.example .env            # fill in bucket + region
   python scripts/smoke_test.py --list-models
   python scripts/smoke_test.py    # checks creds, bucket, ffmpeg, Bedrock
   python scripts/smoke_test.py samples/dadi.mp4
   ```
4. **Judge the transcript, not the recipe.** If her words came through
   readable, commit to this idea. If they are mush, **use a clip-on mic and
   record once more before deciding** — mic placement, not Transcribe, is
   usually the problem. Only if the second attempt also fails should you
   switch ideas, and then do it tonight, not Saturday.

### Friday 18 Dec — make it work end to end
- Real video in, real recipe out, no manual steps
- Tune the extraction prompt against 2–3 different recordings
- Frontend wired to real pipeline output
- **By tonight: one complete run you would be willing to show a judge**

### Saturday 19 Dec — harden, then start the video
- Edge cases: silence, a dish with no visual cues, a 15-minute video
- Make failures legible, never a stack trace on screen
- **Afternoon: stop building.** Script the video.
- **Evening: record it.** Re-record as many times as it takes.

### Sunday 20 Dec — finish early
- Morning: final cut, writeup, README
- **Target submission: 20:00 IST, not midnight.** The last four hours are
  your buffer for the thing that will go wrong.

---

## Demo video — 3 minutes, and it is what the judges see

There is no live demo. The video *is* the submission. Script it; do not
improvise.

| Time | Beat |
|---|---|
| 0:00–0:25 | **The problem, with a face.** Real dadi, real kitchen. "She's made this 400 times. It's written down nowhere." |
| 0:25–1:10 | **Upload → recipe.** Show it working. Keep it moving. |
| 1:10–1:50 | **The honesty.** Zoom in on "thoda sa" → a flagged range with its basis. Say out loud: we would rather say we don't know than print a wrong number. |
| 1:50–2:35 | **The keyframe moment. Your best 45 seconds.** She says "ab aisa dikhna chahiye", waves at the pan — and the photo of that exact moment appears in the recipe. Let it land. |
| 2:35–3:00 | **Where AWS fits**, then back to her. Close on the person, not the architecture diagram. |

Record the audio separately if the screen capture mic is poor. Bad audio
reads as a careless project.

## Submission checklist

- [ ] Public repo with a README that explains the hard part
- [ ] Demo video **under 3 minutes**
- [ ] Writeup: who it's for, what it does, where AWS fits
- [ ] AWS usage is visible and explained (mandatory to win a prize)
- [ ] Team locked — **you cannot change it after submitting**
- [ ] Submitted by 20:00, not 23:59
