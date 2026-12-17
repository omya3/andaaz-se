"""Andaaz Se - Streamlit front end.

Judging criterion 3 is design and usability, so this is not an afterthought.
The one idea the UI has to land: you can always tell what dadi actually said
apart from what we worked out on her behalf.
"""
import json
import tempfile
from pathlib import Path

import streamlit as st

from andaaz import config, pipeline
from andaaz.fixtures import mock
from andaaz.models import Recipe

st.set_page_config(page_title="Andaaz Se", page_icon="🥘", layout="centered")

st.markdown("""
<style>
  .block-container {max-width: 820px; padding-top: 2.5rem;}
  h1 {letter-spacing: -0.02em;}
  .tagline {color:#6b7280; font-size:1.05rem; margin-top:-0.6rem;}
  .pill {display:inline-block; padding:2px 10px; border-radius:999px;
         font-size:0.72rem; font-weight:600; letter-spacing:0.03em;}
  .stated   {background:#dcfce7; color:#166534;}
  .estimated{background:#fef3c7; color:#92400e;}
  .unknown  {background:#f3f4f6; color:#4b5563;}
  .said {color:#6b7280; font-style:italic;}
  .note {color:#92400e; font-size:0.85rem;}
  /* Explicit text colour: this block has a fixed light background, so it
     must not inherit a light font colour from a dark theme. */
  .cue  {background:#eff6ff; border-left:3px solid #3b82f6; color:#1e3a8a;
         padding:0.6rem 0.9rem; border-radius:0 6px 6px 0; margin:0.5rem 0;}
  .cue b {color:#1e3a8a;}
  .step-t {color:#9ca3af; font-size:0.8rem; font-variant-numeric:tabular-nums;}
</style>
""", unsafe_allow_html=True)

st.title("Andaaz Se")
st.markdown(
    '<p class="tagline">Your grandmother never wrote the recipe down. '
    'She measured by andaaz, and she pointed at the pan. '
    'This keeps both.</p>',
    unsafe_allow_html=True,
)
st.divider()


def render(recipe: Recipe) -> None:
    st.header(recipe.title)
    meta = []
    if recipe.serves:
        meta.append(recipe.serves)
    if recipe.transcript_language_mix:
        meta.append(recipe.transcript_language_mix)
    if meta:
        st.caption(" · ".join(meta))

    if recipe.vague_count:
        st.info(
            f"**{recipe.vague_count} of {len(recipe.ingredients)} quantities "
            f"were never stated.** She cooked by andaaz. We've put ranges where "
            f"we can and marked every one, rather than guessing a number and "
            f"presenting it as hers."
        )

    st.subheader("Ingredients")
    for ing in recipe.ingredients:
        amount = ing.amount or "not specified"
        st.markdown(
            f'**{amount}** — {ing.name}  '
            f'<span class="pill {ing.confidence}">{ing.confidence}</span>',
            unsafe_allow_html=True,
        )
        if ing.said:
            st.markdown(f'<span class="said">she said: "{ing.said}"</span>',
                        unsafe_allow_html=True)
        if ing.note and ing.confidence != "stated":
            st.markdown(f'<span class="note">{ing.note}</span>',
                        unsafe_allow_html=True)
        st.write("")

    st.subheader("Method")
    if recipe.checkpoint_count:
        st.caption(
            f"{recipe.checkpoint_count} moments where she showed instead of told. "
            f"We pulled those frames out of the video."
        )

    for step in recipe.steps:
        mins, secs = divmod(int(step.t_seconds), 60)
        st.markdown(
            f'**{step.number}.** {step.instruction} '
            f'<span class="step-t">{mins}:{secs:02d}</span>',
            unsafe_allow_html=True,
        )
        for cp in step.checkpoints:
            st.markdown(
                f'<div class="cue">She said <b>"{cp.cue}"</b><br>'
                f'Look for: {cp.look_for}</div>',
                unsafe_allow_html=True,
            )
            if cp.image_path and Path(cp.image_path).exists():
                m, s = divmod(int(cp.t_seconds), 60)
                st.image(cp.image_path,
                         caption=f"What she was pointing at, at {m}:{s:02d}")
        st.write("")

    st.download_button(
        "Download recipe as JSON",
        json.dumps(recipe.to_dict(), indent=2, ensure_ascii=False),
        file_name=f"{recipe.title.lower().replace(' ', '-')}.json",
        mime="application/json",
    )


with st.sidebar:
    st.subheader("Demo mode")
    st.caption(
        "Loads a canned recipe so the interface can be worked on without "
        "AWS credentials or a long transcription wait."
    )
    if st.button("Load demo recipe"):
        st.session_state["recipe"] = mock.recipe()

_gaps = config.missing()
if _gaps:
    st.warning(
        f"**AWS isn't configured yet** — missing `{'`, `'.join(_gaps)}`. "
        "Uploads will fail until it is. Run `aws configure`, then "
        "`python scripts/setup_aws.py`.\n\n"
        "Demo mode in the sidebar works without any of this."
    )

uploaded = st.file_uploader(
    "Upload a recording of someone cooking and talking",
    type=["mp4", "mov", "m4v", "mkv"],
    disabled=bool(_gaps),
)

if uploaded and st.button("Make the recipe", type="primary"):
    suffix = Path(uploaded.name).suffix
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(uploaded.getbuffer())
        video_path = Path(tmp.name)

    status = st.status("Working through the video", expanded=True)
    try:
        recipe = pipeline.run(video_path,
                              on_progress=lambda m: status.write(m))
        status.update(label="Recipe ready", state="complete", expanded=False)
        st.session_state["recipe"] = recipe
    except Exception as exc:
        status.update(label="Something broke", state="error")
        st.error(f"{type(exc).__name__}: {exc}")

if "recipe" in st.session_state:
    st.divider()
    render(st.session_state["recipe"])
