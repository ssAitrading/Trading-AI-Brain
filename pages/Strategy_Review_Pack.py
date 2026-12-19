"""Download a compact evidence pack for assistant-led strategy review."""
import streamlit as st
import wave

from lesson_database import get_all_lessons, get_lesson_evidence
from strategy_review_export import build_strategy_review_pack


st.set_page_config(page_title="Strategy Review Pack", page_icon="🧾", layout="wide")
st.title("🧾 Strategy Verification — Evidence Pack")
st.write(
    "Prepare a small ZIP containing original audio clips around pending candidates, "
    "their timestamped transcript context, and linked chart frames. "
    "This export does not approve or verify any rule."
)

eligible_lessons = []
for lesson_id, lesson_name, created_at in get_all_lessons():
    evidence = get_lesson_evidence(lesson_id)
    if not isinstance(evidence, dict):
        continue
    info = evidence.get("video_info", {})
    if (
        isinstance(info, dict)
        and info.get("market_type") == "binary_options_live"
        and info.get("market_type_explicitly_confirmed") is True
    ):
        eligible_lessons.append((lesson_id, lesson_name, created_at, info))

if not eligible_lessons:
    st.warning(
        "No explicitly confirmed Live Binary Options lesson is available. "
        "OTC and unknown-market lessons are intentionally excluded."
    )
    st.stop()

labels = {
    item[0]: f"Lesson #{item[0]} — {item[1]} ({item[2]})"
    for item in eligible_lessons
}
latest_id = eligible_lessons[0][0]
selected_id = st.selectbox(
    "Select the 42-minute teacher lesson",
    options=[item[0] for item in eligible_lessons],
    index=0,
    format_func=lambda lesson_id: labels[lesson_id],
)
selected = next(item for item in eligible_lessons if item[0] == selected_id)
info = selected[3]
artifacts = info.get("lesson_artifacts", {})
st.caption(
    f"Market: Live Binary Options · Transcript status: "
    f"{info.get('transcription_review_status', 'unknown')} · "
    f"Duration: {info.get('duration', 'unknown')} seconds"
)
st.info(
    "The ZIP uses short audio excerpts rather than the full 42-minute audio, "
    "to keep the upload small. It includes only chart frames linked to the pending candidates."
)

if st.button("Prepare compact review ZIP", type="primary"):
    try:
        with st.spinner("Collecting original audio clips, transcript context, and chart frames..."):
            pack_bytes, summary = build_strategy_review_pack(selected_id)
        st.session_state["strategy_review_pack_bytes"] = pack_bytes
        st.session_state["strategy_review_pack_lesson_id"] = selected_id
        st.session_state["strategy_review_pack_summary"] = summary
        st.success("Review pack is ready.")
    except (OSError, ValueError, KeyError, TypeError, wave.Error) as error:
        st.error(f"Could not prepare the review pack: {error}")

if (
    st.session_state.get("strategy_review_pack_lesson_id") == selected_id
    and st.session_state.get("strategy_review_pack_bytes")
):
    summary = st.session_state.get("strategy_review_pack_summary", {})
    st.write(
        f"Candidates: {summary.get('candidate_count', 0)} · "
        f"Audio clips: {summary.get('audio_clip_count', 0)} · "
        f"Chart frames: {summary.get('frame_count', 0)} · "
        f"ZIP size: {summary.get('size_bytes', 0) / (1024 * 1024):.1f} MB"
    )
    st.download_button(
        "Download Strategy Review ZIP",
        data=st.session_state["strategy_review_pack_bytes"],
        file_name=f"strategy_review_lesson_{selected_id}.zip",
        mime="application/zip",
    )
