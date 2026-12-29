import json
import math
import os
import tempfile
import uuid

import streamlit as st
from video_processor import list_audio_tracks
from market_data import get_market_status
from platform_providers import SUPPORTED_PLATFORMS, load_selected_platform_provider
from signal_evaluator import load_signal_evaluator
from lesson_database import get_signal_ready_strategies
from signal_workflow import generate_ready_signals
from twelve_data_reference import ReferenceFeedUnavailable, fetch_reference_candles

from lesson_job_runner import process_lesson_resumable
from processing_jobs import get_job, initialize_job_store, list_recoverable_jobs
from lesson_processor import restore_lesson_artifacts
from strategy_relationships import build_relationship_candidate
from learner_pipeline import build_approved_learning_dataset
def _is_valid_nonnegative_timestamp(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value) and value >= 0
    except (OverflowError, TypeError, ValueError):
        return False


from lesson_database import (
    approve_review_candidate,
    approve_saved_trading_rule,
    approve_strategy_record,
    approve_strategy_for_signals,
    revoke_strategy_signal_approval,
    approve_strategy_relationship,
    get_pending_rule_candidates,
    get_candidate_review_history,
    get_pending_strategy_relationships,
    get_all_lessons,
    get_lesson_evidence,
    get_approved_strategy_knowledge,
    get_strategy_records,
    get_trading_rules_with_evidence,
    initialize_database,
    reject_review_candidate,
    reject_strategy_record,
    reject_strategy_relationship,
    save_strategy_relationship,
    save_manual_strategy_observation,
    set_transcription_review_status,
)


st.set_page_config(
    page_title="Trading AI Brain",
    page_icon="📈",
    layout="wide"
)

initialize_database()

@st.cache_data(show_spinner=False)
def _inspect_uploaded_audio_tracks(file_bytes, suffix):
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary:
            temporary.write(file_bytes)
            temporary_path = temporary.name
        return list_audio_tracks(temporary_path)
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.unlink(temporary_path)

st.title("📈 TRADING AI BRAIN")
st.success("System Started Successfully!")
st.write("Version: 0.2")

st.header("🌐 Trading Platform")
selected_platform = st.selectbox(
    "Today's platform",
    options=SUPPORTED_PLATFORMS,
    help="Only the platform selected here is queried during this session.",
)
live_provider, provider_message = load_selected_platform_provider(selected_platform)
signal_evaluator, evaluator_message = load_signal_evaluator()
market_status = get_market_status(provider=live_provider)
if market_status.get("market_open") is True:
    st.success("Selected live Binary Options instrument is open.")
elif market_status.get("status") == "closed":
    st.info("The selected live instrument is closed. No signals will be generated.")
else:
    st.warning("Live market status is unavailable. " + provider_message)

try:
    signal_ready_strategies = get_signal_ready_strategies()
    st.caption(f"Signal-ready, evidence-approved strategies: {len(signal_ready_strategies)}")
except Exception:
    signal_ready_strategies = []
    st.warning("Approved strategy readiness could not be checked. Signal generation remains disabled.")

st.caption("Selected platform: " + selected_platform)
st.caption("Live feed: " + provider_message)
st.caption("Strategy evaluator: " + evaluator_message)

with st.expander("🌍 Independent Forex Reference Feed (Twelve Data)"):
    st.caption(
        "Optional reference prices only — NOT a Quotex feed, NOT proof that a "
        "Quotex instrument is open, and NEVER used to generate Binary Options signals."
    )
    reference_symbol = st.text_input(
        "Forex reference pair",
        value="EUR/USD",
        key="twelve_data_reference_symbol",
    )
    reference_interval = st.selectbox(
        "Reference candle interval",
        options=["1min", "5min", "15min"],
        key="twelve_data_reference_interval",
    )
    if st.button("Fetch independent reference candles", key="fetch_twelve_data_reference"):
        if not os.environ.get("TWELVE_DATA_API_KEY", "").strip():
            st.warning(
                "Twelve Data is not configured. Add TWELVE_DATA_API_KEY as a private "
                "Codespaces secret/environment variable; never paste the key into chat or source code."
            )
        else:
            try:
                reference_data = fetch_reference_candles(
                    symbol=reference_symbol,
                    interval=reference_interval,
                    outputsize=20,
                )
                st.metric(
                    "Latest independent reference close",
                    reference_data["latest_close"],
                )
                st.caption(
                    f"{reference_data['source']} · {reference_data['symbol']} · "
                    f"{reference_data['interval']} · "
                    f"{reference_data['latest_timestamp'].isoformat()}"
                )
                st.dataframe(reference_data["candles"], use_container_width=True)
                st.info(
                    "Reference feed received. This does not verify Quotex prices, "
                    "binary-option availability, platform open status, or OTC status. "
                    "Signal generation remains disabled."
                )
            except ReferenceFeedUnavailable as reference_error:
                st.warning("Independent reference feed unavailable: " + str(reference_error))

st.header("📡 Generate Signal")
analysis_minutes = st.selectbox(
    "Analysis duration",
    options=[5, 10, 15],
    format_func=lambda minutes: f"{minutes} minutes",
)
signal_generation_locked = (
    not callable(live_provider)
    or not callable(signal_evaluator)
    or market_status.get("market_open") is not True
    or not signal_ready_strategies
)
if st.button(
    "Generate Signal",
    disabled=signal_generation_locked,
    help="Enabled only when a verified live non-OTC Binary Options feed, tested evaluator, and separately approved strategy are available. The full selected analysis window must complete.",
):
    with st.spinner(f"Observing fresh live quotes for the full {analysis_minutes}-minute window..."):
        signal_results = generate_ready_signals(
            live_provider,
            signal_evaluator,
            signal_ready_strategies,
            analysis_minutes=analysis_minutes,
        )
    valid_signals = [
        item for item in signal_results if item.get("status") == "SIGNAL"
    ]
    if valid_signals:
        for item in valid_signals:
            st.success(
                f"{item['direction']} — {item['platform']} — {item['instrument']} — "
                f"entry {item['entry_price']} — expiry {item['expiry_seconds']} sec"
            )
            st.caption(item.get("reason", "Evidence-approved strategy conditions matched."))
    else:
        reason = next(
            (item.get("reason") for item in signal_results if item.get("reason")),
            "No approved strategy matched the current market.",
        )
        st.info("NO_SIGNAL — " + reason)
st.caption(
    f"Selected analysis duration: {analysis_minutes} minutes. "
    "No simulated signals are generated. The bot never places orders."
)

st.divider()

st.header("🎥 Teacher Lesson Upload")

lesson_name = st.text_input(
    "Lesson Name",
    "Trading Lesson"
)

processing_job_id = st.text_input(
    "Existing Processing Job ID (leave blank for a new lesson)",
    "",
    help="If processing was interrupted, paste the Job ID shown in the previous error message to resume."
).strip() or None

market_type_label = st.selectbox(
    "Teacher Video Source Market",
    ["Live Binary Options (OTC excluded)", "Live Forex (review-only; OTC excluded)"],
    index=0,
    help="This is a Binary Options signal system. Select Live Binary Options for lessons intended to teach its strategies. Forex-source lessons are quarantined for human review only and cannot become Binary Options rules or signals."
)
lesson_market_type = (
    "forex" if market_type_label.startswith("Live Forex")
    else "binary_options_live"
)

uploaded_file = st.file_uploader(
    "Upload Teacher Lesson Video",
    type=["mp4", "mov", "mkv", "avi"]
)

if uploaded_file is not None:
    st.video(uploaded_file)
    uploaded_extension = os.path.splitext(uploaded_file.name)[1].lower() or ".mp4"
    try:
        audio_tracks = _inspect_uploaded_audio_tracks(uploaded_file.getvalue(), uploaded_extension)
    except Exception as error:
        audio_tracks = []
        st.error(f"Could not inspect the video's audio tracks: {error}")
    if audio_tracks:
        audio_track_labels = [track["label"] for track in audio_tracks]
        selected_audio_label = st.selectbox("Audio track — choose Urdu or English before processing", audio_track_labels)
        selected_audio_track_index = audio_track_labels.index(selected_audio_label)
    else:
        selected_audio_track_index = None
        st.error("No selectable audio track was found. Lesson processing is disabled.")

    if st.button("Process Lesson Video", disabled=selected_audio_track_index is None):
        os.makedirs("uploaded_lessons", exist_ok=True)

        original_name = os.path.basename(uploaded_file.name)
        extension = os.path.splitext(original_name)[1].lower()
        allowed_extensions = {".mp4", ".mov", ".mkv", ".avi"}

        if extension not in allowed_extensions:
            st.error("Unsupported video file type.")
        else:
            unique_name = f"{uuid.uuid4().hex}{extension}"
            video_path = os.path.join("uploaded_lessons", unique_name)

            try:
                with open(video_path, "xb") as file:
                    file.write(uploaded_file.getbuffer())

                with st.spinner("AI is learning from the lesson..."):
                    success, message, active_job_id = process_lesson_resumable(
                        video_path, lesson_name, lesson_market_type, processing_job_id,
                        audio_track_index=selected_audio_track_index
                    )

                if success:
                    st.success(message)
                else:
                    st.error(message)
            except Exception as error:
                st.error(f"Could not process uploaded lesson: {error}")

st.divider()
st.divider()
st.header("♻️ Processing Jobs & Recovery")
st.caption(
    "Check the saved progress of interrupted lessons. To resume, copy the Job ID "
    "into the upload section above and select the exact same original video again."
)
try:
    initialize_job_store()
    if processing_job_id:
        try:
            selected_job = get_job(processing_job_id)
        except ValueError:
            selected_job = None
        if selected_job is None:
            st.warning("The entered Processing Job ID is invalid or was not found.")
        else:
            selected_stages = selected_job.get("stages", [])
            completed_count = sum(
                1 for stage in selected_stages if stage.get("status") == "completed"
            )
            total_count = len(selected_stages)
            progress_fraction = (
                completed_count / total_count if total_count else 0.0
            )
            st.write(
                f"Selected job: {selected_job['status']} — "
                f"{selected_job.get('current_stage') or 'no active stage'}"
            )
            st.progress(progress_fraction)
            st.caption(f"Completed stages: {completed_count} / {total_count}")
            if selected_job.get("error"):
                st.warning(selected_job["error"])
            for stage in selected_stages:
                st.write(
                    f"{stage['stage_order'] + 1}. {stage['stage_name']}: "
                    f"{stage['status']} (attempts: {stage['attempts']})"
                )

    recoverable_jobs = list_recoverable_jobs()
    if not recoverable_jobs:
        st.info("There are no interrupted or pending lesson jobs.")
    else:
        for job in recoverable_jobs:
            with st.expander(
                f"{job['lesson_name']} — {job['status']} — {job.get('current_stage') or 'waiting'}"
            ):
                st.code(job["job_id"])
                completed = job.get("completed_stages", [])
                st.write(
                    f"Completed stages: {len(completed)} / "
                    f"{len(job.get('stages', []))}"
                )
                if completed:
                    st.caption("Completed: " + ", ".join(completed))
                for stage in job.get("stages", []):
                    st.write(
                        f"{stage['stage_order'] + 1}. {stage['stage_name']}: "
                        f"{stage['status']} (attempts: {stage['attempts']})"
                    )
                if job.get("error"):
                    st.warning(job["error"])
                st.caption(
                    "Resume requires the identical source video; completed checkpoints "
                    "are retained and incomplete stages are retried."
                )
except Exception as error:
    st.warning(f"Could not load processing job status: {error}")

st.header("🎧 Transcript Quality Review")
st.caption(
    "A successful video-processing run confirms pipeline integrity, not transcript accuracy. "
    "Machine-generated transcripts must be checked against the original audio before their "
    "wording is used as strategy evidence."
)

transcript_lessons = get_all_lessons()
if not transcript_lessons:
    st.info("No saved lesson transcripts are available yet.")
else:
    transcript_lesson_labels = {
        lesson[0]: f"Lesson #{lesson[0]} — {lesson[1]}"
        for lesson in transcript_lessons
    }
    selected_transcript_lesson = st.selectbox(
        "Select lesson transcript to review",
        list(transcript_lesson_labels),
        format_func=lambda lesson_id: transcript_lesson_labels[lesson_id],
        key="transcript_quality_lesson_id"
    )
    transcript_evidence = get_lesson_evidence(selected_transcript_lesson)
    if transcript_evidence:
        transcript_metadata = transcript_evidence.get("video_info", {})
        review_status = (
            transcript_metadata.get("transcription_review_status", "review_status_unknown")
            if isinstance(transcript_metadata, dict)
            else "review_status_unknown"
        )
        if review_status == "reviewed_against_audio":
            st.success("Transcript explicitly checked against the original audio.")
        else:
            st.warning(
                "Transcript not yet confirmed against the original audio. "
                "Do not treat it as verified strategy evidence."
            )

        artifact_info = (
            transcript_metadata.get("lesson_artifacts", {})
            if isinstance(transcript_metadata, dict)
            else {}
        )
        audio_path = (
            artifact_info.get("audio_path")
            if isinstance(artifact_info, dict)
            else None
        )
        audio_available = (
            isinstance(audio_path, str) and bool(audio_path)
            and os.path.isfile(audio_path)
        )
        if audio_available:
            st.caption("Listen to the original extracted lesson audio before confirming.")
            st.audio(audio_path)
        else:
            st.warning("Original extracted audio is not available at its saved path.")

        artifact_directory = (
            artifact_info.get("artifact_directory")
            if isinstance(artifact_info, dict)
            else None
        )
        if isinstance(artifact_directory, str) and artifact_directory:
            artifact_root = os.path.abspath(artifact_directory)
            allowed_root = os.path.abspath("lesson_output")
            if os.path.commonpath([artifact_root, allowed_root]) == allowed_root:
                with st.expander("Video processing coverage and evidence alignment"):
                    for report_name, title in (
                        ("frame_coverage.json", "Chart-frame sampling"),
                        ("evidence_alignment.json", "Speech/frame timestamp links"),
                    ):
                        report_path = os.path.join(artifact_root, report_name)
                        if not os.path.isfile(report_path):
                            st.info(f"{title}: report not available for this lesson.")
                            continue
                        try:
                            with open(report_path, "r", encoding="utf-8") as report_file:
                                report = json.load(report_file)
                            if not isinstance(report, dict):
                                raise ValueError("Report must contain a JSON object.")
                        except (OSError, json.JSONDecodeError, ValueError):
                            st.warning(f"{title}: report is unreadable.")
                            continue

                        st.markdown(f"**{title}**")
                        if report_name == "frame_coverage.json":
                            st.write(
                                f"Status: {report.get('status', 'unknown')} | "
                                f"Frames saved: {report.get('actual_sample_count', 'unknown')} | "
                                f"Sampling interval: {report.get('sampling_interval_seconds', 'unknown')} sec | "
                                f"Maximum gap: {report.get('max_sample_gap_seconds', 'unknown')} sec"
                            )
                            st.caption(report.get(
                                "limitations",
                                "Fixed-interval sampling may miss brief chart events."
                            ))
                        else:
                            st.write(
                                f"Speech segments: {report.get('segments_total', 0)} | "
                                f"With frames: {report.get('segments_with_frames', 0)} | "
                                f"Without frames: {report.get('segments_without_frames', 0)}"
                            )
                            st.write(
                                f"Within speech interval: {report.get('within_segment', 0)} | "
                                f"Nearest-frame fallback: {report.get('nearest_fallback', 0)} | "
                                f"Maximum fallback offset: {report.get('fallback_max_abs_offset_seconds', 'unknown')} sec"
                            )
                            st.caption(report.get(
                                "interpretation",
                                "Timestamp proximity does not prove semantic chart relevance."
                            ))

        transcript_segments = transcript_evidence.get("transcript", [])
        st.caption(f"Saved transcript segments: {len(transcript_segments)}")
        with st.expander("View timestamped machine transcript"):
            for segment in transcript_segments:
                if not isinstance(segment, dict):
                    continue
                start = segment.get("start", 0)
                end = segment.get("end", start)
                st.write(
                    f"[{start}s–{end}s] {segment.get('text', '')}"
                )

        if review_status != "reviewed_against_audio":
            audio_checked = st.checkbox(
                "I listened to the original audio and confirmed this transcript is accurate.",
                key=f"audio_checked_{selected_transcript_lesson}",
                disabled=not audio_available,
            )
            if st.button(
                "Confirm transcript after audio review",
                key=f"confirm_transcript_{selected_transcript_lesson}",
                disabled=not audio_checked or not audio_available,
            ):
                if set_transcription_review_status(
                    selected_transcript_lesson, True
                ):
                    st.success("Transcript review status updated.")
                    st.rerun()
                else:
                    st.error("Could not update transcript review status.")

st.divider()
st.header("📝 Manual Strategy Observation")
st.caption(
    "This path does not depend on Whisper. Enter an observation only after checking "
    "the teacher's original lesson; it remains separate from verified trading rules."
)

manual_lessons = get_all_lessons()
if not manual_lessons:
    st.info("Process or add a lesson before recording a manual observation.")
else:
    manual_lesson_labels = {
        lesson[0]: f"Lesson #{lesson[0]} — {lesson[1]}"
        for lesson in manual_lessons
    }
    manual_lesson_id = st.selectbox(
        "Source lesson",
        list(manual_lesson_labels),
        format_func=lambda lesson_id: manual_lesson_labels[lesson_id],
        key="manual_observation_lesson_id",
    )

    st.subheader("Recover missing source audio / chart frames")
    st.caption(
        "This recovery only extracts audio and chart frames for the selected existing lesson. "
        "It does not rerun transcription, alter saved transcript text, or create trading rules."
    )
    recovery_video_options = []
    for media_folder in ("uploaded_videos", "uploaded_lessons", "test_videos"):
        if os.path.isdir(media_folder):
            for root, _, filenames in os.walk(media_folder):
                for filename in filenames:
                    if os.path.splitext(filename)[1].lower() in {".mp4", ".mov", ".mkv", ".avi"}:
                        full_path = os.path.join(root, filename)
                        recovery_video_options.append(full_path)
    recovery_video_options = sorted(set(recovery_video_options))
    if recovery_video_options:
        selected_recovery_video = st.selectbox(
            "Choose the original video file for this lesson",
            recovery_video_options,
            format_func=lambda path: os.path.relpath(path, "."),
            key=f"recovery_video_{manual_lesson_id}",
        )
        recovery_confirmed = st.checkbox(
            f"I confirm this video is the original source for {manual_lesson_labels[manual_lesson_id]}.",
            key=f"recovery_confirm_{manual_lesson_id}",
        )
        if st.button(
            "Restore audio and chart frames for this lesson",
            disabled=not recovery_confirmed,
            key=f"restore_artifacts_{manual_lesson_id}",
        ):
            with st.spinner("Recovering source audio and chart frames without retranscribing..."):
                recovered, recovery_message = restore_lesson_artifacts(
                    manual_lesson_id, selected_recovery_video
                )
            if recovered:
                st.success(recovery_message)
                st.rerun()
            else:
                st.error(recovery_message)
    else:
        st.warning("No existing source video files were found in the lesson video folders.")
    manual_source_evidence = get_lesson_evidence(manual_lesson_id)
    manual_source_metadata = (
        manual_source_evidence.get("video_info", {})
        if isinstance(manual_source_evidence, dict)
        else {}
    )
    manual_artifacts = (
        manual_source_metadata.get("lesson_artifacts", {})
        if isinstance(manual_source_metadata, dict)
        else {}
    )
    manual_audio_path = (
        manual_artifacts.get("audio_path")
        if isinstance(manual_artifacts, dict)
        else None
    )
    if isinstance(manual_audio_path, str) and os.path.isfile(manual_audio_path):
        st.caption("Listen to this exact lesson before recording the observation.")
        st.audio(manual_audio_path)
    else:
        st.warning(
            "Saved extracted audio is unavailable. Check the original source video "
            "and enter the exact timestamps before confirming evidence."
        )

    manual_source_frames = (
        manual_source_evidence.get("frames", [])
        if isinstance(manual_source_evidence, dict)
        else []
    )
    usable_manual_frames = []
    if isinstance(manual_source_frames, list):
        for frame in manual_source_frames:
            if not isinstance(frame, dict):
                continue
            frame_path = frame.get("path")
            frame_time = frame.get("timestamp")
            if (
                isinstance(frame_path, str)
                and frame_path.strip()
                and os.path.isfile(frame_path)
                and _is_valid_nonnegative_timestamp(frame_time)
            ):
                usable_manual_frames.append((frame_time, frame_path))

    if usable_manual_frames:
        with st.expander("Review chart frames from this lesson", expanded=False):
            frame_labels = [
                f"{frame_time:.1f}s"
                for frame_time, _ in usable_manual_frames
            ]
            selected_frame_index = st.selectbox(
                "Chart frame timestamp",
                range(len(usable_manual_frames)),
                format_func=lambda index: frame_labels[index],
                key=f"manual_observation_frame_{manual_lesson_id}",
            )
            selected_frame_time, selected_frame_path = usable_manual_frames[
                selected_frame_index
            ]
            st.image(
                selected_frame_path,
                caption=f"Original lesson chart frame at {selected_frame_time:.1f}s",
            )
    else:
        st.caption("No saved chart frames are currently available for this lesson.")

    with st.form("manual_strategy_observation_form"):
        manual_observation = st.text_area(
            "Your structured observation of what the teacher explains",
            placeholder="Example: In an established downtrend, the teacher compares the current candle's low and high with the previous candle...",
        )
        manual_excerpt = st.text_area(
            "Source wording / short context checked against the original video",
            placeholder="Enter the teacher's actual words or a concise checked excerpt.",
        )
        manual_start = st.text_input("Source start time in seconds")
        manual_end = st.text_input("Source end time in seconds")
        manual_evidence_checked = st.checkbox(
            "I checked this observation, excerpt, and timestamps against the original video.",
        )
        manual_submit = st.form_submit_button("Save observation for Strategy Understanding")

    if manual_submit:
        try:
            if manual_evidence_checked and (
                not manual_start.strip() or not manual_end.strip()
            ):
                st.error(
                    "Checked evidence requires both start and end timestamps. "
                    "Use the timestamps from the selected lesson audio."
                )
            else:
                saved = save_manual_strategy_observation(
                    manual_lesson_id,
                    manual_observation,
                    manual_excerpt,
                    start=manual_start.strip() or None,
                    end=manual_end.strip() or None,
                    evidence_checked=manual_evidence_checked,
                )
                if not saved["saved"]:
                    st.warning("This observation already exists for the selected lesson.")
                elif saved["status"] == "approved":
                    st.success(
                        "Human-reviewed observation saved to Strategy Understanding. "
                        "This does not mark it as a verified/profitable trading rule."
                    )
                elif saved["status"] == "excluded":
                    st.warning("Saved as excluded because the source lesson is marked OTC.")
                else:
                    st.info("Saved as pending human review; Live Binary Options eligibility or source verification is incomplete.")
        except (TypeError, ValueError) as error:
            st.error(str(error))

st.divider()
st.header("🧾 Rule Review Queue")
st.caption(
    "Review candidates are not learned as verified rules until you approve them."
)

pending_candidates = get_pending_rule_candidates()

if not pending_candidates:
    st.info("No rule candidates are waiting for review.")
else:
    for candidate in pending_candidates:
        st.subheader(f"Candidate #{candidate['id']}")
        st.write(f"**Source lesson:** {candidate['lesson_name']}")
        st.write(candidate["rule_text"])
        transcript_reviewed = (
            candidate.get("transcription_review_status")
            == "reviewed_against_audio"
        )
        if not transcript_reviewed:
            st.warning(
                "Approval locked: this machine-transcribed lesson has not been "
                "explicitly checked against the original audio. Record a checked "
                "manual observation in Strategy Understanding instead."
            )

        evidence = candidate.get("evidence", {})
        occurrences = evidence.get("occurrences") or [evidence]
        displayed_candidate_frame_paths = set()

        for occurrence_index, occurrence in enumerate(occurrences, start=1):
            start = occurrence.get("start")
            end = occurrence.get("end")
            st.caption(
                f"Occurrence {occurrence_index}: "
                f"{start if start is not None else '?'}s – "
                f"{end if end is not None else '?'}s"
            )
            if occurrence.get("timestamp_precision") == "source_segment":
                st.caption(
                    "Timing is the full Whisper transcript segment, not an exact "
                    "sentence-level timestamp. Check the original audio before approval."
                )
            transcript_context = occurrence.get("transcript_context")
            if transcript_context and transcript_context.strip() != candidate["rule_text"].strip():
                st.caption("Original transcript segment:")
                st.write(transcript_context)

            diagnostics = occurrence.get("transcription_diagnostics", {})
            if diagnostics:
                diagnostic_parts = []
                if diagnostics.get("detected_language"):
                    diagnostic_parts.append(
                        f"Language: {diagnostics['detected_language']}"
                    )
                for field, label in (
                    ("language_probability", "Language probability"),
                    ("avg_logprob", "Average log probability"),
                    ("no_speech_prob", "No-speech probability"),
                    ("compression_ratio", "Compression ratio")
                ):
                    value = diagnostics.get(field)
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        diagnostic_parts.append(f"{label}: {value:.3f}")
                st.caption(
                    "ASR diagnostics (indicators only, not a guarantee of transcript accuracy): "
                    + " · ".join(diagnostic_parts)
                )

            related_frames = occurrence.get("related_frames", [])
            if not related_frames:
                st.caption("No chart frame was linked to this occurrence.")
            for frame in related_frames:
                frame_path = frame.get("path")
                frame_time = frame.get("timestamp", "?")
                match_type = frame.get("match_type", "unspecified")
                offset = frame.get("offset_from_segment_midpoint_seconds")
                frame_note = f"Chart frame at {frame_time}s · match: {match_type}"
                if offset is not None:
                    frame_note += f" · offset from segment midpoint: {offset}s"
                sample_reason = frame.get("sample_reason")
                if isinstance(sample_reason, str) and sample_reason.strip():
                    frame_note += f" · sampled: {sample_reason}"
                scene_score = frame.get("scene_change_score")
                if (
                    isinstance(scene_score, (int, float))
                    and not isinstance(scene_score, bool)
                    and math.isfinite(scene_score)
                ):
                    frame_note += f" · scene-change score: {scene_score:.2f}"
                st.caption(
                    "Time-based frame association only; it does not confirm that "
                    "the chart visually supports the spoken rule."
                )
                if isinstance(frame_path, str) and frame_path:
                    displayed_candidate_frame_paths.add(frame_path)
                    if os.path.isfile(frame_path):
                        st.image(frame_path, caption=frame_note)
                    else:
                        st.caption(f"{frame_note} · file unavailable: {frame_path}")

        top_level_frames = evidence.get("related_frames", [])
        if isinstance(top_level_frames, list):
            for frame in top_level_frames:
                if not isinstance(frame, dict):
                    continue
                frame_path = frame.get("path")
                if (
                    not isinstance(frame_path, str)
                    or not frame_path.strip()
                    or frame_path in displayed_candidate_frame_paths
                ):
                    continue
                displayed_candidate_frame_paths.add(frame_path)
                frame_note = (
                    f"Linked chart frame at {frame.get('timestamp', '?')}s"
                    " · top-level candidate evidence"
                )
                st.caption(
                    "Time-based frame association only; it does not confirm that "
                    "the chart visually supports the spoken rule."
                )
                if os.path.isfile(frame_path):
                    st.image(frame_path, caption=frame_note)
                else:
                    st.caption(f"{frame_note} · file unavailable: {frame_path}")

        candidate_frames = []
        seen_candidate_frame_paths = set()
        frame_sources = [top_level_frames] if isinstance(top_level_frames, list) else []
        frame_sources.extend(
            occurrence.get("related_frames", [])
            for occurrence in occurrences if isinstance(occurrence, dict)
        )
        for frame_list in frame_sources:
            if not isinstance(frame_list, list):
                continue
            for frame in frame_list:
                if not isinstance(frame, dict):
                    continue
                frame_path = frame.get("path")
                if (
                    isinstance(frame_path, str) and frame_path.strip()
                    and frame_path not in seen_candidate_frame_paths
                ):
                    seen_candidate_frame_paths.add(frame_path)
                    candidate_frames.append(frame)
        has_chart_frames = bool(candidate_frames)
        chart_frames_available = all(
            os.path.isfile(frame["path"]) for frame in candidate_frames
        )
        visual_evidence_reviewed = False
        if has_chart_frames:
            if not chart_frames_available:
                st.warning(
                    "Approval locked: one or more linked chart images are unavailable. "
                    "Restore the source lesson media before reviewing this candidate."
                )
            visual_evidence_reviewed = st.checkbox(
                "I checked every linked chart frame against this spoken rule.",
                key=f"visual_review_{candidate['id']}",
                disabled=not chart_frames_available
            )
        else:
            st.caption(
                "No linked chart frame is available for this candidate; approval "
                "will record that visual evidence was unavailable."
            )

        approve_col, reject_col = st.columns(2)
        with approve_col:
            if st.button(
                "Approve rule",
                key=f"approve_rule_{candidate['id']}",
                disabled=(
                    not transcript_reviewed
                    or (has_chart_frames and (
                        not chart_frames_available or not visual_evidence_reviewed
                    ))
                )
            ):
                if approve_review_candidate(
                    candidate["id"],
                    visual_evidence_reviewed=visual_evidence_reviewed
                ):
                    st.success("Rule approved and saved.")
                else:
                    st.warning("Rule was not approved; it may already exist.")
                st.rerun()
        with reject_col:
            if st.button("Reject rule", key=f"reject_rule_{candidate['id']}"):
                if reject_review_candidate(candidate["id"]):
                    st.info("Candidate rejected; it was not added to trading rules.")
                st.rerun()
        st.divider()


review_history = get_candidate_review_history()
with st.expander("🕘 Candidate Review History", expanded=False):
    if not review_history:
        st.caption("No review decisions have been recorded yet.")
    else:
        st.caption(
            "Decision snapshots preserve the candidate wording and evidence as they "
            "appeared when the decision was made."
        )
        for event in reversed(review_history[-20:]):
            st.markdown(
                f"**Candidate #{event['candidate_id']} · "
                f"{event['decision'].replace('_', ' ').title()}**"
            )
            st.write(event["rule_text"])
            st.caption(
                f"Lesson #{event['source_lesson_id']} · {event['created_at']}"
                + (
                    f" · Saved rule #{event['trading_rule_id']}"
                    if event["trading_rule_id"] is not None else ""
                )
            )
            attestation = event["evidence"].get("review_attestation", {})
            if isinstance(attestation, dict):
                audio_checked = attestation.get("audio_checked_against_source") is True
                visual_status = attestation.get(
                    "visual_evidence_status", "unknown"
                )
                st.caption(
                    "Review checks: audio "
                    + ("checked" if audio_checked else "not confirmed")
                    + " · chart evidence: "
                    + visual_status.replace("_", " ")
                )
                canonical_visual_status = attestation.get(
                    "canonical_rule_review_status"
                )
                if canonical_visual_status == "existing_chart_evidence_not_reviewed":
                    st.warning(
                        "The saved duplicate rule remains unverified because its "
                        "earlier chart evidence has not been reviewed."
                    )
                elif canonical_visual_status == "all_source_audio_not_reviewed":
                    st.warning(
                        "The saved duplicate rule remains unverified because not "
                        "all original source lessons have passed audio review."
                    )
            related_frames = event["evidence"].get("related_frames", [])
            if isinstance(related_frames, list) and related_frames:
                frame_times = [
                    frame.get("timestamp")
                    for frame in related_frames
                    if isinstance(frame, dict) and frame.get("timestamp") is not None
                ]
                if frame_times:
                    st.caption("Evidence frame timestamps: " + ", ".join(
                        f"{value}s" for value in frame_times[:10]
                    ))
            st.divider()

st.divider()
st.header("📚 Saved Trading Rule Library")
st.caption(
    "Evidence counts show where a rule appeared; they do not prove that the rule is profitable."
)

saved_rules = get_trading_rules_with_evidence()

if not saved_rules:
    st.info("No trading rules have been saved yet.")
else:
    for rule in saved_rules:
        status = (
            "Manually approved"
            if rule["verified"]
            else "Unverified — requires validation"
        )
        st.subheader(f"Rule #{rule['id']}: {rule['rule_name']}")
        st.caption(status)
        st.write(rule["rule_description"])
        st.caption(
            f"Source lessons: {rule['lesson_count']} · "
            f"Detailed evidence records: {rule['evidence_count']} · "
            f"Chart frames: {rule['frame_count']}"
        )
        if rule["legacy_source_count"]:
            st.caption(
                f"Older source links without detailed evidence: "
                f"{rule['legacy_source_count']}"
            )

        with st.expander("View supporting lesson evidence"):
            if not rule["evidence"]:
                st.caption("No lesson-level source information is available.")
            for item in rule["evidence"]:
                st.write(f"**{item['lesson_name']}**")
                if item["evidence"].get("legacy_source_link_only"):
                    st.info(
                        "This is an older source link. Detailed transcript "
                        "and chart evidence was not captured in the earlier version."
                    )
                    continue
                occurrences = item["evidence"].get("occurrences") or [item["evidence"]]
                displayed_rule_frame_paths = set()
                for occurrence_index, occurrence in enumerate(occurrences, start=1):
                    start = occurrence.get("start")
                    end = occurrence.get("end")
                    st.caption(
                        f"Occurrence {occurrence_index}: "
                        f"{start if start is not None else '?'}s – "
                        f"{end if end is not None else '?'}s"
                    )
                    transcript_context = occurrence.get("transcript_context")
                    if transcript_context:
                        st.caption("Original transcript segment:")
                        st.write(transcript_context)

                    diagnostics = occurrence.get("transcription_diagnostics", {})
                    if diagnostics:
                        diagnostic_parts = []
                        if diagnostics.get("detected_language"):
                            diagnostic_parts.append(
                                f"Language: {diagnostics['detected_language']}"
                            )
                        for field, label in (
                            ("language_probability", "Language probability"),
                            ("avg_logprob", "Average log probability"),
                            ("no_speech_prob", "No-speech probability"),
                            ("compression_ratio", "Compression ratio")
                        ):
                            value = diagnostics.get(field)
                            if isinstance(value, (int, float)) and not isinstance(value, bool):
                                diagnostic_parts.append(f"{label}: {value:.3f}")
                        st.caption(
                            "ASR diagnostics (indicators only, not a guarantee of transcript accuracy): "
                            + " · ".join(diagnostic_parts)
                        )

                    for frame in occurrence.get("related_frames", []):
                        if not isinstance(frame, dict):
                            continue
                        frame_path = frame.get("path")
                        if isinstance(frame_path, str) and frame_path:
                            displayed_rule_frame_paths.add(frame_path)
                            if os.path.isfile(frame_path):
                                st.image(
                                    frame_path,
                                    caption=f"Chart frame at {frame.get('timestamp', '?')}s"
                                )
                            else:
                                st.warning(f"Chart frame unavailable: {frame_path}")
                for frame in item["evidence"].get("related_frames", []):
                    if not isinstance(frame, dict):
                        continue
                    frame_path = frame.get("path")
                    if (
                        not isinstance(frame_path, str)
                        or not frame_path.strip()
                        or frame_path in displayed_rule_frame_paths
                    ):
                        continue
                    if os.path.isfile(frame_path):
                        st.image(
                            frame_path,
                            caption=f"Top-level chart frame at {frame.get('timestamp', '?')}s"
                        )
                    else:
                        st.warning(f"Top-level chart frame unavailable: {frame_path}")

        if not rule["verified"]:
            source_evidence_items = rule["evidence"]
            all_audio_sources_checked = bool(source_evidence_items) and all(
                item.get("source_market_type") == "binary_options_live"
                and item.get("source_market_confirmed") is True
                and item.get("transcription_review_status") == "reviewed_against_audio"
                for item in source_evidence_items
            )
            all_rule_frames = []
            seen_rule_frame_paths = set()
            for evidence_item in source_evidence_items:
                evidence_data = evidence_item.get("evidence", {})
                if not isinstance(evidence_data, dict):
                    continue
                frame_candidates = list(evidence_data.get("related_frames", []))
                for occurrence in evidence_data.get("occurrences", []):
                    if isinstance(occurrence, dict):
                        frame_candidates.extend(occurrence.get("related_frames", []))
                for frame in frame_candidates:
                    if not isinstance(frame, dict):
                        continue
                    frame_path = frame.get("path")
                    if (
                        isinstance(frame_path, str) and frame_path.strip()
                        and frame_path not in seen_rule_frame_paths
                    ):
                        seen_rule_frame_paths.add(frame_path)
                        all_rule_frames.append(frame)

            if not all_audio_sources_checked:
                st.warning(
                    "Rule approval locked: every source lesson must be confirmed "
                    "Live Binary Options and checked against its original audio."
                )
            rule_frames_available = all(
                os.path.isfile(frame["path"]) for frame in all_rule_frames
            )
            visual_rule_reviewed = False
            if all_rule_frames:
                if not rule_frames_available:
                    st.warning(
                        "Rule approval locked: restore every linked chart image "
                        "before review."
                    )
                visual_rule_reviewed = st.checkbox(
                    "I checked every linked chart frame across all source lessons.",
                    key=f"saved_rule_visual_review_{rule['id']}",
                    disabled=not rule_frames_available
                )
            else:
                st.caption(
                    "No linked chart frames are available for this rule; audio "
                    "source review is still required."
                )
            if st.button(
                "Verify saved rule after reviewing all evidence",
                key=f"verify_saved_rule_{rule['id']}",
                disabled=(
                    not all_audio_sources_checked
                    or not rule_frames_available
                    or (bool(all_rule_frames) and not visual_rule_reviewed)
                )
            ):
                if approve_saved_trading_rule(
                    rule["id"],
                    visual_evidence_reviewed=visual_rule_reviewed
                ):
                    st.success("Saved rule verified after source evidence review.")
                else:
                    st.warning("Saved rule was not verified; source checks are incomplete.")
                st.rerun()



st.divider()
st.header("🧠 Strategy Understanding Review")
st.caption(
    "Concept tags and explicit timeframes are suggestions from the lesson text. "
    "Approve only after checking the original transcript and chart evidence."
)

pending_strategy_records = get_strategy_records("pending")

if not pending_strategy_records:
    st.info("No strategy interpretations are waiting for review.")
else:
    for item in pending_strategy_records:
        strategy = item["strategy"]
        st.subheader(f"Strategy interpretation #{item['id']}")
        source_market_type = strategy.get("market_type", "unknown")
        if source_market_type == "forex":
            st.info(
                "Forex source observation — pending review only. It cannot be "
                "approved as a Live Binary Options rule or used for signals. "
                "A separate target-market review is required."
            )
        elif source_market_type == "otc":
            st.warning(
                "OTC source observation is excluded from Live Binary Options "
                "learning and cannot be approved or used for signals."
            )
        elif source_market_type != "binary_options_live":
            st.warning(
                "Source market is unknown or unconfirmed. This observation "
                "remains pending and cannot be approved or used for signals."
            )
        st.write(strategy["source_rule_text"])

        concepts = strategy.get("concepts", [])
        timeframes = strategy.get("timeframes", [])
        concept_label = ", ".join(concepts) if concepts else "No known concept tag"
        timeframe_label = ", ".join(
            (
                f"{timeframe.get('source_text', '')} "
                f"({timeframe.get('role')})"
                if timeframe.get("role") not in (None, "unspecified")
                else timeframe.get("source_text", "")
            )
            for timeframe in timeframes
            if isinstance(timeframe, dict)
        ) or "No explicit timeframe"
        stored_market_label = strategy.get("market_type", "unknown")
        if stored_market_label == "forex":
            stored_market_label = "Live Forex source — pending cross-market review"
        elif stored_market_label == "otc":
            stored_market_label = "OTC — excluded"
        elif stored_market_label == "binary_options_live":
            stored_market_label = "Live Binary Options"
        else:
            stored_market_label = "Unknown — pending scope review"
        st.caption(
            f"Market: {stored_market_label} · "
            f"Concepts: {concept_label} · Timeframes: {timeframe_label}"
        )
        st.caption(
            f"Rule extractor classification: "
            f"{strategy.get('extractor_classification', 'unknown')}"
        )
        st.write(f"Condition: {strategy.get('condition') or 'Not extracted'}")
        st.write(f"Action: {strategy.get('action') or 'Not extracted'}")
        if strategy.get("confirmation"):
            st.caption(f"Confirmation: {strategy['confirmation']}")
        if strategy.get("invalidation"):
            st.caption(f"Invalidation: {strategy['invalidation']}")
        if strategy.get("parse_status") == "unparsed":
            st.caption("Condition/action need manual interpretation from the source lesson.")

        strategy_video_reviewed = False
        strategy_video_available = True
        strategy_video_clips = []
        evidence = strategy.get("source_evidence", {})
        if isinstance(evidence, dict):
            raw_strategy_video_clips = evidence.get("strategy_video_clips", [])
            if isinstance(raw_strategy_video_clips, list):
                strategy_video_clips = [
                    clip for clip in raw_strategy_video_clips
                    if isinstance(clip, dict) and isinstance(clip.get("path"), str)
                ]
            if strategy_video_clips:
                st.caption("Focused teacher video evidence for this strategy:")
                for clip_index, clip in enumerate(strategy_video_clips, 1):
                    clip_path = clip["path"]
                    if os.path.isfile(clip_path):
                        st.video(clip_path)
                        st.caption(
                            f"Strategy clip {clip_index}: source "
                            f"{clip.get('source_start_seconds', '?')}s – "
                            f"{clip.get('source_end_seconds', '?')}s"
                        )
                    else:
                        strategy_video_available = False
                        st.error(f"Strategy video clip unavailable: {clip_path}")

            audio_sources = evidence.get("audio_sources", [])
            seen_audio_paths = set()
            if isinstance(audio_sources, list):
                for audio_source in audio_sources:
                    if not isinstance(audio_source, dict):
                        continue
                    audio_path = audio_source.get("source_audio_clip")
                    if (
                        isinstance(audio_path, str)
                        and audio_path not in seen_audio_paths
                        and os.path.isfile(audio_path)
                    ):
                        seen_audio_paths.add(audio_path)
                        st.audio(audio_path)
                        st.caption("Original teacher audio for this evidence segment.")

            bilingual_segments = evidence.get("bilingual_transcript_segments", [])
            if isinstance(bilingual_segments, list) and bilingual_segments:
                with st.expander("Timestamped original transcript + English translation", expanded=False):
                    for segment in bilingual_segments:
                        if not isinstance(segment, dict):
                            continue
                        start_time = segment.get("start", "?")
                        end_time = segment.get("end", "?")
                        st.markdown(
                            f"**{start_time}s–{end_time}s**  \n"
                            f"Original: {segment.get('original_text') or 'Unavailable'}  \n"
                            f"English: {segment.get('english_translation') or 'Translation unavailable'}"
                        )
            if strategy_video_clips:
                strategy_video_reviewed = st.checkbox(
                    "I checked every focused strategy video clip, its audio and transcript.",
                    key=f"strategy_video_review_{item['id']}",
                    disabled=not strategy_video_available,
                )
            evidence_type = evidence.get("evidence_type")
            if evidence_type == "manually_reviewed_lesson_observation":
                st.caption(
                    "Source type: manually entered observation · "
                    + (
                        "Original lesson checked"
                        if evidence.get("evidence_checked")
                        else "Original lesson check still required"
                    )
                )
                source_excerpt = evidence.get("source_excerpt")
                if isinstance(source_excerpt, str) and source_excerpt.strip():
                    st.caption("Source wording / context:")
                    st.write(source_excerpt)
            start = evidence.get("start")
            end = evidence.get("end")
            if start is not None or end is not None:
                st.caption(
                    f"Source timestamp: {start if start is not None else '?'}s – "
                    f"{end if end is not None else '?'}s"
                )
            strategy_frames = [
                frame for frame in evidence.get("related_frames", [])
                if isinstance(frame, dict)
            ]
            for occurrence in evidence.get("occurrences", []):
                if isinstance(occurrence, dict):
                    strategy_frames.extend(
                        frame for frame in occurrence.get("related_frames", [])
                        if isinstance(frame, dict)
                    )
            seen_frame_paths = set()
            strategy_frames = [
                frame for frame in strategy_frames
                if isinstance(frame.get("path"), str)
                and frame["path"].strip()
                and not (
                    frame["path"] in seen_frame_paths
                    or seen_frame_paths.add(frame["path"])
                )
            ]
            for frame in strategy_frames:
                frame_path = frame.get("path")
                if os.path.isfile(frame_path):
                    st.image(
                        frame_path,
                        caption=f"Linked chart frame at {frame.get('timestamp', '?')}s"
                    )
                else:
                    st.warning(
                        f"Linked chart frame unavailable: {frame_path}"
                    )

        source_evidence = strategy.get("source_evidence", {})
        manual_evidence_checked = (
            isinstance(source_evidence, dict)
            and source_evidence.get("evidence_type")
            == "manually_reviewed_lesson_observation"
            and source_evidence.get("evidence_checked") is True
            and isinstance(source_evidence.get("source_excerpt"), str)
            and bool(source_evidence["source_excerpt"].strip())
        )
        transcript_checked = (
            item.get("transcription_review_status")
            == "reviewed_against_audio"
        )
        approval_evidence_ready = manual_evidence_checked or transcript_checked
        if not approval_evidence_ready:
            st.warning(
                "Approval locked: check the original audio and save a checked "
                "manual observation before approving this interpretation."
            )

        has_strategy_frames = bool(strategy_frames) if isinstance(evidence, dict) else False
        strategy_frames_available = all(
            os.path.isfile(frame["path"]) for frame in strategy_frames
        ) if isinstance(evidence, dict) else True
        visual_strategy_reviewed = False
        if has_strategy_frames:
            if not strategy_frames_available:
                st.warning(
                    "Approval locked: restore every linked chart frame before "
                    "reviewing this strategy."
                )
            visual_strategy_reviewed = st.checkbox(
                "I checked every linked chart frame for this strategy.",
                key=f"strategy_visual_review_{item['id']}",
                disabled=not strategy_frames_available
            )
        else:
            st.caption(
                "No linked chart frame is available; this will be recorded explicitly."
            )

        approve_col, reject_col = st.columns(2)
        with approve_col:
            if st.button(
                "Approve strategy",
                key=f"approve_strategy_{item['id']}",
                disabled=(
                    strategy.get("market_type") != "binary_options_live"
                    or strategy.get("eligible_for_strategy_learning") is not True
                    or not approval_evidence_ready
                    or (strategy_video_clips and (
                        not strategy_video_available or not strategy_video_reviewed
                    ))
                    or (has_strategy_frames and (
                        not strategy_frames_available or not visual_strategy_reviewed
                    ))
                )
            ):
                if approve_strategy_record(
                    item["id"],
                    visual_evidence_reviewed=visual_strategy_reviewed,
                    video_evidence_reviewed=strategy_video_reviewed,
                ):
                    st.success("Strategy interpretation approved.")
                else:
                    st.warning("Strategy interpretation was not approved.")
                st.rerun()
        with reject_col:
            if st.button("Reject interpretation", key=f"reject_strategy_{item['id']}"):
                if reject_strategy_record(item["id"]):
                    st.info("Interpretation rejected; source evidence was retained.")
                st.rerun()
        st.divider()


st.divider()
st.header("📘 Approved Strategy Knowledge")
st.caption(
    "These are human-reviewed interpretations, not proof of profitability or verified trade signals."
)

approved_knowledge = get_approved_strategy_knowledge()
if not approved_knowledge:
    st.info("No strategy interpretations have been approved yet.")
else:
    for approved_item in approved_knowledge:
        approved_strategy = approved_item["strategy"]
        st.subheader(f"Strategy #{approved_item['id']}")
        st.write(approved_strategy.get("source_rule_text", ""))
        st.caption(
            f"Market: {approved_strategy.get('market_type', 'unknown')} · "
            f"Concepts: {', '.join(approved_strategy.get('concepts', [])) or 'None'}"
        )
        st.write(f"Condition: {approved_strategy.get('condition') or 'Not extracted'}")
        st.write(f"Action: {approved_strategy.get('action') or 'Not extracted'}")
        approved_evidence = approved_strategy.get("source_evidence", {})
        signal_review_frames = []
        if isinstance(approved_evidence, dict):
            related_frames = approved_evidence.get("related_frames", [])
            frame_candidates = list(related_frames) if isinstance(related_frames, list) else []
            occurrences = approved_evidence.get("occurrences", [])
            if isinstance(occurrences, list):
                for occurrence in occurrences:
                    if isinstance(occurrence, dict):
                        occurrence_frames = occurrence.get("related_frames", [])
                        if isinstance(occurrence_frames, list):
                            frame_candidates.extend(occurrence_frames)
            seen_signal_frame_paths = set()
            for frame in frame_candidates:
                if not isinstance(frame, dict):
                    continue
                frame_path = frame.get("path")
                if (
                    isinstance(frame_path, str) and frame_path.strip()
                    and frame_path not in seen_signal_frame_paths
                ):
                    seen_signal_frame_paths.add(frame_path)
                    signal_review_frames.append(frame)
        signal_frames_available = bool(signal_review_frames) and all(
            os.path.isfile(frame["path"]) for frame in signal_review_frames
        )
        if signal_review_frames:
            with st.expander("Review every linked chart frame before signal approval"):
                for frame in signal_review_frames:
                    if os.path.isfile(frame["path"]):
                        st.image(
                            frame["path"],
                            caption=f"Chart evidence at {frame.get('timestamp', '?')}s"
                        )
                    else:
                        st.warning(f"Chart frame unavailable: {frame['path']}")
        else:
            st.warning(
                "Signal approval is locked because this strategy has no linked chart frames."
            )
        if approved_strategy.get("signal_approved") is True:
            if not signal_frames_available:
                st.warning(
                    "Previously approved chart evidence is now unavailable. "
                    "The signal engine will fail closed until the evidence is restored."
                )
            st.success(
                f"Separately approved for signal generation · "
                f"Expiry: {approved_strategy.get('expiry_seconds')} seconds"
            )
            if st.button(
                "Revoke signal approval",
                key=f"revoke_signal_approval_{approved_item['id']}"
            ):
                if revoke_strategy_signal_approval(approved_item["id"]):
                    st.warning("Signal approval revoked. This strategy can no longer generate signals.")
                else:
                    st.error("Signal approval could not be revoked.")
                st.rerun()
        else:
            st.info(
                "Observation/learning approval does not authorize executable signals. "
                "A separate review of the exact source wording, entry condition/action, "
                "and expiry is required."
            )
            with st.expander("Separate approval for signal generation"):
                source_excerpt_default = (
                    approved_evidence.get("source_excerpt", "")
                    if isinstance(approved_evidence, dict) else ""
                ) or approved_strategy.get("source_rule_text", "")
                signal_source_excerpt = st.text_area(
                    "Exact teacher wording checked against the original audio",
                    value=source_excerpt_default,
                    key=f"signal_source_excerpt_{approved_item['id']}"
                )
                signal_condition = st.text_area(
                    "Exact entry condition",
                    value=approved_strategy.get("condition") or "",
                    key=f"signal_condition_{approved_item['id']}"
                )
                signal_action = st.text_area(
                    "Required action / confirmation",
                    value=approved_strategy.get("action") or "",
                    key=f"signal_action_{approved_item['id']}"
                )
                signal_direction = st.selectbox(
                    "Explicit human-reviewed signal direction",
                    options=["Select direction", "CALL", "PUT"],
                    index=0,
                    key=f"signal_direction_{approved_item['id']}",
                    help="Select only the direction explicitly supported by the reviewed lesson setup; the bot will not infer it."
                )
                st.caption("Structured OHLC condition required by the signal evaluator")
                signal_left = st.selectbox(
                    "Candle value to check",
                    options=[
                        "latest.close", "latest.open", "latest.high", "latest.low",
                        "previous.close", "previous.open", "previous.high", "previous.low",
                    ],
                    key=f"signal_left_{approved_item['id']}",
                )
                signal_operator = st.selectbox(
                    "Comparison",
                    options=["gt", "gte", "lt", "lte", "eq"],
                    format_func=lambda value: {
                        "gt": "greater than", "gte": "greater than or equal to",
                        "lt": "less than", "lte": "less than or equal to",
                        "eq": "equal to",
                    }[value],
                    key=f"signal_operator_{approved_item['id']}",
                )
                signal_right = st.selectbox(
                    "Compare against",
                    options=[
                        "previous.close", "previous.open", "previous.high", "previous.low",
                        "latest.open", "latest.high", "latest.low",
                    ],
                    key=f"signal_right_{approved_item['id']}",
                )
                signal_conditions = [{
                    "left": signal_left,
                    "operator": signal_operator,
                    "right": {"field": signal_right},
                }]
                signal_expiry_text = st.text_input(
                    "Teacher-approved expiry duration (seconds)",
                    value="",
                    placeholder="Enter the exact duration from the lesson/platform",
                    key=f"signal_expiry_{approved_item['id']}"
                )
                source_excerpt_reviewed = st.checkbox(
                    "I checked the exact teacher wording against the original audio.",
                    key=f"signal_source_reviewed_{approved_item['id']}"
                )
                entry_conditions_reviewed = st.checkbox(
                    "I checked the entry condition and action against the lesson and chart.",
                    key=f"signal_entry_reviewed_{approved_item['id']}"
                )
                expiry_reviewed = st.checkbox(
                    "I checked this expiry duration against the teacher's instruction and platform.",
                    key=f"signal_expiry_reviewed_{approved_item['id']}"
                )
                chart_frames_reviewed = st.checkbox(
                    "I rechecked every linked chart frame for this exact entry setup.",
                    key=f"signal_chart_reviewed_{approved_item['id']}",
                    disabled=not signal_frames_available
                )
                try:
                    signal_expiry_seconds = int(signal_expiry_text.strip())
                    valid_signal_expiry = signal_expiry_seconds > 0
                except (TypeError, ValueError):
                    signal_expiry_seconds = None
                    valid_signal_expiry = False
                if st.button(
                    "Approve this strategy for signal generation",
                    key=f"approve_signal_strategy_{approved_item['id']}",
                    disabled=(
                        not signal_source_excerpt.strip()
                        or not signal_condition.strip()
                        or not signal_action.strip()
                        or not valid_signal_expiry
                        or not source_excerpt_reviewed
                        or not entry_conditions_reviewed
                        or not expiry_reviewed
                        or not chart_frames_reviewed
                        or signal_direction not in ("CALL", "PUT")
                        or not signal_frames_available
                    )
                ):
                    if approve_strategy_for_signals(
                        approved_item["id"],
                        source_excerpt=signal_source_excerpt,
                        condition=signal_condition,
                        action=signal_action,
                        expiry_seconds=signal_expiry_seconds,
                        source_excerpt_reviewed=source_excerpt_reviewed,
                        entry_conditions_reviewed=entry_conditions_reviewed,
                        expiry_reviewed=expiry_reviewed,
                        chart_frames_reviewed=chart_frames_reviewed,
                        signal_direction=signal_direction,
                        signal_conditions=signal_conditions,
                    ):
                        st.success("Strategy separately approved for signal generation.")
                    else:
                        st.error(
                            "Signal approval blocked: original audio/chart review, "
                            "source evidence, or strategy eligibility is incomplete."
                        )
                    st.rerun()
        if isinstance(approved_evidence, dict):
            review_attestation = approved_evidence.get("review_attestation", {})
            if (
                isinstance(review_attestation, dict)
                and review_attestation.get("canonical_rule_review_status")
                in (
                    "existing_chart_evidence_not_reviewed",
                    "all_source_audio_not_reviewed",
                )
            ):
                if (
                    review_attestation["canonical_rule_review_status"]
                    == "existing_chart_evidence_not_reviewed"
                ):
                    st.warning(
                        "This strategy interpretation is approved, but its linked "
                        "saved rule remains unverified until earlier chart evidence "
                        "is reviewed."
                    )
                else:
                    st.warning(
                        "This strategy interpretation is approved, but its linked "
                        "saved rule remains unverified until every original source "
                        "lesson has passed audio review."
                    )
            excerpt = approved_evidence.get("source_excerpt")
            if isinstance(excerpt, str) and excerpt.strip():
                st.caption("Checked source wording / context:")
                st.write(excerpt)
            start = approved_evidence.get("start")
            end = approved_evidence.get("end")
            if start is not None and end is not None:
                st.caption(f"Source timestamp: {start}s – {end}s")
        st.divider()


st.divider()
st.header("🧠 Learner Pattern Review")
st.caption(
    "Read-only snapshot built only from approved, human-verified Live Binary Options knowledge. "
    "This organizes existing evidence; it does not train a model or create trade signals."
)

try:
    learner_snapshot = build_approved_learning_dataset()
    learner_records = learner_snapshot["records"]
    learner_relationships = learner_snapshot["relationships"]
    learner_conflicts = learner_snapshot["conflicts_for_human_review"]
    learner_excluded = learner_snapshot["excluded"]

    metric_cols = st.columns(4)
    metric_cols[0].metric("Approved patterns", len(learner_records))
    metric_cols[1].metric("Explicit concepts", len(learner_snapshot["concept_groups"]))
    metric_cols[2].metric("Checked relationships", len(learner_relationships))
    metric_cols[3].metric("Needs conflict review", len(learner_conflicts))

    if learner_snapshot["concept_groups"]:
        st.subheader("Concept groups")
        for concept, record_ids in learner_snapshot["concept_groups"].items():
            st.write(f"**{concept.replace('_', ' ').title()}** — " + ", ".join(
                f"#{record_id}" for record_id in record_ids
            ))
    else:
        st.info("No approved concepts are ready for grouping yet.")

    repeated_wording_groups = learner_snapshot.get("repeated_wording_groups", [])
    if repeated_wording_groups:
        st.subheader("Repeated source wording — review aid")
        st.caption(
            "These entries have identical wording after whitespace/case normalization. "
            "This does not prove the underlying chart setup or trading meaning is identical."
        )
        for group in repeated_wording_groups:
            ids = group.get("record_ids", [])
            st.write(" · ".join(f"Pattern #{record_id}" for record_id in ids))

    if learner_records:
        st.subheader("Approved source patterns")
        for pattern in learner_records:
            with st.expander(
                f"Pattern #{pattern['record_id']} — "
                f"{(pattern.get('source_rule_text') or 'Source wording unavailable')[:100]}"
            ):
                st.write(pattern.get("source_rule_text") or "Source wording unavailable")
                st.caption(
                    f"Source lesson: #{pattern['source_lesson_id']} · "
                    f"Concepts: {', '.join(pattern['concepts']) or 'None'}"
                )
                st.write(f"Condition: {pattern.get('condition') or 'Not explicitly extracted'}")
                st.write(f"Action: {pattern.get('action') or 'Not explicitly extracted'}")
                st.write(f"Confirmation: {pattern.get('confirmation') or 'Not explicitly extracted'}")
                st.write(f"Invalidation: {pattern.get('invalidation') or 'Not explicitly extracted'}")
                evidence = pattern.get("source_evidence", {})
                if isinstance(evidence, dict):
                    excerpt = evidence.get("source_excerpt")
                    if isinstance(excerpt, str) and excerpt.strip():
                        st.caption("Checked source wording:")
                        st.write(excerpt)
                    start = evidence.get("start")
                    end = evidence.get("end")
                    if (
                        _is_valid_nonnegative_timestamp(start)
                        and _is_valid_nonnegative_timestamp(end)
                        and start < end
                    ):
                        st.caption(f"Original lesson time: {start:.2f}s–{end:.2f}s")
                    related_frames = evidence.get("related_frames", [])
                    if isinstance(related_frames, list):
                        for frame in related_frames:
                            if not isinstance(frame, dict):
                                continue
                            frame_path = frame.get("path")
                            frame_time = frame.get("timestamp")
                            if (
                                isinstance(frame_path, str)
                                and frame_path.strip()
                                and os.path.isfile(frame_path)
                            ):
                                caption = (
                                    f"Chart frame at {frame_time:.2f}s"
                                    if isinstance(frame_time, (int, float))
                                    and not isinstance(frame_time, bool)
                                    and math.isfinite(frame_time)
                                    and frame_time >= 0
                                    else "Linked chart frame"
                                )
                                st.image(frame_path, caption=caption)
    if learner_relationships:
        st.subheader("Explicit teacher-linked relationships")
        for relationship in learner_relationships:
            with st.expander(
                f"{relationship['relation_type'].replace('_', ' ').title()}: "
                f"#{relationship['source_strategy_id']} → "
                f"#{relationship['target_strategy_id']}"
            ):
                st.write(relationship["relationship_text"])
                st.caption(
                    f"Evidence lesson #{relationship['source_lesson_id']} · "
                    f"{relationship['evidence']['start']}s–"
                    f"{relationship['evidence']['end']}s"
                )
                st.write(relationship["evidence"]["transcript_excerpt"])

    if learner_conflicts:
        st.warning("Contradictory approved relationships are retained and require human review.")
        for conflict in learner_conflicts:
            st.write(
                f"#{conflict['source_strategy_id']} → #{conflict['target_strategy_id']}: "
                f"{conflict['relationship_text']}"
            )
            st.caption(
                f"Source lesson #{conflict['source_lesson_id']} · "
                f"{conflict['evidence']['start']}s–{conflict['evidence']['end']}s"
            )
    if learner_excluded:
        with st.expander(f"Excluded records ({len(learner_excluded)})"):
            st.write(learner_excluded)
    st.info("Safety status: model training OFF · signals OFF · Live Binary Options only.")
except (TypeError, ValueError, KeyError) as error:
    st.error(f"Learner snapshot could not be safely prepared: {error}")

st.divider()
st.header("🔗 Strategy Relationship Mapping")
st.caption(
    "Create a relationship only when the teacher explicitly connects the two rules. "
    "Shared keywords alone are not enough."
)

approved_strategy_records = get_approved_strategy_knowledge()
if len(approved_strategy_records) < 2:
    st.info("Approve at least two Live Binary Options strategy interpretations before linking them.")
else:
    strategy_by_id = {
        item["id"]: item for item in approved_strategy_records
    }
    strategy_ids = list(strategy_by_id)
    strategy_labels = {
        item_id: (
            f"#{item_id} — "
            f"{strategy_by_id[item_id]['strategy']['source_rule_text'][:90]}"
        )
        for item_id in strategy_ids
    }

    relationship_lessons = get_all_lessons()
    lesson_labels = {
        lesson[0]: f"Lesson #{lesson[0]} — {lesson[1]}"
        for lesson in relationship_lessons
    }
    with st.form("strategy_relationship_form"):
        source_strategy_id = st.selectbox(
            "First strategy",
            strategy_ids,
            format_func=lambda item_id: strategy_labels[item_id]
        )
        target_strategy_id = st.selectbox(
            "Related strategy",
            strategy_ids,
            index=1 if len(strategy_ids) > 1 else 0,
            format_func=lambda item_id: strategy_labels[item_id]
        )
        relation_type = st.selectbox(
            "Relationship",
            [
                "prerequisite",
                "confirmation",
                "continuation",
                "invalidation",
                "alternative",
                "contradicts"
            ]
        )
        relationship_source_lesson_id = st.selectbox(
            "Lesson containing the teacher's relationship explanation",
            list(lesson_labels),
            format_func=lambda lesson_id: lesson_labels[lesson_id]
        )
        relationship_start = st.number_input(
            "Explanation start time (seconds)", min_value=0.0, value=0.0, step=1.0
        )
        relationship_end = st.number_input(
            "Explanation end time (seconds)", min_value=0.0, value=1.0, step=1.0
        )
        relationship_text = st.text_area(
            "Teacher's explicit explanation (transcript excerpt)"
        )
        relationship_evidence_confirmed = st.checkbox(
            "I verified this excerpt and its timestamps against the source video."
        )
        submit_relationship = st.form_submit_button("Save relationship for review")

    if submit_relationship:
        if source_strategy_id == target_strategy_id:
            st.error("Choose two different strategy records.")
        elif not relationship_evidence_confirmed:
            st.error("Confirm that the relationship excerpt and timestamps were checked.")
        elif relationship_end <= relationship_start:
            st.error("The explanation end time must be after its start time.")
        else:
            source_strategy = strategy_by_id[source_strategy_id]["strategy"]
            target_strategy = strategy_by_id[target_strategy_id]["strategy"]
            source_evidence = source_strategy.get("source_evidence", {})
            target_evidence = target_strategy.get("source_evidence", {})
            if not source_evidence or not target_evidence:
                st.error("Both strategy records must have saved source evidence before linking.")
            else:
                evidence = {
                    "start": relationship_start,
                    "end": relationship_end,
                    "transcript_excerpt": relationship_text,
                    "evidence_checked": True,
                    "source_strategy_evidence": source_evidence,
                    "target_strategy_evidence": target_evidence,
                }
                try:
                    relationship = build_relationship_candidate(
                        source_strategy_id,
                        target_strategy_id,
                        relation_type,
                        relationship_text,
                        relationship_source_lesson_id,
                        evidence,
                    )
                    relationship_id = save_strategy_relationship(relationship)
                    st.success(f"Relationship #{relationship_id} saved for review.")
                    st.rerun()
                except (TypeError, ValueError) as error:
                    st.error(f"Relationship was not saved: {error}")

pending_relationships = get_pending_strategy_relationships()
st.subheader("Pending Relationship Review")
if not pending_relationships:
    st.info("No strategy relationships are waiting for review.")
else:
    for relationship in pending_relationships:
        st.write(
            f"**{relationship['relation_type']}** — "
            f"Strategy #{relationship['source_strategy_id']} → "
            f"Strategy #{relationship['target_strategy_id']}"
        )
        st.write(relationship["relationship_text"])

        relationship_evidence = relationship.get("evidence", {})
        relation_start = (
            relationship_evidence.get("start")
            if isinstance(relationship_evidence, dict) else None
        )
        relation_end = (
            relationship_evidence.get("end")
            if isinstance(relationship_evidence, dict) else None
        )
        valid_relation_window = (
            isinstance(relation_start, (int, float))
            and not isinstance(relation_start, bool)
            and math.isfinite(relation_start)
            and isinstance(relation_end, (int, float))
            and not isinstance(relation_end, bool)
            and math.isfinite(relation_end)
            and 0 <= relation_start < relation_end
        )
        if valid_relation_window:
            st.caption(
                f"Relationship source lesson #{relationship['source_lesson_id']} · "
                f"{relation_start}s–{relation_end}s"
            )
            lesson_evidence = get_lesson_evidence(relationship["source_lesson_id"])
            if lesson_evidence:
                for segment in lesson_evidence["transcript"]:
                    if not isinstance(segment, dict):
                        continue
                    segment_start = segment.get("start")
                    segment_end = segment.get("end")
                    if (
                        isinstance(segment_start, (int, float))
                        and not isinstance(segment_start, bool)
                        and isinstance(segment_end, (int, float))
                        and not isinstance(segment_end, bool)
                        and segment_start <= relation_end
                        and segment_end >= relation_start
                    ):
                        st.write(
                            f"[{segment_start:.2f}s–{segment_end:.2f}s] "
                            f"{segment.get('text', '')}"
                        )
                for frame in lesson_evidence["frames"]:
                    if not isinstance(frame, dict):
                        continue
                    timestamp = frame.get("timestamp")
                    frame_path = frame.get("path")
                    if (
                        isinstance(timestamp, (int, float))
                        and not isinstance(timestamp, bool)
                        and relation_start <= timestamp <= relation_end
                        and isinstance(frame_path, str)
                        and frame_path
                        and os.path.isfile(frame_path)
                    ):
                        st.image(
                            frame_path,
                            caption=f"Relationship evidence chart at {timestamp}s"
                        )

        else:
            st.warning("Relationship timestamps are missing or invalid. Verify the original lesson before approval.")

        if isinstance(relationship_evidence, dict):
            for evidence_label, evidence_key in (
                ("First strategy source", "source_strategy_evidence"),
                ("Related strategy source", "target_strategy_evidence"),
            ):
                source_evidence = relationship_evidence.get(evidence_key, {})
                if not isinstance(source_evidence, dict):
                    continue
                start = source_evidence.get("start")
                end = source_evidence.get("end")
                if start is not None or end is not None:
                    st.caption(
                        f"{evidence_label}: "
                        f"{start if start is not None else '?'}s – "
                        f"{end if end is not None else '?'}s"
                    )
                for frame in source_evidence.get("related_frames", []):
                    if not isinstance(frame, dict):
                        continue
                    frame_path = frame.get("path")
                    if isinstance(frame_path, str) and frame_path and os.path.isfile(frame_path):
                        st.image(
                            frame_path,
                            caption=f"{evidence_label} chart at {frame.get('timestamp', '?')}s"
                        )

        approve_col, reject_col = st.columns(2)
        with approve_col:
            if st.button(
                "Approve relationship",
                key=f"approve_relationship_{relationship['id']}",
                disabled=not valid_relation_window
            ):
                if approve_strategy_relationship(relationship["id"]):
                    st.success("Relationship approved.")
                else:
                    st.warning("Relationship could not be approved.")
                st.rerun()
        with reject_col:
            if st.button(
                "Reject relationship",
                key=f"reject_relationship_{relationship['id']}"
            ):
                if reject_strategy_relationship(relationship["id"]):
                    st.info("Relationship rejected; its evidence was retained.")
                st.rerun()
        st.divider()


# Step 5 — safe paper-trading status panel.
# This panel is intentionally read-only until a trusted live provider and
# signal-ready teacher strategy have both been independently validated.
st.divider()
st.header("🧪 Step 5 — Demo / Paper Trading")
st.caption(
    "Paper-only research ledger. No broker connection, no real funds, "
    "no automatic orders, and no OTC instruments."
)
try:
    from paper_trading import PaperTradingLedger

    paper_db_path = os.path.join(os.path.dirname(__file__), "paper_trading.db")
    paper_ledger = PaperTradingLedger(
        paper_db_path,
        max_trades_per_day=20,
        max_daily_loss=5.0,
        max_consecutive_losses=3,
        fixed_stake=1.0,
        max_stake=1.0,
    )
    paper_risk = paper_ledger.risk_status()
    paper_performance = paper_ledger.performance_summary()
    paper_cols = st.columns(4)
    paper_cols[0].metric("Paper trades", paper_performance["total_trades"])
    paper_cols[1].metric("Settled", paper_performance["settled_trades"])
    paper_cols[2].metric("Pending", paper_performance["pending_trades"])
    paper_cols[3].metric("Net paper P/L", paper_performance["net_paper_profit"])
    st.write(
        "Paper risk controls: fixed stake = 1 unit · maximum 20 trades/day · "
        "maximum daily paper loss = 5 units · stop after 3 consecutive losses."
    )
    if paper_risk["allowed"]:
        st.success("Paper risk limits are clear. This does not mean live data or signals are ready.")
    else:
        st.error("Paper trading is stopped: " + " ".join(paper_risk["reasons"]))
    st.info(
        "DEMO STATUS: Signal intake remains disabled until a permitted trusted "
        "platform feed, approved signal-ready teacher strategy, and end-to-end "
        "validation are available. No simulated candles are presented as live data."
    )
    st.caption(
        "Paper results are not real-money results and do not establish profitability. "
        "Settlement prices and platform-specific expiry/payout rules require separate validation."
    )
except (ImportError, OSError, ValueError, KeyError, TypeError) as paper_error:
    st.error(f"Paper-trading status is unavailable; no signal was generated: {paper_error}")
