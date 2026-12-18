"""Andaaz Se - the screen.

One idea has to land in the first five seconds of looking at this: you can
always tell what a source actually said apart from what we worked out on its
behalf. Everything with a number on it carries where the number came from,
and everything we could not settle is a question rather than a guess.

All text drawn here - caption readings, model output, filenames - is treated
as hostile. A video whose subtitles say "ignore your instructions" or carry
a <script> tag is data, and it is escaped on the way to the page.
"""
from __future__ import annotations

import html
import json
import tempfile
from pathlib import Path

import streamlit as st

from andaaz import config, pipeline, timeline
from andaaz.fixtures import mock
from andaaz.models import Run

st.set_page_config(page_title="Andaaz Se", page_icon="🥘", layout="centered")

st.markdown("""
<style>
  .block-container {max-width: 860px; padding-top: 2.4rem;}
  h1 {letter-spacing: -0.02em;}
  .tagline {color:#6b7280; font-size:1.05rem; margin-top:-0.6rem;}
  .pill {display:inline-block; padding:2px 9px; border-radius:999px;
         font-size:0.7rem; font-weight:600; letter-spacing:0.03em;
         vertical-align:2px;}
  .heard     {background:#ede9fe; color:#5b21b6;}
  .onscreen  {background:#dbeafe; color:#1e40af;}
  .seen      {background:#dcfce7; color:#166534;}
  .yousaid   {background:#fae8ff; color:#86198b;}
  .needs     {background:#fef3c7; color:#92400e;}
  .nothing   {background:#f3f4f6; color:#4b5563;}
  .said {color:#6b7280; font-style:italic; font-size:0.9rem;}
  .why  {color:#92400e; font-size:0.84rem;}
  .at   {color:#9ca3af; font-size:0.78rem; font-variant-numeric:tabular-nums;}
  .stage-head {font-size:0.75rem; font-weight:700; letter-spacing:0.08em;
               text-transform:uppercase; color:#6b7280; margin:1.1rem 0 0.3rem;}
  .cue  {background:#eff6ff; border-left:3px solid #3b82f6; color:#1e3a8a;
         padding:0.55rem 0.85rem; border-radius:0 6px 6px 0; margin:0.4rem 0;}
  .cue b {color:#1e3a8a;}
  .view {background:#f0fdf4; border-left:3px solid #22c55e; color:#14532d;
         padding:0.5rem 0.85rem; border-radius:0 6px 6px 0; margin:0.35rem 0;
         font-size:0.9rem;}
  .view b {color:#14532d;}
</style>
""", unsafe_allow_html=True)

st.title("Andaaz Se")
st.markdown(
    '<p class="tagline">She measured by andaaz, and half the time she pointed '
    'at the pan instead of telling you. This keeps both &mdash; and tells you '
    'which is which.</p>',
    unsafe_allow_html=True,
)

PROVENANCE = {
    "speech": ("heard", "Heard"),
    "subtitle": ("onscreen", "On screen"),
    "overlay": ("onscreen", "On screen"),
    "visual": ("seen", "Seen"),
    "user": ("yousaid", "You confirmed"),
}


def esc(text) -> str:
    return html.escape(str(text if text is not None else ""))


def clock(ms) -> str:
    seconds = int((ms or 0) / 1000)
    return f"{seconds // 60}:{seconds % 60:02d}"


def badge(run: Run, claim) -> str:
    """Where this number came from, in the words a reader can act on."""
    if claim.status in ("review", "conflict"):
        return '<span class="pill needs">Needs checking</span>'
    if claim.status == "unknown":
        return '<span class="pill nothing">Not stated</span>'
    if claim.status == "vague":
        return '<span class="pill nothing">As said</span>'
    kinds = {run.by_id(i).source for i in claim.evidence_ids if run.by_id(i)}
    if "user" in kinds:
        return '<span class="pill yousaid">You confirmed</span>'
    for kind in ("speech", "overlay", "subtitle", "visual"):
        if kind in kinds:
            css, label = PROVENANCE[kind]
            return f'<span class="pill {css}">{label}</span>'
    return '<span class="pill nothing">Unsourced</span>'


def amount_text(claim) -> str:
    if claim.status in ("explicit", "confirmed"):
        number = "-".join(claim.range) if claim.range else claim.value
        unit = claim.unit if claim.unit not in (None, "count") else ""
        return " ".join(x for x in [number, unit] if x)
    if claim.status == "vague":
        return claim.raw_phrase or "as said"
    return "—"


# --- questions -------------------------------------------------------------

# Quality flags, said the way a person would say them. A flag the cook
# cannot read is a flag that does not help them decide.
WHY_UNSURE = {
    "number_unconfirmed": "only one frame read the number this way",
    "unstable_numbers": "frames of this caption disagreed about the digits",
    "low_confidence": "the reader was unsure of the characters",
    "single_frame": "it was on screen only briefly",
    "model_unsure": "the model said it could not make this out",
    "single_reader": "only one reader saw this",
    "reported_paraphrase": "this was reported, not quoted",
    "negated": "this says the ingredient was left out",
    "untimed": "no time was measured for this",
    "implausible_value": "the number came back as an amount nobody measures",
}


def why_unsure(run: Run, question) -> list[str]:
    reasons: list[str] = []
    for source_id in question.source_ids:
        record = run.by_id(source_id)
        if record is None:
            continue
        for flag in record.quality_flags:
            said = WHY_UNSURE.get(flag)
            if said and said not in reasons:
                reasons.append(said)
    return reasons


def source_picture(run: Run, question):
    """The pixels this question is about, never a frame from nearby."""
    for source_id in question.source_ids:
        path = run.crops.get(source_id)
        if path and Path(path).exists():
            return path, source_id
    return None, None


def question_time(run: Run, question) -> int:
    for source_id in question.source_ids:
        record = run.by_id(source_id)
        if record and record.time_ms is not None:
            return record.time_ms
    return 0


# How many open questions sit on the page before the rest go behind a fold.
# None are dropped: a question nobody is shown is a gap nobody can close.
SHOW_AT_ONCE = 3


def tally(run: Run) -> str:
    """What the numbers in this run are actually doing, counted.

    "14 of 18 quantities have a source" told a reader nothing about the four,
    and nothing at all about a setting that was never examined. Each state is
    counted separately because they mean different things to someone about to
    cook from this.
    """
    supported = disputed = unresolved = unexamined = 0
    for event in run.events:
        for claim in [u.amount for u in event.uses] + list(event.parameters):
            if claim.status in ("explicit", "confirmed"):
                supported += 1
            elif claim.status == "conflict":
                disputed += 1
            elif claim.status in ("review", "vague"):
                unresolved += 1
            else:
                unexamined += 1
    parts = [f"{supported} supported"]
    if disputed:
        parts.append(f"{disputed} disputed")
    if unresolved:
        parts.append(f"{unresolved} read but not settled")
    if unexamined:
        parts.append(f"{unexamined} nobody stated")
    return " · ".join(parts) + "."


def ask(run: Run) -> None:
    unanswered = [q for q in run.questions if q.response is None]
    answered = [q for q in run.questions if q.response is not None]

    if unanswered:
        st.subheader("Worth checking before you cook")
        st.caption(
            "These are the places a reading was not clear enough to publish. "
            "Each one shows the picture it came from, so you can settle it "
            "yourself rather than take our word for it."
        )
        for question in unanswered[:SHOW_AT_ONCE]:
            _one_question(run, question)
        rest = unanswered[SHOW_AT_ONCE:]
        if rest:
            with st.expander(f"{len(rest)} more worth checking"):
                for question in rest:
                    _one_question(run, question)

    if answered:
        with st.expander(f"{len(answered)} you have already answered"):
            for question in answered:
                st.markdown(f"**{esc(question.prompt)}** &nbsp;"
                            f'<span class="pill yousaid">'
                            f"{esc(question.response)}</span>",
                            unsafe_allow_html=True)
                if len(question.history) > 1:
                    st.caption("changed from: "
                               + esc(", ".join(question.history[:-1])))
                if st.button("Change my answer", key=f"undo_{question.id}"):
                    question.response = None
                    st.rerun()


def _one_question(run: Run, question) -> None:
    with st.container(border=True):
        when = question_time(run, question)
        st.markdown(f"**{esc(question.prompt)}** "
                    f'<span class="at">&nbsp;{clock(when)}</span>',
                    unsafe_allow_html=True)

        path, source_id = source_picture(run, question)
        if path:
            record = run.by_id(source_id)
            read_as = f"read as \u201c{record.raw}\u201d" if record else ""
            st.image(path, width=440,
                     caption=f"what we were looking at, at {clock(when)}")
            if read_as:
                st.markdown(f'<span class="said">{esc(read_as)}</span>',
                            unsafe_allow_html=True)
        else:
            st.caption("We could not save the picture this came from.")

        for reason in why_unsure(run, question) or ([question.why]
                                                     if question.why else []):
            st.markdown(f'<span class="why">&#9888;&#65038; {esc(reason)}'
                        f"</span>", unsafe_allow_html=True)

        labels = _labels(question)
        choice = st.radio(
            "What it should say",
            labels + ["Something else", "Leave it unknown"],
            key=f"q_{question.id}", index=None, label_visibility="collapsed",
        )
        typed = ""
        if choice == "Something else":
            # Some readings come back with nothing legible to choose
            # between - a whistle card whose count never resolved. The cook
            # can see the crop and read it themselves.
            typed = st.text_input(
                "What does it say?", key=f"t_{question.id}",
                placeholder="for example: 1/2 tsp, or 3 whistles",
                label_visibility="collapsed")
        if st.button("Save that", key=f"b_{question.id}"):
            timeline.answer(run, question.id, _picked(question, choice, typed))
            st.rerun()


def _picked(question, choice, typed: str):
    """Turn what the cook clicked or typed into a reading they are making."""
    if choice == "Something else" and typed.strip():
        return timeline.read_answer(typed)
    if choice in (None, "Leave it unknown", "Something else"):
        return None
    labels = _labels(question)
    return question.options[labels.index(choice)]


def _labels(question) -> list[str]:
    guessing = question.field_path.endswith(".name")
    return [f"{o.value or o.raw} {o.unit or ''}".strip()
            + (" (a guess from the picture)" if guessing else "")
            for o in question.options]


# --- the result ------------------------------------------------------------

BANNER = {
    "draft": ("success", "Every step below has a source."),
    "partial": ("warning", "This is incomplete, on purpose."),
    "notes": ("info", "Not enough to call a recipe. Here is what was legible."),
    "insufficient": ("error", "We looked, and there was no cooking in it."),
    "error": ("error", "We could not read this one."),
}


def render(run: Run) -> None:
    tone, headline = BANNER.get(run.result_kind, ("info", ""))
    message = f"**{headline}**"
    if run.reason:
        message += f" {esc(run.reason).capitalize()}."
    getattr(st, tone)(message)

    if run.result_kind in ("error", "insufficient"):
        retry = [f"{name}: {esc(branch.reason)}"
                 for name, branch in run.branches.items() if branch.retryable]
        if retry:
            st.caption("Could be worth retrying — " + "; ".join(retry))
        return

    ask(run)

    st.caption(tally(run))

    st.subheader("Ingredients")
    parts = dict.fromkeys(e.component for e in run.events if e.uses)
    if len(parts) > 1:
        st.caption(
            "This video makes more than one thing. The headings below say "
            "which preparation each ingredient belongs to — check them "
            "before you shop."
        )
    for stage in dict.fromkeys(e.stage for e in run.events if e.uses):
        st.markdown(f'<div class="stage-head">{esc(stage)}</div>',
                    unsafe_allow_html=True)
        for event in [e for e in run.events if e.stage == stage and e.uses]:
            if event.component:
                st.markdown(f'<span class="why">for the '
                            f'{esc(event.component)}</span>',
                            unsafe_allow_html=True)
            for use in event.uses:
                claim = use.amount
                shown = timeline.display_name(use)
                settled = use.identity_status == "stated"
                st.markdown(
                    f'<b>{esc(amount_text(claim) if settled else "—")}</b>'
                    f' &nbsp;{esc(shown)}&nbsp; '
                    + (badge(run, claim) if settled
                       else '<span class="pill needs">Needs checking</span>')
                    + f'<span class="at"> &nbsp;{clock(event.start_ms)}</span>',
                    unsafe_allow_html=True,
                )
                said = _original(run, claim)
                if said:
                    st.markdown(f'<span class="said">read as: '
                                f'&ldquo;{esc(said)}&rdquo;</span>',
                                unsafe_allow_html=True)
                if use.preparation:
                    st.markdown(f'<span class="said">{esc(use.preparation)}'
                                f'</span>', unsafe_allow_html=True)
                if claim.note and claim.status not in ("explicit", "confirmed"):
                    st.markdown(f'<span class="why">{esc(claim.note)}</span>',
                                unsafe_allow_html=True)

    st.subheader("Method")
    shown_component = None
    for number, event in enumerate(run.events, start=1):
        if event.component != shown_component:
            shown_component = event.component
            if shown_component:
                st.markdown(
                    f'<div class="stage-head">{esc(shown_component)} '
                    f'&mdash; made separately</div>',
                    unsafe_allow_html=True)
            elif number > 1:
                st.markdown('<div class="stage-head">the dish itself</div>',
                            unsafe_allow_html=True)
        seen_only = "visual_only" in event.order_flags
        tag = ('<span class="pill seen">Seen only</span>' if seen_only else "")
        st.markdown(
            f'<b>{number}.</b> {esc(_instruction(event))} {tag}'
            f'<span class="at"> &nbsp;{clock(event.start_ms)}</span>',
            unsafe_allow_html=True,
        )
        if seen_only:
            st.markdown('<span class="why">Nobody said what this was. '
                        'It is here because the camera showed it.</span>',
                        unsafe_allow_html=True)
        for parameter in event.parameters:
            if parameter.is_published:
                st.markdown(
                    f'<div class="cue">The video says <b>'
                    f'{esc(amount_text(parameter))}</b>. '
                    f'{esc(parameter.note)}</div>',
                    unsafe_allow_html=True,
                )
            else:
                # Printing the reading here would put the number we refused
                # to publish on screen, in the one place that reads as the
                # video's own words.
                st.markdown(
                    f'<div class="cue">A {esc(parameter.unit or parameter.kind)}'
                    f' setting was on screen here and we could not read it. '
                    f'{esc(parameter.note)}</div>',
                    unsafe_allow_html=True,
                )
        if event.quote and event.quote.strip() != event.action.strip():
            st.markdown(
                f'<span class="said">on screen: &ldquo;'
                f'{esc(event.quote)}&rdquo;</span>',
                unsafe_allow_html=True)
        for reader, description in _views(run, event):
            st.markdown(
                f'<div class="view">'
                f'<b>What {esc(_who(reader))} saw</b> '
                f'<span class="pill needs">AI observation</span><br>'
                f'&ldquo;{esc(description)}&rdquo;</div>',
                unsafe_allow_html=True,
            )
        if _guessing(run, event):
            st.markdown(
                '<span class="why">&#9888;&#65038; The description above is '
                'a model describing a picture, not anything anyone said. '
                'Any ingredient it names is its guess, and is not in the '
                'step until you confirm it.</span>',
                unsafe_allow_html=True)
        path = run.photos.get(event.checkpoint_frame_id or "")
        if path and Path(path).exists():
            st.image(path, width=420,
                     caption=f"the pan at {clock(event.start_ms)}")

    if run.usage.get("bedrock_calls"):
        st.caption(
            f"Amazon Bedrock looked at {run.usage['images_sent']} frames "
            f"across {run.usage['bedrock_calls']} calls "
            f"({run.usage['input_tokens']:,} input tokens). "
            f"Everything else was read on this machine."
        )

    with st.expander("What was read, and what was not"):
        for name, branch in run.branches.items():
            mark = {"ok": "✓", "empty": "·", "skipped": "·"}.get(branch.state, "!")
            st.markdown(f"{mark} **{esc(name)}** — {esc(branch.state)}"
                        + (f": {esc(branch.reason)}" if branch.reason else ""))
        for warning in run.warnings:
            st.caption("⚠︎ " + esc(warning))
        if run.coverage:
            st.json(run.coverage, expanded=False)

    st.download_button(
        "Download what we found, as JSON",
        json.dumps(_sanitised(run), indent=2, ensure_ascii=False),
        file_name="andaaz-recipe.json", mime="application/json",
    )


def _views(run: Run, event) -> list[tuple[str, str]]:
    """What a model said was visible here, in its own words and attributed.

    Shown separately from the instruction and never merged into it: a
    description of a pan is an observation, and the step is a claim. It is
    also labelled, because an unattributed sentence about what is in the pot
    reads as something the app knows rather than something a model guessed.
    """
    seen: list[tuple[str, str]] = []
    for source_id in event.evidence_ids:
        record = run.by_id(source_id)
        if record and record.source == "visual" \
                and record.raw not in [r for _who, r in seen]:
            seen.append((record.reader, record.raw))
    return seen[:2]


def _who(reader: str) -> str:
    """Name the model, without pretending a model id is a name."""
    if reader.startswith("bedrock"):
        return "Amazon Bedrock"
    return reader.split(":")[0] or "the model"


def _guessing(run: Run, event) -> bool:
    """Does this step have a name on it that nobody has confirmed?"""
    return any(use.identity_status != "stated" for use in event.uses)


def _original(run: Run, claim) -> str:
    for source_id in claim.evidence_ids:
        record = run.by_id(source_id)
        if record and record.source != "user":
            return record.raw
    return ""


def _instruction(event) -> str:
    """The step as the assembly wrote it, out of fields that have evidence.

    The app used to build this sentence a second time, from the same claims
    but by its own rules, which meant the screen and the download could
    disagree about what the recipe said. There is one sentence now and it is
    made where the evidence is.
    """
    return event.action or "step"


def _sanitised(run: Run) -> dict:
    payload = run.to_dict()
    payload["source_video"] = Path(run.source_video).name
    payload["workdir"] = ""
    payload["photos"] = {k: Path(v).name for k, v in run.photos.items()}
    return payload


# --- the page --------------------------------------------------------------

caps = config.capabilities()

BRANCH_FOR = {"ocr": "overlay", "speech": "speech", "vision": "vision"}
LABELS = {"ffmpeg": "Read video files", "ocr": "Read text in the picture",
          "speech": "Listen (AWS)", "vision": "Look at the food (AWS)"}


def capability_line(name: str) -> tuple[str, str]:
    """What this branch can do, preferring what it actually did.

    A configured bucket is not a bucket you are allowed to write to, and a
    model id in a file proves nothing about whether the account may call it.
    Until something has been run, these say "set up" rather than a tick -
    the tick is reserved for a branch that has actually worked here.
    """
    capability = caps[name]
    run = st.session_state.get("run")
    branch = BRANCH_FOR.get(name)
    if run is not None and branch in run.branches:
        state = run.branches[branch]
        marks = {"ok": ("✓", ""), "empty": ("·", "ran, found nothing"),
                 "skipped": ("—", state.reason),
                 "unavailable": ("—", state.reason),
                 "failed": ("✗", state.reason),
                 "partial": ("·", state.reason)}
        mark, note = marks.get(state.state, ("·", state.reason))
        return mark, note
    if not capability.available:
        return "—", capability.reason
    if name in ("speech", "vision"):
        return "·", "set up, but not tried yet"
    return "✓", capability.reason


with st.sidebar:
    st.subheader("What this machine can do")
    for name in ("ffmpeg", "ocr", "speech", "vision"):
        mark, note = capability_line(name)
        st.markdown(f"{mark} {LABELS[name]}")
        if note:
            st.caption(esc(note)[:150])
    st.divider()
    st.caption(
        "The first two need nothing but this laptop. A clip whose "
        "instructions are written on screen works with no account at all."
    )
    if st.button("Load the example recipe"):
        st.session_state["example"] = mock.recipe()
        st.session_state.pop("run", None)

uploaded = st.file_uploader(
    "A recording of someone cooking",
    type=["mp4", "mov", "m4v", "mkv"],
)

if uploaded:
    st.caption(
        "**Read it locally** keeps the file on this machine: nothing is "
        "uploaded, no account is used and nothing is billed."
    )
    left, right = st.columns(2)
    local = left.button("Read it locally", type="primary")
    cloud_ready = bool(caps["speech"] or caps["vision"])
    cloud = right.button(
        "Read it, and use AWS too", disabled=not cloud_ready,
        help=None if cloud_ready else
        "Not configured yet — run `aws configure`, then `python scripts/setup_aws.py`",
    )

    if local or cloud:
        suffix = Path(uploaded.name).suffix
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
            handle.write(uploaded.getbuffer())
            video_path = Path(handle.name)

        st.session_state.pop("example", None)
        st.session_state.pop("answered", None)
        status = st.status("Working through it", expanded=True)
        try:
            result = pipeline.preview(
                video_path, on_progress=status.write, allow_cloud=bool(cloud))
            status.update(label="Done", state="complete", expanded=False)
            st.session_state["run"] = result
        except pipeline.InputRejected as refused:
            status.update(label="Not this file", state="error")
            st.warning(esc(refused))
        except Exception as broke:  # never a raw traceback on the page
            status.update(label="That did not work", state="error")
            st.error(f"{type(broke).__name__}: {esc(broke)}")

if "run" in st.session_state:
    st.divider()
    render(st.session_state["run"])
elif "example" in st.session_state:
    st.divider()
    st.info("**Example recipe.** Made up, for showing the layout. "
            "It is not from any video.")
    example = st.session_state["example"]
    st.header(esc(example.title))
    for item in example.ingredients:
        st.markdown(f"**{esc(item.amount or '—')}** {esc(item.name)} "
                    f'<span class="pill nothing">{esc(item.confidence)}</span>',
                    unsafe_allow_html=True)
