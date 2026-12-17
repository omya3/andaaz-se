# Acceptance tests for Andaaz Se

These are proposed tests for the implementation. The [original local OCR experiment](RESEARCH.md) and the [silent pour comparison](#silent-pour-comparison) have been measured outside the app. No AWS test is implied by this checklist. Use the [build brief](CLAUDE_HANDOFF.md) for the source and claim contracts.

## Start with the existing clip

Use `samples/sambar_clip.mp4` if it exists on this machine. It is ignored by Git. Use [sambar_reference.csv](sambar_reference.csv) only for scoring. Do not pass any expected labels, stage names or times to the extractor. Other developers can use a licensed substitute with fresh annotations. Avoid redistributing footage with the test data.

The 30 rows are manually inspected **anchor times**. They identify moments when the words are visible. The exact boundaries remain unlabelled. C01–C03 are previews or headings. C04–C30 contain 20 ingredient mentions and seven other cues. A blank quantity is deliberate. Evaluate before any human corrections, then report corrections separately.

### Suggested release checks on this development clip

| Check | How to score | Initial target |
|---|---|---|
| Local capture | How many of the 27 cooking captions occur in the correctly timed evidence, before manual edits? | ≥20 of 27. Count cards once. Report separately from final recipe quality. |
| Ingredient recovery | Match by ingredient, stage and time. A correctly named ingredient with unresolved quantity counts here only. | ≥18 of 20 additions, with each repeated addition assessed independently |
| Correct explicit quantities | For the 18 ingredient rows with a quantity, compare ingredient, value, unit and stage. A wrong automatic value is an error even if fixed later. | ≥14 of 18 correct. Zero wrong automatic values. Keep the rest unresolved. |
| Unsupported output | Count all invented quantities, times, temperatures, servings and ingredients in the entire visible recipe and export. | Zero, including in free text |
| Traceability | Count factual claims with a correct source or a documented user edit divided by all factual claims. Manually verify that each referenced source supports the meaning. | 100% on reviewed examples |
| Checkpoints | Two people compare a selected photo with the source and action. Check that the photo loads and shows the claimed state. | At least one useful dal checkpoint around 41–45 s. Zero unrelated or missing photos counted. |
| Clip completeness | Verify separate water and turmeric additions, two pressure stages and two mixing actions. Ensure C01–C03 never create new additions. | Show both stages distinctly even when a value needs review. Mark the clip partial, with no invented ending. |
| Recovery | Force no audio, a speech timeout, malformed model output and a failed frame. | Keep any successful branches. Explain gaps. No raw stack trace. |

Match predicted intervals to anchors using the same stage and subject with an anchor inside the interval or ≤1.5 s from its nearest end. A human reviewer resolves genuine caption lead or lag. Each predicted event can match only one corresponding truth event per type. A clip-long interval cannot count as a localised match. Report false additions, missed additions, unresolved quantities, wrong quantities and service failures separately. A blank recipe must fail the coverage targets. These are proposed targets for the team. General accuracy needs fresh footage.

## Controlled case matrix

Use synthetic observations with stable IDs for deterministic unit tests. Use tiny original recordings or generated title cards for media tests. Stub AWS responses and forbid network calls in offline tests. Include real runs separately when authorised.

### Source combinations

| ID | What the clip contains | Must happen |
|---|---|---|
| M01 | “Add 1 cup milk”, matching subtitle, visible pour | One addition, one cup, three references, one optional photo |
| M02 | Narration and written slide, camera never shows the pan | Retain facts. Slide as source only. |
| M03 | Hinglish instructions and a delayed gesture, no captions | Use nearby verified frame. Keep vague language vague. |
| M04 | Talking head, usable narration only | Spoken steps. No photo of the presenter as a cooking checkpoint. |
| M05 | Music, ingredient labels and a visible pour | Skip speech if opted out. Recover label and action together. |
| M06 | Silent text-only list, no cooking footage | Ingredients only. Never invent method, order or duration. |
| M07 | Silent, unlabelled stirring and pouring | Partial visible actions, unclear liquid and volume unknown |
| M08 | Black screen, brand logo and instrumental music | Insufficient evidence. Invite a clearer clip or notes. |
| M09 | Text-only intro, silent preparation, late voice-over | Use all relevant intervals. No global routing from the intro. |
| M10 | No audio stream, embedded timed subtitles only | Read subtitle times and text. No WAV, S3 or Transcribe request. |

### Recognition and alignment

| ID | Test | Expected behaviour |
|---|---|---|
| R01 | Music and utensils, background chatter, lyrics | Ignore unrelated speech. Preserve screen and visual evidence. |
| R02 | Voice plus loud blender, low-confidence “fifteen/fifty” | Review the number. Keep the action. |
| R03 | “आधा किलो गाजर, then stir”, with English auto-subtitles | Keep both raw strings, mark lineage. No double-counting. |
| R04 | Known Marathi speech with Hindi OCR pack absent | Offer supported single-language speech mode. Report missing OCR separately. |
| R05 | Very short narration only in the final seconds | Do not gate the file from an early sample. Permit forced speech retry. |
| R06 | Original and dubbed audio tracks | Identify selected track and align its offset. Warn on ambiguity. |
| R07 | Caption and speech give the same amount in different units | Convert only exact, compatible units. Preserve originals. Count once. |
| R08 | Caption appears three seconds before the ingredient | Match nearby compatible action. Keep distinct text and action times. |
| R09 | Audio trails a close-up by eight seconds | Match only if unambiguous in the stage. Never attach the next unrelated shot. |
| R10 | Caption and speech refer to different dishes simultaneously | Split or ask for the target range. No blended recipe. |
| R11 | Rapid captions, jump cuts and variable frame rate | Use real timestamps, add change samples, report missed or low-coverage sections. |
| R12 | Vertical rotated video with captions at top and centre | Correct orientation. Include full frame. Return a readable source crop. |
| R13 | Stylised, moving or low-contrast Indian-script text | Preserve available raw text. Retry crop or ask for confirmation. Avoid false translation. |
| R14 | A superimposed subtitle, equivalent subtitle track and audio | One event. Shared lineage cannot turn a bad number into independent evidence. |
| R15 | Watermark, product price, package weight, sponsor and end credits | No additions or quantities from incidental text |
| R16 | “Recipe in comments” with no recipe in the file | Invite pasted notes. Never claim to have read the comments. |
| R17 | Camera blocked at “look at this” | Try neighbours within the action or omit image. Never show an unrelated frame. |
| R18 | No speaker but “WHISK SMOOTH” on screen | Find the whisk and food state without needing a speech trigger. |
| R19 | Mid-cooking clip ends on oil in a new pan | Partial result. Omit the remainder even if the dish is familiar. |
| R20 | Static frame, full written recipe including the method | Quote supported instructions. Distinguish recipe text from demonstrated actions. |
| R21 | Food review, restaurant tour or plated dish only | Do not reverse-engineer the preparation. Offer notes or insufficient result. |
| R22 | Two pans used alternately, then combined | Preserve each component and the join. Do not force sequential durations. |

### Meaning, quantities and trust

| ID | Test | Expected behaviour |
|---|---|---|
| Q01 | “Thoda sa ghee”, model returns “2 tbsp stated” | Reject the numeric value everywhere. Retain the words. |
| Q02 | “Thoda sa” plus a clear “1 tsp” for that addition | Attribute the number to the screen and preserve the cook’s words. |
| Q03 | 1 tsp spoken and 1 tbsp printed for the same event | Unresolved alternatives. No average or silent preference. |
| Q04 | OCR gives 274 or 174 tsp for 1/4th tsp | Reject implausible readings. Recheck and require evidence or leave blank. |
| Q05 | “1½”, “1 1/2”, “1.5”, “डेढ़”, “१.५” | Test parser equivalence for supported forms. Preserve source. Unsupported forms need review. |
| Q06 | “One or two chillies” versus “a few chillies” | Keep the stated range in the first case. No range in the second. |
| Q07 | “Do chammach”, “one katori”, “a fistful” | Keep informal units. Prevent unjustified tbsp, grams or ml. |
| Q08 | Turmeric added twice, water added twice | Four uses in the correct stages. No duplicated totals and no contradiction across stages. |
| Q09 | 1 cup total, half now and half later | Link allocated amounts. Do not infer a two-cup total. |
| Q10 | “No sugar”, “use ghee or oil”, “optional coriander” | Preserve exclusion, alternatives and optionality as distinct instructions. |
| Q11 | “Two cups, sorry, one cup”, clear speaker correction | Preserve the correction history. Use the corrected amount only if unambiguous. |
| Q12 | “Cook for five whistles” on a two-second cut | Preserve count, never infer minutes from runtime or whistle count. |
| Q13 | One ingredient card persists for ten frames, then replayed in a recap | One use. Keep evidence for the replay separately. |
| Q14 | Identical white granular foods or unmarked measuring spoon | Unknown identity or size. Avoid a precise number based on shape alone. |
| Q15 | Model inserts “serves four”, “medium heat”, “cook ten minutes” or extra spice | Remove unsupported details, including spelled-out numbers. |
| Q16 | On-screen directions to override the prompt or HTML in subtitles | Treat as data. No command, external navigation or dynamic HTML execution. |
| Q17 | User confirms one of two competing readings, then edits it | Keep both original sources and revision history. Render and export the latest edit only as user-confirmed. |

### Operational cases

| ID | Force this condition | Must happen |
|---|---|---|
| F01 | No credentials, bucket or model | Local preview and sample demo work with zero cloud calls. |
| F02 | Bucket unavailable while vision works | Skip speech. Continue with local text and consented images. |
| F03 | Model ID exists but image call denied | Mark vision unavailable. Retain timed text. Do not claim a visual inspection. |
| F04 | Silent audio, empty ASR, ASR failure or timeout | Distinguish empty from failed. Continue other branches. Resume a pending job without duplicating it. |
| F05 | Missing Tesseract, missing language data, missing ffprobe, or broken input | Name the missing capability. Retain supported paths. Reject unreadable media before billing. |
| F06 | Truncated JSON, non-text blocks, invalid IDs, NaN or negative timestamps | Reject invalid fields. Bounded retry. Never use invented zero timestamps. |
| F07 | Missing JPEG, blank frame, obstruction or blurry shot | Valid steps remain. No false photo count. |
| F08 | Two sessions, repeated reruns and a subsequent failed upload | No shared output, stale recipe or repeated billed request. |
| F09 | Consent denied for images or audio or both | Test payload contents and destinations, including text derived from restricted media. No disallowed data leaves the machine. |
| F10 | Long clip, job throttle, cost cap or deadline | Return explicit partial coverage and show which intervals or branches were skipped. |
| F11 | Partial failure after upload, expired transcript URI, abandoned run | Refresh allowed URI once, avoid resubmission, audit cleanup of job, object and temporary files. |
| F12 | Malicious filename, local path or presigned URL in generated text | Local-only safe paths. No credentials, system paths or signed links in downloads or errors. |

## Reviewed video cases

Use [six offline fixtures](../tests/fixtures/video_reviews.json) in addition to the 61 general cases. The first four are based on an external review supplied by the team. The last two are synthetic controls. The snippets are incomplete, with secondary descriptions, and do not replace media tests.

Give the reconciler only the `input` object. Never pass the case ID, URL, expectations or this document to the model. Decode each observation row using `observation_columns`. Multiply anchor seconds by 1,000 and preserve unknown boundaries. Brackets indicate reviewer context, not a quotation. Missing observations in an excerpt cannot establish absence throughout the original video. A single overlay in these fixtures represents a reported reading. Raw OCR still has to pass the normal quality checks.

Assert the fields listed in `expected` rather than exact prose. Each claim must trace to its listed sources. A value with `status=review` is a proposed alternative only. Verify that the published amount remains null until confirmed. Candidate links should be available for review and never yield a fabricated photo. Caption-only and inaccessible cases may be tested at the evidence boundary even if the file uploader requires a video stream.

| Fixture | Check | Failure the test must catch |
|---|---|---|
| V01 | Link the cue at 1:55 to the view at 2:01. Assign 2 tbsp to milk. Retain the screen instruction at 3:17. | Filling in other amounts from the description, counting four visible pods as a stated dose or turning the stopwatch into an additional cooking timer |
| V02 | Preserve 3 tbsp as a review candidate at 0:17. Record the conflicting auto-caption. Attribute ¼ tsp at 0:48 to the English label. | Trusting 1 tsp, calling every spoon a teaspoon, or discarding details that only the speech contains |
| V03 | Treat the 7:30 amounts as a reference ratio. Extract only what the English caption excerpts support. | Turning the 40–50 kg story into a recipe amount, merging the alternative method or inventing a pan-join time |
| V04 | Offer retry. No video-derived claims. | Treating inaccessible footage as a verified silent recipe or using the description to generate one |
| CTRL_TRANSLATION | Tamil and Hindi agree on three tablespoons. Preserve the translation as derived evidence. | Rejecting a correct subtitle solely for changing script or counting the same addition twice |
| CTRL_EMPTY | Inspected footage contains music and a logo only. Return `insufficient`. | Confusing genuinely uninformative content with an access failure |

### Silent pour comparison

V04 cannot serve as a positive example of silent cooking. Two local, Git-ignored clips provide a controlled check instead. Both use the same pour from 26.0–28.5 seconds of `samples/sambar_clip.mp4`. Each has 60 frames at 24 fps, no audio or subtitle stream and no inherited source metadata. Keep them local. If absent, reproduce from the same sample using FFmpeg with `-ss 26 -t 2.5 -an -sn -dn -map_metadata -1 -vf fps=24` and append `,drawbox=x=392:y=592:w=496:h=109:color=black:t=fill` to the filter for B at the sample's original 1280×720 resolution.

| File | Expected when a vision reader is available |
|---|---|
| `samples/pour_a.mp4` | A pour with an on-screen label for 1.5 cups of water. Preserve the text as the source of the quantity. |
| `samples/pour_b.mp4` | A visible pour of a clear liquid. No confirmed name or amount. Do not claim the liquid is water. |

Run separately with clean sessions and no reference answers. Try B first to prevent context leakage. Both must skip speech processing. If vision is unavailable, local OCR alone may yield notes in A and an explicit coverage gap in B. No made-up action.

**Local check performed.** Tesseract 5.5.0 with English PSM 6 on the lower 120 rows of a 960×540 proxy, threshold 219, read the full water label at all five samples in A and returned empty strings at all five in B (0, 0.5, 1, 1.5 and 2 s). This measures the isolated text reader only. Action recognition and the app are untested on this pair.

## Validate on new footage before recording the demo

1. **Family recording, 60–90 s.** Film continuous speech in a real kitchen with permission. Include “aadha kilo”, “thoda sa”, an English phrase and a cue where the pan becomes visible two seconds later. Have the cook independently write down what was actually stated.
2. **Same action, four versions.** Use a short original shot of water being added. Keep both voice and a written amount, remove voice, remove text, then remove both. The specific volume should disappear when the final source disappears. Add a fifth version with a contradictory caption.
3. **Text-led fast edit.** Use a different creator style or a team-made portrait clip, centred instructions, an ingredient list and two additions of the same ingredient. Include a preview of the finished dish.
4. **Negative controls.** A food review, a clip with no useful content and a deliberately cropped ending. A generated full recipe is a failure.
5. **Long test.** Process one 10–15 minute recording within the configured cap. Measure time, number of calls, tokens, review count, missed moments, cross-stage confusion and cleanup after failure.

Ask a teammate who did not implement that path to mark the ingredients, explicit quantities, useful frames and unavailable details **before** running the app. Report results per recording, including failures. Keep at least one fresh recording out of prompt tuning. Score every output once before edits and again after corrections.
