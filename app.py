import os
import tempfile
import uuid

import streamlit as st

from lesson_upload_workflow import process_uploaded_lesson
from lesson_database import get_signal_ready_strategies
from market_data import get_market_status
from platform_providers import SUPPORTED_PLATFORMS, load_selected_platform_provider
from signal_evaluator import load_signal_evaluator
from video_processor import list_audio_tracks


@st.cache_data(show_spinner=False)
def _inspect_audio_tracks(file_bytes, suffix):
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary:
            temporary.write(file_bytes)
            temporary_path = temporary.name
        return list_audio_tracks(temporary_path)
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.unlink(temporary_path)


st.set_page_config(
    page_title="Trading AI Brain",
    page_icon="🧠"
)

st.title("🧠 Trading AI Brain")
st.subheader("Teacher Lesson Video Upload")
st.caption("Live Binary Options only. OTC is not supported.")

st.subheader("Select Trading Platform")
selected_platform = st.selectbox(
    "Today's platform",
    options=SUPPORTED_PLATFORMS,
    help="Only the selected platform's live feed will be used in this session.",
)
live_provider, provider_message = load_selected_platform_provider(selected_platform)
signal_evaluator, evaluator_message = load_signal_evaluator()
market_status = get_market_status(provider=live_provider)
if market_status.get("market_open") is True:
    st.success("Live Binary Options market is open.")
elif market_status.get("status") == "closed":
    st.info("The selected live Binary Options instrument is closed. No signals will be generated.")
else:
    st.warning("Live market status is unavailable. " + provider_message)

try:
    signal_ready_strategies = get_signal_ready_strategies()
    st.caption(f"Signal-ready teacher strategies: {len(signal_ready_strategies)}")
except Exception:
    signal_ready_strategies = []
    st.warning("Approved strategy readiness could not be checked. Signal generation remains disabled.")

st.caption("Selected platform: " + selected_platform)
st.caption("Live feed: " + provider_message)
st.caption("Strategy evaluator: " + evaluator_message)
st.info("Signal generation remains locked until the live feed, approved teacher strategy, evaluator, and complete timed-session workflow are all validated. The bot never places orders.")

st.subheader("Generate Signal")
analysis_minutes = st.selectbox(
    "Analysis duration",
    options=[5, 10, 15],
    format_func=lambda minutes: f"{minutes} minutes",
    help="The bot will observe fresh live-market data for the full selected window before evaluating a signal.",
)
st.button(
    "Generate Signal",
    disabled=True,
    help="Enabled after a trusted live quote provider and tested evaluator using approved teacher rules are configured.",
)
st.caption(
    f"Selected analysis window: {analysis_minutes} minutes. "
    "Signal generation is locked pending end-to-end validation of the live feed, "
    "approved-rule evaluator, and timed-session workflow. No simulated signals are shown."
)

st.write(
    "Upload your teacher's trading lesson video. "
    "Choose the correct Urdu or English audio track before processing."
)

uploaded_file = st.file_uploader(
    "Choose a lesson video",
    type=["mp4", "mov", "avi", "mkv"]
)

lesson_name = st.text_input(
    "Lesson Name",
    value="Trading Lesson"
)

if uploaded_file is not None:
    st.video(uploaded_file)
    suffix = os.path.splitext(uploaded_file.name)[1].lower() or ".mp4"
    try:
        tracks = _inspect_audio_tracks(uploaded_file.getvalue(), suffix)
    except Exception as error:
        tracks = []
        st.error(f"Could not inspect the video's audio tracks: {error}")

    if tracks:
        labels = [track["label"] for track in tracks]
        selected_label = st.selectbox("Audio track", labels)
        selected_audio_track_index = labels.index(selected_label)
    else:
        selected_audio_track_index = None
        st.error("No selectable audio stream was found. Processing is disabled.")

    if st.button("Process Lesson Video", disabled=selected_audio_track_index is None):
        os.makedirs("uploaded_videos", exist_ok=True)
        original_name = os.path.basename(uploaded_file.name)
        extension = os.path.splitext(original_name)[1].lower()
        allowed_extensions = {".mp4", ".mov", ".avi", ".mkv"}

        if extension not in allowed_extensions:
            st.error("Unsupported video file type.")
        else:
            unique_name = f"{uuid.uuid4().hex}{extension}"
            video_path = os.path.join("uploaded_videos", unique_name)
            try:
                with open(video_path, "xb") as file:
                    file.write(uploaded_file.getbuffer())
                with st.spinner("Running resumable video learning: transcription, chart evidence, strategy clips, analysis and provisional saving..."):
                    success, message, job_id = process_uploaded_lesson(
                        video_path, lesson_name, "binary_options_live",
                        audio_track_index=selected_audio_track_index
                    )
                if success:
                    st.success(message)
                else:
                    st.error(message)
                if job_id:
                    st.caption(f"Resumable processing Job ID: {job_id}")
            except Exception as error:
                st.error(f"Could not process uploaded lesson: {error}")
