"""Resumable, integrity-checked chunk upload primitives for lesson videos.

The module is deliberately independent of FastAPI so its safety properties can
be tested without starting a server. Upload sessions are stored outside Git.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from pathlib import Path


DEFAULT_CHUNK_SIZE = 1024 * 1024
MAX_CHUNK_SIZE = 1024 * 1024
MAX_UPLOAD_SIZE_BYTES = 4 * 1024 * 1024 * 1024
MAX_FILENAME_LENGTH = 180


class UploadError(ValueError):
    """Raised when an upload request is invalid or incomplete."""


def _safe_filename(filename: str) -> str:
    if not isinstance(filename, str) or not filename.strip():
        raise UploadError("A filename is required.")
    # Strip client path components on both POSIX and Windows clients.
    name = filename.replace("\\", "/").split("/")[-1].strip()
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name)
    if name in {"", ".", ".."} or len(name) > MAX_FILENAME_LENGTH:
        raise UploadError("Invalid filename.")
    if Path(name).suffix.lower() not in {".mp4", ".mov", ".avi", ".mkv", ".webm"}:
        raise UploadError("Unsupported video file type.")
    return name


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _validate_manifest(manifest: dict, session_dir: Path) -> dict:
    """Validate persisted upload metadata before any field is trusted."""
    upload_id = manifest.get("upload_id")
    if (
        not isinstance(upload_id, str)
        or not re.fullmatch(r"[a-f0-9]{32}", upload_id)
        or upload_id != session_dir.name
    ):
        raise UploadError("Upload session metadata has an invalid session ID.")

    filename = manifest.get("filename")
    if not isinstance(filename, str) or _safe_filename(filename) != filename:
        raise UploadError("Upload session metadata has an invalid filename.")

    expected_size = manifest.get("expected_size")
    chunk_size = manifest.get("chunk_size")
    total_chunks = manifest.get("total_chunks")
    if (
        isinstance(expected_size, bool) or not isinstance(expected_size, int)
        or expected_size <= 0 or expected_size > MAX_UPLOAD_SIZE_BYTES
        or isinstance(chunk_size, bool) or not isinstance(chunk_size, int)
        or chunk_size <= 0 or chunk_size > MAX_CHUNK_SIZE
        or isinstance(total_chunks, bool) or not isinstance(total_chunks, int)
        or total_chunks != (expected_size + chunk_size - 1) // chunk_size
    ):
        raise UploadError("Upload session metadata has invalid size or chunk settings.")

    expected_sha256 = manifest.get("expected_sha256")
    if expected_sha256 is not None and (
        not isinstance(expected_sha256, str)
        or not re.fullmatch(r"[a-f0-9]{64}", expected_sha256)
    ):
        raise UploadError("Upload session metadata has an invalid expected SHA-256.")

    received = manifest.get("received_chunks")
    if not isinstance(received, dict):
        raise UploadError("Upload session chunk metadata is invalid.")
    for key, digest in received.items():
        if (
            not isinstance(key, str) or not key.isdigit()
            or str(int(key)) != key or not 0 <= int(key) < total_chunks
            or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
        ):
            raise UploadError("Upload session contains invalid received-chunk metadata.")

    status = manifest.get("status")
    if not isinstance(status, str) or status not in {"uploading", "completed"}:
        raise UploadError("Upload session has an invalid status.")
    if status == "completed":
        if (
            manifest.get("final_name") != f"{upload_id}_{filename}"
            or not isinstance(manifest.get("actual_sha256"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", manifest["actual_sha256"])
            or (
                expected_sha256 is not None
                and manifest["actual_sha256"] != expected_sha256
            )
            or len(received) != total_chunks
        ):
            raise UploadError("Completed upload metadata is incomplete or invalid.")
    return manifest


def _read_manifest(session_dir: Path) -> dict:
    path = session_dir / "manifest.json"
    if not path.is_file():
        raise UploadError("Upload session does not exist.")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise UploadError("Upload session metadata is unreadable.") from exc
    if not isinstance(manifest, dict):
        raise UploadError("Upload session metadata is invalid.")
    return _validate_manifest(manifest, session_dir)


def create_upload_session(
    root: str | Path,
    filename: str,
    expected_size: int,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    expected_sha256: str | None = None,
) -> dict:
    """Create an opaque upload session and return its required chunk count."""
    safe_name = _safe_filename(filename)
    if isinstance(expected_size, bool) or not isinstance(expected_size, int) or expected_size <= 0:
        raise UploadError("expected_size must be a positive integer.")
    if expected_size > MAX_UPLOAD_SIZE_BYTES:
        raise UploadError("Video exceeds the 4 GiB upload limit.")
    if (isinstance(chunk_size, bool) or not isinstance(chunk_size, int)
            or chunk_size <= 0 or chunk_size > MAX_CHUNK_SIZE):
        raise UploadError("chunk_size must be between 1 byte and 1 MiB.")
    if expected_sha256 is not None:
        if not isinstance(expected_sha256, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", expected_sha256):
            raise UploadError("expected_sha256 must be a 64-character SHA-256 hex digest.")

    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)
    upload_id = uuid.uuid4().hex
    session_dir = root_path / upload_id
    session_dir.mkdir(mode=0o700)
    manifest = {
        "upload_id": upload_id,
        "filename": safe_name,
        "expected_size": expected_size,
        "chunk_size": chunk_size,
        "total_chunks": (expected_size + chunk_size - 1) // chunk_size,
        "expected_sha256": expected_sha256.lower() if expected_sha256 else None,
        "received_chunks": {},
        "status": "uploading",
    }
    (session_dir / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True), encoding="utf-8"
    )
    return {
        "upload_id": upload_id,
        "filename": safe_name,
        "chunk_size": chunk_size,
        "total_chunks": manifest["total_chunks"],
        "status": manifest["status"],
    }


def _session_path(root: str | Path, upload_id: str) -> Path:
    if not isinstance(upload_id, str) or not re.fullmatch(r"[a-f0-9]{32}", upload_id):
        raise UploadError("Invalid upload ID.")
    return Path(root) / upload_id


def receive_upload_chunk(
    root: str | Path, upload_id: str, chunk_index: int, data: bytes
) -> dict:
    """Write a chunk atomically; identical retries are accepted, conflicts rejected."""
    session_dir = _session_path(root, upload_id)
    manifest = _read_manifest(session_dir)
    if manifest.get("status") != "uploading":
        raise UploadError("Upload session is not accepting chunks.")
    total = manifest.get("total_chunks")
    if isinstance(chunk_index, bool) or not isinstance(chunk_index, int) or not 0 <= chunk_index < total:
        raise UploadError("Chunk index is outside the upload range.")
    if not isinstance(data, bytes) or not data:
        raise UploadError("Chunk data must not be empty.")
    expected_length = min(
        manifest["chunk_size"],
        manifest["expected_size"] - chunk_index * manifest["chunk_size"],
    )
    if len(data) != expected_length:
        raise UploadError(f"Chunk {chunk_index} must contain exactly {expected_length} bytes.")

    digest = hashlib.sha256(data).hexdigest()
    chunk_path = session_dir / f"chunk_{chunk_index:08d}.bin"
    existing = manifest["received_chunks"].get(str(chunk_index))
    if existing:
        if existing != digest or not chunk_path.is_file() or chunk_path.read_bytes() != data:
            raise UploadError("A different payload was already received for this chunk.")
        return {"received": chunk_index, "duplicate_retry": True}

    temp_path = chunk_path.with_suffix(".tmp")
    temp_path.write_bytes(data)
    os.replace(temp_path, chunk_path)
    manifest["received_chunks"][str(chunk_index)] = digest
    temp_manifest = session_dir / "manifest.tmp"
    temp_manifest.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    os.replace(temp_manifest, session_dir / "manifest.json")
    return {"received": chunk_index, "duplicate_retry": False}


def get_upload_status(root: str | Path, upload_id: str) -> dict:
    session_dir = _session_path(root, upload_id)
    manifest = _read_manifest(session_dir)
    received = sorted(int(key) for key in manifest["received_chunks"])
    missing = sorted(set(range(manifest["total_chunks"])) - set(received))
    return {
        "upload_id": upload_id,
        "filename": manifest["filename"],
        "status": manifest["status"],
        "total_chunks": manifest["total_chunks"],
        "received_chunks": received,
        "received_chunk_hashes": dict(manifest["received_chunks"]),
        "missing_chunks": missing,
        "received_bytes": sum(
            min(manifest["chunk_size"], manifest["expected_size"] - index * manifest["chunk_size"])
            for index in received
        ),
        "expected_size": manifest["expected_size"],
    }


def finalize_upload(
    root: str | Path,
    video_dir: str | Path,
    upload_id: str,
) -> dict:
    """Assemble only complete sessions, verify size/hash, and atomically publish."""
    session_dir = _session_path(root, upload_id)
    manifest = _read_manifest(session_dir)
    if manifest.get("status") == "completed":
        final_name = manifest.get("final_name")
        final_path = Path(video_dir) / final_name
        if final_path.is_file() and final_path.stat().st_size == manifest["expected_size"]:
            actual_sha256 = _sha256_file(final_path)
            if actual_sha256 == manifest.get("actual_sha256"):
                return {"filename": final_name, "size": manifest["expected_size"], "sha256": actual_sha256, "already_completed": True}
        raise UploadError("Completed upload output is missing or has changed.")

    status = get_upload_status(root, upload_id)
    if status["missing_chunks"]:
        raise UploadError(f"Upload is incomplete; missing chunks: {status['missing_chunks']}")

    video_root = Path(video_dir)
    video_root.mkdir(parents=True, exist_ok=True)
    final_name = f"{upload_id}_{manifest['filename']}"
    final_path = video_root / final_name
    temp_path = video_root / f".{upload_id}.assembling"
    digest = hashlib.sha256()
    total_size = 0
    try:
        with temp_path.open("wb") as output:
            for index in range(manifest["total_chunks"]):
                chunk_path = session_dir / f"chunk_{index:08d}.bin"
                data = chunk_path.read_bytes()
                expected_chunk_digest = manifest["received_chunks"].get(str(index))
                if hashlib.sha256(data).hexdigest() != expected_chunk_digest:
                    raise UploadError(f"Chunk {index} failed integrity verification.")
                output.write(data)
                digest.update(data)
                total_size += len(data)
            output.flush()
            os.fsync(output.fileno())
        if total_size != manifest["expected_size"]:
            raise UploadError("Assembled video size does not match the declared size.")
        actual_sha256 = digest.hexdigest()
        expected_sha256 = manifest.get("expected_sha256")
        if expected_sha256 and actual_sha256 != expected_sha256:
            raise UploadError("Assembled video SHA-256 does not match the expected digest.")
        os.replace(temp_path, final_path)
    except OSError as error:
        temp_path.unlink(missing_ok=True)
        raise UploadError(
            "A received upload chunk is missing or unreadable; start a fresh upload."
        ) from error
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise

    manifest["status"] = "completed"
    manifest["final_name"] = final_name
    manifest["actual_sha256"] = actual_sha256
    temp_manifest = session_dir / "manifest.tmp"
    temp_manifest.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    os.replace(temp_manifest, session_dir / "manifest.json")
    return {"filename": final_name, "size": total_size, "sha256": actual_sha256, "already_completed": False}
