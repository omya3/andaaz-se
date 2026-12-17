# Andaaz Se | YouTube review list and Gemini prompt

Use this alongside [the Claude brief](CLAUDE_HANDOFF.md). Start with the first four links, one at a time. Stop once you have examples of a new failure and a test for it. No need to transcribe entire recipes.

## Four first watches

| ID | Direct YouTube link | Why pick this one? | What to check |
|---|---|---|---|
| V01 | [Suji ka halwa · Anyone can cook with me](https://www.youtube.com/watch?v=rs-pS0kHogQ) | Creator describes Hindi narration and English closed captions. | Compare one number, one unit and a vague phrase with captions on and off. Is the number independently printed in the picture? |
| V02 | [Hotel sambar · Indian Recipes Tamil](https://www.youtube.com/watch?v=CuVA2MUMK5c) | Creator describes Tamil with English subtitles. Same dish family as our sample. | Compare Tamil ingredient names with English renderings. Check whether the subtitles are embedded in the picture or selectable. |
| V03 | [Gajar ka halwa · Ranveer Brar](https://www.youtube.com/watch?v=DLT7hC3oQFg) | Winter dish. The description gives a second pan and ingredient amounts. | Find a precise amount, an informal measure and the moment the two pans join. Verify which details are available inside the video itself. |
| V04 | [Wheat bread · ASMR Kitchen Avenue](https://www.youtube.com/watch?v=854A5ceTf70) | Creator describes kitchen sounds without speech or music. | Look for text before calling this visual-only. Find a change in dough texture and a quantity that would be impossible to verify by sight. |

## Additional tests

| ID | Direct YouTube link | What it adds |
|---|---|---|
| V05 | [Mawa satori · Swarra’s Sweet Delights](https://www.youtube.com/watch?v=F9P6ZJ93N_s) | Marathi with English subtitles per the description. Check names written in different scripts and how local measures are translated. |
| V06 | [Gajar ka halwa Short · Pankaj Bhadouria](https://www.youtube.com/watch?v=AIftX1xZsaA) | Compare fast editing with V03. Track any short-lived label. The title's duration must never become a step timer on its own. |
| V07 | [16 sambar recipes · Creative World](https://www.youtube.com/watch?v=Hbo26FfPKzM&t=210s) | Watch only 3:30–4:25 around the second chapter at 3:58, per the description. Test whether separate recipes are accidentally merged. |
| V08 | [Quick cooker sambar · Hebbars Kitchen](https://www.youtube.com/watch?v=ji4bkE5qwI8&t=82s) | Baseline. Compare 1:22 with 2:30 and 3:49. The powder is used before the video shows how it is made. |

**Verification update.** The team supplied [review observations for V01–V04](../tests/fixtures/video_reviews.json). Gemini reported access to frames and audio for V01–V02, English captions only for V03, and page metadata only for V04. It could not access selectable English captions for V01 or V02. In V02 the English labels were reported inside the picture. This is an account of that review session, not a guarantee about every viewer’s track options. V05–V07 remain candidates selected from the listings. V08 was checked against selected frames in the local four-minute recording. Treat creator descriptions as comparison material, separate from the input to a file-only app.

## Copy into Gemini with one link

> Review this cooking video for a team building an app that preserves family recipes. Use only sources you can actually access. Start by listing access to frames, original audio, dubbed audio, selectable captions and description. Mark each available, unavailable or uncertain. If you can see only metadata or a transcript, say so. Never invent visual details or timestamps.
>
> Give up to five useful moments in a compact table. For each provide mm:ss, short spoken phrase and language, text physically in the frame and its script, separate subtitle text and language, visible action, and what the app can reliably conclude. Mark inaccessible information unknown. Distinguish missing content from inaccessible content. Keep units and fractions exactly as shown. Do not fill gaps from the description or prior knowledge.
>
> Focus on language switches, transliteration, mismatched amounts, short labels, gestures, recipe changes and steps shown out of order. Flag one likely failure and propose one acceptance test. Keep the response under 250 words. No full recipe or transcript.
>
> Video link goes here.

## Additions to the Claude design

1. **Language belongs to a phrase.** For each observation preserve raw wording, source, time, track ID, language if known, script where applicable and lineage. Keep the display language separate. A Hindi phrase can be written as “थोड़ा सा” or “thoda sa”. Latin letters do not imply English. Store mixed or unknown spans when needed. Spoken sound has no script until transcribed.
2. **Distinguish the original from its translations.** Compare speech, on-screen labels, subtitles, dubs and metadata separately. A dub or translated caption can inherit an error. Never count it as a second independent measurement. Preserve conflicting units and let the cook decide. Use a tiny reviewed alias dictionary for names such as jeera, जीरा and cumin. Do not translate an unspecified spoon into a precise teaspoon.
3. **An uploaded file can contain less than a YouTube page.** Inspect the actual streams. A user may see platform captions that their file does not include. Allow an optional subtitle file or pasted note, labelled by source. Distinguish inaccessible, absent and unreadable content.
4. **Separate playback order from preparation order.** In V08 at 1:22 the bottom label gives two tablespoons of sambar powder. A second label at the top points to a later recipe. Around 2:30 the homemade powder section begins. At 3:49 a fine powder is shown. Keep both screen regions, link a named component to its earlier use and offer “Use prepared powder” or “Make powder first”. Preserve original jump times. Do not put every spice from the powder batch directly into the pot or assume the entire batch equals two tablespoons. On the two-minute excerpt, show that the referenced section is unavailable. V07 is a different case, where each chapter is a separate dish.
5. **Record a single controlled family clip.** A 45–60 second home recording with Hindi or Hinglish, a handwritten ingredient label and one delayed gesture fills a gap in edited public videos. Hold it out of prompt tuning. Compare the same action with and without captions and speech.

**Decision rule.** Add a new feature only if the observation changes a recipe field, introduces a missing safeguard or exposes a reproducible failure. A short original recording and the first four watches are enough to guide the next iteration.
