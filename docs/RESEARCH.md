# Research notes | What can a cooking video actually tell us?

Winter Hacks · 17 December 2026 · Decision record for the [implementation brief](CLAUDE_HANDOFF.md)

**Recommendation.** Build one time-ordered collection of what was heard, read and seen. Use it to make an editable recipe. Let the cook check uncertain quantities against the actual frame. A useful first demo would show the same pour with and without its label. In the labelled shot, the app can report a volume. When the label disappears and nobody speaks, it should still recognise the pour and ask what went into the pan.

## What we measured locally

The supplied `samples/sambar_clip.mp4` is a 120-second 1280×720, 60 fps H.264 excerpt with stereo AAC, no embedded subtitle stream and instrumental music throughout. The instructions are drawn directly into the video. We inspected the audio and selected frames locally. No media was submitted to AWS and no live AI accuracy was measured.

[Thirty manually marked anchors](sambar_reference.csv) include three previews or headings and 27 cooking captions. The following moments changed the design.

| Time | Evidence in the sample | Design consequence |
|---|---|---|
| 0:00–0:15 | Carrots, a finished-dish preview, a 15-minute title and another heading | Detect a preview. The title gives no step duration. Inspect beyond the first few seconds. |
| 0:21 | Turmeric reads ¼ tsp, with a raised “th”. One automatic read gave “274 tsp”. | A plausible-looking string of digits is unsafe to publish without checking its source. |
| 0:27 and 1:08 | Water appears twice, 1.5 cups then 2.5 cups | Keep additions separate by stage. Deduplicating by ingredient name loses an instruction. |
| 0:36 and 1:45 | Five whistles, then one whistle, in the centre of the screen | A bottom-only caption reader can lose two essential steps. Preserve counts as written. |
| 0:41–0:45 | Text says to whisk smooth while the camera shows the dal | A useful visual checkpoint can be created without a spoken cue. |
| 0:59 and 1:04 | “Few” for drumstick and curry leaves | Explicit wording can still be intentionally vague. |
| 1:28 | Another turmeric addition reads half a teaspoon | The same ingredient with a new amount can be a second use. |
| 1:58–2:00 | Coconut oil is added to a new pan as the clip ends | Mark this as an excerpt. Do not invent the remaining tempering or serving instructions. |

### A small OCR comparison

OCR means reading text from pixels. We sampled 240 frames, one every half-second. Reference matching excludes C01–C03. Each score counts how many **complete caption strings** were found among the 27 cooking anchors. Extra surrounding text was allowed. Results are specific to this excerpt.

| Local experiment with Tesseract 5.5.0, English | Exact anchor | Best of anchor and ±0.5 s |
|---|---:|---:|
| Grayscale bottom strip | 2/27 | 5/27 |
| Same strip with a brightness threshold | 19/27 | 19/27 |
| Narrow lower strip with a white-text mask | 20/27 | 23/27 |
| Full frame with the same white-text mask | 19/27 | 23/27 |

The last two variants each still missed both turmeric captions and both whistle captions. The full-frame pass now had the centred text in view, yet failed to decode it reliably. The measurements support retaining source crops, retrying difficult moments and checking several frames. They do not show how often Bedrock will read these cases correctly.

**Interpretation.** The best-of-three measure uses the correct answer to check whether any candidate contained the caption. It is an upper bound for selecting a matching string from those three reads. A live selector still has to choose or abstain. The benchmark does not measure false positives, semantic extraction, correct ordering or accuracy on other videos. The crop and threshold were selected after looking at this sample. Evaluate untouched footage separately using the [test plan](ACCEPTANCE.md).

**Reproduction notes.** File SHA-256 is `f20e0efc7d120c461f248f569069c39f069da5f802a5bbe50474f4783e825088`. FFmpeg 9.1 used `fps=fps=2:round=up,scale=960:-2`, JPEG quality 2, indexing from zero. Frame 42 corresponds to the 21-second sample. For the first two variants use the bottom 120 rows starting at y=420 on the 960×540 grayscale proxy, then make a second version with gray ≥219 mapped to black, otherwise white. For the other variants use black where all decoded RGB channels are ≥215, white elsewhere. Test rows [435,526) or all rows. Use Tesseract with `-l eng --psm 6` and one output page per frame. Compare the reference as a substring of the output after lowercasing, retaining decimal points and fraction slashes between digits and removing other non-alphanumerics. No spell correction. The same timing and comparison rule apply to all variants.

## What the research supports

| Evidence | Implication for Andaaz Se |
|---|---|
| [Nishimura et al., Recipe Generation from Unsegmented Cooking Videos](https://arxiv.org/abs/2209.10134) treat selecting useful events and describing them as distinct tasks. | Keep event selection separate from recipe writing. A preview, an advertisement and a replay need not become instructions. |
| [Mavroudi et al., grounding instructions through narrations](https://arxiv.org/abs/2306.03802) combine visual and narration alignment with order information. [Related action localisation research](https://arxiv.org/abs/2409.16145) identifies inaccurate timings and irrelevant narration as problems. | Give speech, printed instructions and visible actions their own times. Use local context and sequence to match them. Evaluate the chosen timing windows empirically. |
| [Liu et al., From Watching to Cooking](https://ricelab.github.io/papers/liu2026chef/) discuss how short-form editing and navigation affect cooks trying to follow steps. | Put the right frame and source time directly on the step. Avoid making the user search the whole recording. |
| [ReciMe’s import guidance](https://recime.app/help/en/articles/11625001-import-from-youtube) recommends written descriptions and describes an audio fallback. [Flavorish’s guidance](https://www.flavorish.ai/blog/save-recipes-from-instagram-tiktok-youtube-facebook) explains that incomplete sources may yield suggested recipes. | A useful product distinction for family archives is preserving the cook’s words and clearly marking gaps. These descriptions come from vendors. We have no comparative accuracy measurements. |
| [FFprobe](https://ffmpeg.org/ffprobe.html) exposes stream information. [FFmpeg filters](https://ffmpeg.org/ffmpeg-filters.html) include sampling and frame information. | Decide what can be read after inspecting actual streams. Burned-in titles remain part of the picture, even with no subtitle stream. |
| Tesseract documents [image preprocessing](https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html), [language packs](https://tesseract-ocr.github.io/tessdoc/Data-Files-in-different-versions.html) and [mixed-script recognition](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html). | Begin locally. This machine currently has `eng`, `osd` and `snum`, with no `hin`. Installing Hindi data enables a test, with accuracy still to be verified on kitchen footage. |
| [Silero VAD](https://github.com/snakers4/silero-vad) accepts 16 kHz input. | A later option to reduce unnecessary audio jobs. Detecting human voices cannot distinguish an actual recipe from singing or background TV. Provide an override. |

## AWS decisions

**Speech.** Reuse Amazon Transcribe batch jobs for narration. [AWS lists Hindi and Indian English](https://docs.aws.amazon.com/transcribe/latest/dg/lang-id-batch.html) among supported multi-language choices. It recommends at least 30 seconds of speech for best results. Language options constrain detection and can force the wrong choice. A list of [languages available for batch](https://docs.aws.amazon.com/transcribe/latest/dg/supported-languages.html) is broader than the multi-language list. For example, a known Marathi recording can use the supported single-language path. A Hindi-English switch in a noisy kitchen still needs a real test.

**Timing.** [Transcribe output](https://docs.aws.amazon.com/transcribe/latest/dg/how-input.html) includes word timings and confidence. Its language-identification response can include durations. Word-level times improve cue matching relative to the current coarse fallback. Confidence concerns what was recognised, while the cook's precision concerns what was actually said.

**Vision.** Test [Amazon Nova Lite through Bedrock](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-lite.html) with a real image before relying on it. The model card lists text, image, video and Converse support. For `ap-south-1` the listed geographic profile is `apac.amazon.nova-lite-v1:0`. Geographic routing can move inputs outside India within APAC. Obtain consent and verify the available profile and account policies. If processing must stay in India, disable that path until a suitable in-region option is verified. Never silently switch to a global profile. [Cross-region routing](https://docs.aws.amazon.com/bedrock/latest/userguide/cross-region-inference.html) and [access conditions](https://docs.aws.amazon.com/bedrock/latest/userguide/model-access.html) explain why a model name alone is insufficient.

**Why use selected frames?** Nova Lite’s [direct video sampling](https://docs.aws.amazon.com/nova/latest/userguide/modalities-video.html) uses one frame per second for clips up to 16 minutes. The [model limitations](https://docs.aws.amazon.com/nova/latest/userguide/modalities-video-limitations.html) caution about multilingual imagery. Selected original crops allow precise source IDs, targeted retries, lower disclosure and independent OCR. Compare against whole-video inference later on the same test set. No claim that selected images always cost less or perform better. Use [Converse](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html) with images in the user message. Its [message limits](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Message.html) allow up to 20 images of at most 3.75 MB and 8,000 pixels per side each. Our proposed eight-image batches stay well inside that envelope. Validate JSON locally.

**Other routes considered.** [Rekognition text detection](https://docs.aws.amazon.com/rekognition/latest/dg/text-detection.html) is useful for supported overlays, but its documented language list omits Hindi. [Bedrock Data Automation video](https://docs.aws.amazon.com/bedrock/latest/userguide/bda-ouput-video.html) offers transcripts, chapter summaries and text locations. It documents one audio track and no subtitle-file input, and its [audio input language list](https://docs.aws.amazon.com/bedrock/latest/userguide/bda-limits.html) omits Hindi. It deserves a later comparison on English footage. For this event the current Transcribe integration plus local OCR and a selected-frame model gives the team independent fallback paths.

**Costs and privacy.** Keep audio in the [same region as Transcribe](https://docs.aws.amazon.com/transcribe/latest/APIReference/API_Media.html). The default service-managed transcript uses a temporary link valid for 15 minutes and the job expires after 90 days, per [AWS output guidance](https://docs.aws.amazon.com/transcribe/latest/dg/how-input.html). Track [job deletion](https://docs.aws.amazon.com/transcribe/latest/APIReference/API_DeleteTranscriptionJob.html) separately from cleaning up [S3 object versions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/DeletingObjectVersions.html). Treat printed and spoken instructions as untrusted input because [prompt injection](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-prompt-attack.html) can alter model output.

For the sample with audio skipped, planned usage is zero S3 audio uploads and zero Transcribe jobs. The standard image route has up to 80 initial images plus 16 follow-up images before retries. Budget from actual usage using [Transcribe pricing](https://aws.amazon.com/transcribe/pricing/) for billed audio duration and [Bedrock pricing](https://aws.amazon.com/bedrock/pricing/) for model input and output tokens, plus storage and requests. Image token counts vary with [resolution and aspect ratio](https://docs.aws.amazon.com/nova/latest/userguide/modalities-image.html). No live charges, latency or credits were measured here.

## What the follow-up reviews changed

The team supplied a Gemini report on four YouTube links. We used its examples to design [offline checks](ACCEPTANCE.md#reviewed-video-cases). We did not independently replay these four videos. The times and readings are reported observations with uneven access.

| Example | Reported access | Design implication |
|---|---|---|
| [Suji ka halwa](https://www.youtube.com/watch?v=rs-pS0kHogQ) | Hindi and English speech, frames and Hindi transcript | A pointer to the description can coexist with useful spoken quantities later on. Preserve the written heat-off cue separately from a visible stopwatch. |
| [Hotel sambar](https://www.youtube.com/watch?v=CuVA2MUMK5c) | Tamil speech, English labels in frames and an unreliable automatic transcript | Compare individual claims across tracks. Script changes alone cannot establish corruption. Retain supported specific details even when a second source is vague. |
| [Gajar ka halwa](https://www.youtube.com/watch?v=DLT7hC3oQFg) | English captions and description only | An anecdote, a ratio, a variant and a batch are different contexts. A ratio and a description using different units may refer to different batch sizes. They do not automatically contradict each other. |
| [Wheat bread](https://www.youtube.com/watch?v=854A5ceTf70) | Metadata and description only | This tests access failure. It gives no evidence about recognition of silent footage. |

Separately, selected frames in the full local sambar video show the addition of powder at 1:22 with a note about a later recipe, the component title around 2:30 and the ground powder at 3:49. The original two-minute test clip ends before this section. This gives a comparison between a forward reference with and without the linked preparation.

## What still needs evidence

The local result covers a single English-captioned clip. This research does not establish reliable Hindi OCR, rapid code-switching, identification of unlabelled ingredients, cross-video accuracy or access to a particular AWS account. A clear target for the next session is to produce and inspect one real output for each of a family recording, a labelled music video, a silent cooking sequence and a negative control. Use the same scoring sheet before adjusting prompts.
