"""Video metadata and explicit audio-stream extraction helpers."""
import math
import os
import re
import shutil
import subprocess
import cv2

try:
    import imageio_ffmpeg
    FFMPEG_EXE = imageio_ffmpeg.get_ffmpeg_exe()
except ImportError:
    FFMPEG_EXE = shutil.which("ffmpeg")


def _run_ffmpeg(args):
    if not FFMPEG_EXE:
        raise RuntimeError("FFmpeg executable is unavailable.")
    return subprocess.run([FFMPEG_EXE, *args], capture_output=True, text=True, check=False)


def list_audio_tracks(video_path):
    """List audio streams in source order, including available language tags."""
    result = _run_ffmpeg(["-hide_banner", "-i", str(video_path)])
    diagnostic = result.stderr or ""
    tracks = []
    pattern = re.compile(r"Stream #0:(\d+)(?:\[[^\]]+\])?(?:\(([^)]*)\))?: Audio: ([^,\r\n]+)", re.IGNORECASE)
    for match in pattern.finditer(diagnostic):
        stream_index = int(match.group(1))
        language = (match.group(2) or "").strip() or "unknown"
        codec = match.group(3).strip()
        track_index = len(tracks)
        tracks.append({
            "track_index": track_index,
            "stream_index": stream_index,
            "language": language,
            "codec": codec,
            "label": f"Track {track_index + 1} — {language} — {codec}",
        })
    return tracks


def extract_audio(video_path, audio_path="lesson_audio.wav", track_index=0):
    """Extract the explicitly selected audio track to mono 16 kHz WAV."""
    try:
        if isinstance(track_index, bool) or not isinstance(track_index, int) or track_index < 0:
            raise ValueError("audio track index must be a non-negative integer")
        tracks = list_audio_tracks(video_path)
        if not tracks:
            raise RuntimeError("No audio streams were found in the video.")
        if track_index >= len(tracks):
            raise ValueError("Selected audio track does not exist in this video.")
        stream_index = tracks[track_index]["stream_index"]
        result = _run_ffmpeg([
            "-y", "-i", str(video_path), "-map", f"0:{stream_index}",
            "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(audio_path),
        ])
        if result.returncode != 0 or not os.path.isfile(audio_path):
            raise RuntimeError((result.stderr or "FFmpeg audio extraction failed.")[-2000:])
        return True
    except Exception as error:
        print(f"Audio extraction failed: {error}")
        return False


def get_video_info(video_path):
    video = cv2.VideoCapture(video_path)
    if not video.isOpened():
        video.release()
        print("Could not open video.")
        return None
    try:
        raw = (
            video.get(cv2.CAP_PROP_FPS),
            video.get(cv2.CAP_PROP_FRAME_COUNT),
            video.get(cv2.CAP_PROP_FRAME_WIDTH),
            video.get(cv2.CAP_PROP_FRAME_HEIGHT),
        )
        try:
            values = tuple(float(value) for value in raw)
        except (TypeError, ValueError, OverflowError):
            values = ()
        if len(values) != 4 or any(
            not math.isfinite(value) or value <= 0 for value in values
        ):
            print("Video has invalid frame rate, frame count, or dimensions.")
            return None
        fps, frames, width, height = values
        return {"fps": fps, "frames": frames, "width": width, "height": height}
    finally:
        video.release()


if __name__ == "__main__":
    print("Video Processor Ready")
