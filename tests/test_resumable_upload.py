import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from resumable_upload import (
    MAX_UPLOAD_SIZE_BYTES,
    UploadError,
    create_upload_session,
    finalize_upload,
    get_upload_status,
    receive_upload_chunk,
)


class ResumableUploadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "sessions"
        self.videos = Path(self.temp.name) / "videos"

    def make_session(self, data=b"abcdefghij", chunk_size=4):
        return create_upload_session(
            self.root,
            "teacher lesson.mp4",
            len(data),
            chunk_size=chunk_size,
            expected_sha256=hashlib.sha256(data).hexdigest(),
        ), data

    def test_upload_rejects_size_and_chunk_limit_bypasses(self):
        with self.assertRaisesRegex(UploadError, "4 GiB"):
            create_upload_session(
                self.root, "too-large.mp4", MAX_UPLOAD_SIZE_BYTES + 1
            )
        with self.assertRaisesRegex(UploadError, "1 MiB"):
            create_upload_session(
                self.root, "oversized-chunk.mp4", 10, chunk_size=1024 * 1024 + 1
            )

    def test_upload_can_resume_using_status_and_missing_chunks(self):
        session, data = self.make_session()
        receive_upload_chunk(self.root, session["upload_id"], 2, data[8:])
        receive_upload_chunk(self.root, session["upload_id"], 0, data[:4])
        status = get_upload_status(self.root, session["upload_id"])
        self.assertEqual(status["received_chunks"], [0, 2])
        self.assertEqual(
            status["received_chunk_hashes"],
            {
                "0": hashlib.sha256(data[:4]).hexdigest(),
                "2": hashlib.sha256(data[8:]).hexdigest(),
            },
        )
        self.assertEqual(status["missing_chunks"], [1])
        receive_upload_chunk(self.root, session["upload_id"], 1, data[4:8])
        result = finalize_upload(self.root, self.videos, session["upload_id"])
        self.assertEqual((self.videos / result["filename"]).read_bytes(), data)
        self.assertEqual(result["size"], len(data))

    def test_identical_chunk_retry_is_idempotent(self):
        session, data = self.make_session()
        first = receive_upload_chunk(self.root, session["upload_id"], 0, data[:4])
        retry = receive_upload_chunk(self.root, session["upload_id"], 0, data[:4])
        self.assertFalse(first["duplicate_retry"])
        self.assertTrue(retry["duplicate_retry"])

    def test_conflicting_chunk_retry_is_rejected(self):
        session, data = self.make_session()
        receive_upload_chunk(self.root, session["upload_id"], 0, data[:4])
        with self.assertRaises(UploadError):
            receive_upload_chunk(self.root, session["upload_id"], 0, b"xxxx")

    def test_wrong_chunk_length_is_rejected(self):
        session, _ = self.make_session()
        with self.assertRaises(UploadError):
            receive_upload_chunk(self.root, session["upload_id"], 0, b"short")

    def test_finalize_rejects_missing_chunks(self):
        session, data = self.make_session()
        receive_upload_chunk(self.root, session["upload_id"], 0, data[:4])
        with self.assertRaises(UploadError):
            finalize_upload(self.root, self.videos, session["upload_id"])

    def test_finalize_returns_upload_error_when_received_chunk_file_is_missing(self):
        session, data = self.make_session()
        receive_upload_chunk(self.root, session["upload_id"], 0, data[:4])
        receive_upload_chunk(self.root, session["upload_id"], 1, data[4:8])
        receive_upload_chunk(self.root, session["upload_id"], 2, data[8:])
        chunk_path = self.root / session["upload_id"] / "chunk_00000001.bin"
        chunk_path.unlink()
        with self.assertRaisesRegex(UploadError, "chunk is missing or unreadable"):
            finalize_upload(self.root, self.videos, session["upload_id"])
        self.assertFalse(list(self.videos.glob("*.mp4")) if self.videos.exists() else [])
        self.assertFalse((self.videos / f".{session['upload_id']}.assembling").exists())

    def test_finalize_rejects_tampered_received_chunk(self):
        session, data = self.make_session()
        receive_upload_chunk(self.root, session["upload_id"], 0, data[:4])
        receive_upload_chunk(self.root, session["upload_id"], 1, data[4:8])
        receive_upload_chunk(self.root, session["upload_id"], 2, data[8:])
        chunk_path = self.root / session["upload_id"] / "chunk_00000001.bin"
        chunk_path.write_bytes(b"XXXX")
        with self.assertRaisesRegex(UploadError, "failed integrity verification"):
            finalize_upload(self.root, self.videos, session["upload_id"])
        self.assertFalse(list(self.videos.glob("*.mp4")) if self.videos.exists() else [])

    def test_finalize_rejects_wrong_expected_hash(self):
        session = create_upload_session(
            self.root, "teacher.mp4", 4, chunk_size=4, expected_sha256="0" * 64
        )
        receive_upload_chunk(self.root, session["upload_id"], 0, b"data")
        with self.assertRaises(UploadError):
            finalize_upload(self.root, self.videos, session["upload_id"])
        self.assertFalse(list(self.videos.glob("*.mp4")) if self.videos.exists() else [])

    def test_filename_path_traversal_is_removed(self):
        session = create_upload_session(self.root, "../../lesson.mp4", 4, chunk_size=4)
        self.assertEqual(session["filename"], "lesson.mp4")

    def test_unsupported_file_type_is_rejected(self):
        with self.assertRaises(UploadError):
            create_upload_session(self.root, "notes.txt", 4)

    def test_invalid_upload_id_is_rejected(self):
        with self.assertRaises(UploadError):
            get_upload_status(self.root, "../escape")

    def test_completed_finalize_detects_same_size_output_tampering(self):
        session, data = self.make_session()
        for index, start in enumerate(range(0, len(data), 4)):
            receive_upload_chunk(
                self.root, session["upload_id"], index, data[start:start + 4]
            )
        result = finalize_upload(self.root, self.videos, session["upload_id"])
        output = self.videos / result["filename"]
        output.write_bytes(b"XXXXXXXXXX")  # Same size, different content.
        with self.assertRaises(UploadError):
            finalize_upload(self.root, self.videos, session["upload_id"])

    def test_completed_manifest_rejects_tampered_final_name(self):
        session, data = self.make_session()
        for index, start in enumerate(range(0, len(data), 4)):
            receive_upload_chunk(
                self.root, session["upload_id"], index, data[start:start + 4]
            )
        finalize_upload(self.root, self.videos, session["upload_id"])
        manifest_path = self.root / session["upload_id"] / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["final_name"] = "../outside.mp4"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(UploadError, "incomplete or invalid"):
            get_upload_status(self.root, session["upload_id"])

    def test_completed_manifest_rejects_digest_mismatch_with_expected_hash(self):
        session, data = self.make_session()
        for index, start in enumerate(range(0, len(data), 4)):
            receive_upload_chunk(
                self.root, session["upload_id"], index, data[start:start + 4]
            )
        finalize_upload(self.root, self.videos, session["upload_id"])
        manifest_path = self.root / session["upload_id"] / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["actual_sha256"] = "0" * 64
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(UploadError, "incomplete or invalid"):
            get_upload_status(self.root, session["upload_id"])

    def test_corrupt_manifest_chunk_count_is_rejected_cleanly(self):
        session, _ = self.make_session()
        manifest_path = self.root / session["upload_id"] / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["total_chunks"] = 999
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(UploadError, "invalid size or chunk settings"):
            get_upload_status(self.root, session["upload_id"])

    def test_corrupt_manifest_chunk_digest_is_rejected_cleanly(self):
        session, data = self.make_session()
        receive_upload_chunk(self.root, session["upload_id"], 0, data[:4])
        manifest_path = self.root / session["upload_id"] / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["received_chunks"]["0"] = "not-a-digest"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(UploadError, "invalid received-chunk metadata"):
            get_upload_status(self.root, session["upload_id"])

    def test_corrupt_manifest_status_type_is_rejected_cleanly(self):
        session, _ = self.make_session()
        manifest_path = self.root / session["upload_id"] / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["status"] = []
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(UploadError, "invalid status"):
            get_upload_status(self.root, session["upload_id"])

    def test_completed_finalize_is_idempotent(self):
        session, data = self.make_session()
        for index, start in enumerate(range(0, len(data), 4)):
            receive_upload_chunk(
                self.root, session["upload_id"], index, data[start:start + 4]
            )
        first = finalize_upload(self.root, self.videos, session["upload_id"])
        second = finalize_upload(self.root, self.videos, session["upload_id"])
        self.assertFalse(first["already_completed"])
        self.assertTrue(second["already_completed"])
        self.assertEqual(first["filename"], second["filename"])


if __name__ == "__main__":
    unittest.main()
