
import sqlite3
import json
import math
import os
from datetime import datetime, timezone


DB_NAME = "trading_ai_memory.db"


def _is_finite_nonnegative_number(value):
    """Check evidence timestamps without letting huge integers raise OverflowError."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value) and value >= 0
    except (OverflowError, TypeError, ValueError):
        return False


def _has_valid_source_span(evidence):
    if not isinstance(evidence, dict):
        return False
    start = evidence.get("start")
    end = evidence.get("end")
    return (
        _is_finite_nonnegative_number(start)
        and _is_finite_nonnegative_number(end)
        and end > start
    )


def connect_db():
    connection = sqlite3.connect(DB_NAME)
    # SQLite does not enforce declared foreign keys unless enabled per connection.
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    connection = connect_db()
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lesson_name TEXT NOT NULL,
            transcript TEXT,
            video_info TEXT,
            frames TEXT,
            processing_job_id TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Add a stable job key to make final lesson persistence safe to retry.
    lesson_columns = {
        row[1] for row in cursor.execute("PRAGMA table_info(lessons)").fetchall()
    }
    if "processing_job_id" not in lesson_columns:
        cursor.execute("ALTER TABLE lessons ADD COLUMN processing_job_id TEXT")
    cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_lessons_processing_job
        ON lessons(processing_job_id)
        WHERE processing_job_id IS NOT NULL
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS trading_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rule_name TEXT NOT NULL,
            rule_description TEXT NOT NULL,
            source_lesson_id INTEGER,
            verified INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(source_lesson_id) REFERENCES lessons(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS trading_rule_evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trading_rule_id INTEGER NOT NULL,
            source_lesson_id INTEGER NOT NULL,
            evidence_json TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(trading_rule_id) REFERENCES trading_rules(id),
            FOREIGN KEY(source_lesson_id) REFERENCES lessons(id)
        )
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_rule_evidence_rule
        ON trading_rule_evidence(trading_rule_id)
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS rule_candidates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_lesson_id INTEGER NOT NULL,
            rule_text TEXT NOT NULL,
            normalized_text TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending', 'approved', 'rejected', 'duplicate')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(source_lesson_id) REFERENCES lessons(id),
            UNIQUE(source_lesson_id, normalized_text)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS rule_candidate_review_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            candidate_id INTEGER NOT NULL,
            source_lesson_id INTEGER NOT NULL,
            decision TEXT NOT NULL CHECK(
                decision IN ('approved', 'duplicate', 'rejected')
            ),
            rule_text_snapshot TEXT NOT NULL,
            evidence_snapshot_json TEXT NOT NULL,
            trading_rule_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(candidate_id) REFERENCES rule_candidates(id),
            FOREIGN KEY(source_lesson_id) REFERENCES lessons(id),
            FOREIGN KEY(trading_rule_id) REFERENCES trading_rules(id)
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_candidate_review_events_candidate
        ON rule_candidate_review_events(candidate_id, id)
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS strategy_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_rule_id INTEGER,
            source_lesson_id INTEGER NOT NULL,
            source_rule_text TEXT NOT NULL,
            normalized_text TEXT NOT NULL,
            structured_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending', 'approved', 'rejected', 'excluded')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(source_rule_id) REFERENCES trading_rules(id),
            FOREIGN KEY(source_lesson_id) REFERENCES lessons(id),
            UNIQUE(source_lesson_id, normalized_text)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS strategy_relationships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_strategy_id INTEGER NOT NULL,
            target_strategy_id INTEGER NOT NULL,
            relation_type TEXT NOT NULL CHECK(
                relation_type IN (
                    'prerequisite', 'confirmation', 'continuation',
                    'invalidation', 'alternative', 'contradicts'
                )
            ),
            relationship_text TEXT NOT NULL,
            source_lesson_id INTEGER NOT NULL,
            evidence_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending', 'approved', 'rejected')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(source_strategy_id) REFERENCES strategy_records(id),
            FOREIGN KEY(target_strategy_id) REFERENCES strategy_records(id),
            FOREIGN KEY(source_lesson_id) REFERENCES lessons(id),
            CHECK(source_strategy_id != target_strategy_id),
            UNIQUE(
                source_strategy_id, target_strategy_id,
                relation_type, source_lesson_id
            )
        )
    """)

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_strategy_relationship_source
        ON strategy_relationships(source_strategy_id)
    """)

    # Preserve source links for rules created before detailed evidence tracking.
    # This does not pretend that old transcript or chart evidence was captured.
    legacy_evidence = {
        "legacy_source_link_only": True,
        "note": (
            "Original source lesson link retained from an older database version; "
            "detailed transcript and chart evidence was not captured."
        ),
        "related_frames": [],
        "occurrences": []
    }
    cursor.execute("""
        INSERT INTO trading_rule_evidence
        (trading_rule_id, source_lesson_id, evidence_json)
        SELECT rules.id, rules.source_lesson_id, ?
        FROM trading_rules AS rules
        WHERE rules.source_lesson_id IS NOT NULL
          AND NOT EXISTS (
              SELECT 1
              FROM trading_rule_evidence AS evidence
              WHERE evidence.trading_rule_id = rules.id
                AND evidence.source_lesson_id = rules.source_lesson_id
          )
    """, (json.dumps(legacy_evidence, ensure_ascii=False),))

    connection.commit()
    connection.close()

    print("Trading AI Database Ready!")


def save_lesson(lesson_name, transcript, video_info, frames):
    connection = connect_db()
    cursor = connection.cursor()

    # This legacy entry point does not establish a trusted market label.
    # Ignore any caller-supplied confirmation marker so it cannot bypass the
    # explicit market validation in save_lesson_with_rules().
    safe_video_info = dict(video_info) if isinstance(video_info, dict) else video_info
    if isinstance(safe_video_info, dict):
        safe_video_info.pop("market_type_explicitly_confirmed", None)

    cursor.execute("""
        INSERT INTO lessons
        (lesson_name, transcript, video_info, frames)
        VALUES (?, ?, ?, ?)
    """, (
        lesson_name,
        json.dumps(transcript, ensure_ascii=False),
        json.dumps(safe_video_info, ensure_ascii=False),
        json.dumps(frames, ensure_ascii=False)
    ))

    lesson_id = cursor.lastrowid

    connection.commit()
    connection.close()

    return lesson_id


def get_lesson_evidence(lesson_id):
    """Return the saved transcript, frames, and metadata for evidence review."""
    if isinstance(lesson_id, bool) or not isinstance(lesson_id, int) or lesson_id <= 0:
        return None

    connection = connect_db()
    try:
        cursor = connection.cursor()
        cursor.execute("""
            SELECT transcript, frames, video_info
            FROM lessons
            WHERE id = ?
        """, (lesson_id,))
        row = cursor.fetchone()
        if row is None:
            return None

        parsed = []
        for value, expected_type in zip(row, (list, list, dict)):
            try:
                item = json.loads(value) if value else expected_type()
            except (TypeError, json.JSONDecodeError):
                item = expected_type()
            if not isinstance(item, expected_type):
                item = expected_type()
            parsed.append(item)

        return {
            "transcript": parsed[0],
            "frames": parsed[1],
            "video_info": parsed[2],
        }
    finally:
        connection.close()




def update_lesson_transcript(
    lesson_id,
    transcript,
    expected_original_video_path,
    expected_existing_segment_count,
):
    """Replace only a reviewed lesson transcript after strict source/staleness checks."""
    if isinstance(lesson_id, bool) or not isinstance(lesson_id, int) or lesson_id <= 0:
        raise ValueError("lesson_id must be a positive integer")
    if not isinstance(expected_original_video_path, str) or not expected_original_video_path.strip():
        raise ValueError("expected_original_video_path must be a non-empty string")
    if (
        isinstance(expected_existing_segment_count, bool)
        or not isinstance(expected_existing_segment_count, int)
        or expected_existing_segment_count < 0
    ):
        raise ValueError("expected_existing_segment_count must be a non-negative integer")
    if not isinstance(transcript, list) or not transcript:
        raise ValueError("transcript must be a non-empty list")

    for index, segment in enumerate(transcript):
        if not isinstance(segment, dict):
            raise ValueError(f"transcript segment {index} must be a dictionary")
        start, end, text = segment.get("start"), segment.get("end"), segment.get("text")
        if (
            not _is_finite_nonnegative_number(start)
            or not _is_finite_nonnegative_number(end)
            or end <= start
            or not isinstance(text, str)
            or not text.strip()
        ):
            raise ValueError(f"transcript segment {index} has invalid timing or text")

    connection = connect_db()
    try:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT transcript, video_info FROM lessons WHERE id = ?",
            (lesson_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return False

        try:
            current_transcript = json.loads(row[0]) if row[0] else []
            video_info = json.loads(row[1]) if row[1] else {}
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("existing lesson data is not valid JSON") from exc
        if not isinstance(current_transcript, list) or not isinstance(video_info, dict):
            raise ValueError("existing lesson data has an unexpected format")
        if len(current_transcript) != expected_existing_segment_count:
            raise ValueError("existing transcript segment count changed; refusing overwrite")

        artifacts = video_info.get("lesson_artifacts")
        if not isinstance(artifacts, dict):
            raise ValueError("lesson has no verified source-media metadata")
        if artifacts.get("original_video_path") != expected_original_video_path:
            raise ValueError("source video path does not match; refusing transcript update")
        if video_info.get("transcription_review_status") != "reviewed_against_audio":
            raise ValueError("transcript has not been marked reviewed against source audio")

        cursor.execute(
            "UPDATE lessons SET transcript = ? WHERE id = ?",
            (json.dumps(transcript, ensure_ascii=False, allow_nan=False), lesson_id),
        )
        connection.commit()
        return cursor.rowcount == 1
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def update_lesson_artifacts(lesson_id, video_info_updates, frames):
    """Attach recovered source-media artifacts without changing transcript or rules."""
    if isinstance(lesson_id, bool) or not isinstance(lesson_id, int) or lesson_id <= 0:
        raise ValueError("lesson_id must be a positive integer")
    if not isinstance(video_info_updates, dict):
        raise TypeError("video_info_updates must be a dictionary")
    if not isinstance(frames, list) or not frames:
        raise ValueError("frames must be a non-empty list")

    connection = connect_db()
    try:
        cursor = connection.cursor()
        cursor.execute("SELECT video_info FROM lessons WHERE id = ?", (lesson_id,))
        row = cursor.fetchone()
        if row is None:
            return False
        try:
            video_info = json.loads(row[0]) if row[0] else {}
        except (TypeError, json.JSONDecodeError):
            video_info = {}
        if not isinstance(video_info, dict):
            video_info = {}
        # Recovery may attach media metadata, but it must never reclassify the
        # source market or forge the reserved confirmation marker.
        if (
            "market_type" in video_info_updates
            and video_info_updates["market_type"] != video_info.get("market_type")
        ):
            raise ValueError("source market_type is immutable after lesson ingestion")
        artifacts = video_info.get("lesson_artifacts", {})
        if not isinstance(artifacts, dict):
            artifacts = {}
        artifacts.update(video_info_updates.get("lesson_artifacts", {}))
        video_info.update({
            key: value for key, value in video_info_updates.items()
            if key not in ("lesson_artifacts", "market_type_explicitly_confirmed")
        })
        video_info["lesson_artifacts"] = artifacts
        cursor.execute(
            "UPDATE lessons SET video_info = ?, frames = ? WHERE id = ?",
            (
                json.dumps(video_info, ensure_ascii=False, allow_nan=False),
                json.dumps(frames, ensure_ascii=False, allow_nan=False),
                lesson_id,
            ),
        )
        connection.commit()
        return cursor.rowcount == 1
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def set_transcription_review_status(lesson_id, reviewed_against_audio):
    """Persist an explicit human decision after listening to the source audio."""
    if isinstance(lesson_id, bool) or not isinstance(lesson_id, int) or lesson_id <= 0:
        raise ValueError("lesson_id must be a positive integer")
    if not isinstance(reviewed_against_audio, bool):
        raise TypeError("reviewed_against_audio must be a boolean")

    connection = connect_db()
    try:
        cursor = connection.cursor()
        cursor.execute("SELECT video_info FROM lessons WHERE id = ?", (lesson_id,))
        row = cursor.fetchone()
        if row is None:
            return False
        try:
            video_info = json.loads(row[0]) if row[0] else {}
        except (TypeError, json.JSONDecodeError):
            video_info = {}
        if not isinstance(video_info, dict):
            video_info = {}
        if reviewed_against_audio:
            artifacts = video_info.get("lesson_artifacts", {})
            audio_path = artifacts.get("audio_path") if isinstance(artifacts, dict) else None
            if not isinstance(audio_path, str) or not audio_path.strip() or not os.path.isfile(audio_path):
                raise ValueError("cannot confirm transcript review without accessible source audio")
        video_info["transcription_review_status"] = (
            "reviewed_against_audio"
            if reviewed_against_audio
            else "needs_audio_review"
        )
        cursor.execute(
            "UPDATE lessons SET video_info = ? WHERE id = ?",
            (json.dumps(video_info, ensure_ascii=False, allow_nan=False), lesson_id),
        )
        connection.commit()
        return cursor.rowcount == 1
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()



def get_lesson_id_by_processing_job_id(processing_job_id):
    """Return the persisted lesson ID for a processing job, or None."""
    if not isinstance(processing_job_id, str) or not processing_job_id.strip():
        raise ValueError("processing_job_id must be a non-empty string")

    connection = connect_db()
    try:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT id FROM lessons WHERE processing_job_id = ?",
            (processing_job_id,),
        )
        row = cursor.fetchone()
        return row[0] if row is not None else None
    finally:
        connection.close()


def get_all_lessons():
    connection = connect_db()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT id, lesson_name, created_at
        FROM lessons
        ORDER BY id DESC
    """)

    lessons = cursor.fetchall()
    connection.close()

    return lessons


if __name__ == "__main__":
    initialize_database()


def _save_rule_evidence(cursor, rule_id, lesson_id, rule):
    """Save at most one evidence record per rule and source lesson."""
    cursor.execute("""
        SELECT 1 FROM trading_rule_evidence
        WHERE trading_rule_id = ? AND source_lesson_id = ?
        LIMIT 1
    """, (rule_id, lesson_id))
    if cursor.fetchone():
        return False

    occurrences = rule.get("occurrences", [])
    first_context = ""
    if isinstance(occurrences, list):
        first_context = next((
            item.get("transcript_context", "")
            for item in occurrences
            if isinstance(item, dict)
            and isinstance(item.get("transcript_context"), str)
            and item.get("transcript_context").strip()
        ), "")
    source_excerpt = first_context or rule.get("source_excerpt") or ""
    evidence = {
        "start": rule.get("start"),
        "end": rule.get("end"),
        "source_excerpt": source_excerpt,
        "source_segment_index": rule.get("source_segment_index"),
        "sentence_index": rule.get("sentence_index"),
        "related_frames": rule.get("related_frames", []),
        "occurrences": rule.get("occurrences", [])
    }
    review_attestation = rule.get("review_attestation")
    if isinstance(review_attestation, dict):
        evidence["review_attestation"] = dict(review_attestation)
    cursor.execute("""
        INSERT INTO trading_rule_evidence
        (trading_rule_id, source_lesson_id, evidence_json)
        VALUES (?, ?, ?)
    """, (rule_id, lesson_id, json.dumps(evidence, ensure_ascii=False)))
    return True


def save_trading_rules(rules, lesson_id):
    connection = connect_db()
    saved_count = 0
    duplicate_count = 0

    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute("SELECT video_info FROM lessons WHERE id = ?", (lesson_id,))
            source_lesson = cursor.fetchone()
            if source_lesson is None:
                raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")
            try:
                source_info = json.loads(source_lesson[0]) if source_lesson[0] else {}
            except (TypeError, json.JSONDecodeError):
                source_info = {}
            if (
                not isinstance(source_info, dict)
                or source_info.get("market_type") != "binary_options_live"
                or source_info.get("market_type_explicitly_confirmed") is not True
            ):
                print("Strong rule save blocked: source must be explicitly confirmed Live Binary Options.")
                return

            cursor.execute("SELECT id, rule_description FROM trading_rules")
            existing_rules = {
                " ".join(row[1].casefold().split()): row[0]
                for row in cursor.fetchall()
            }

            for rule in rules if isinstance(rules, list) else []:
                if not isinstance(rule, dict) or rule.get("confidence_level") != "strong":
                    continue

                rule_text = rule["rule_text"]
                if not isinstance(rule_text, str) or not rule_text.strip():
                    continue
                normalized = " ".join(rule_text.casefold().split())

                if normalized in existing_rules:
                    duplicate_count += 1
                    rule_id = existing_rules[normalized]
                else:
                    cursor.execute("""
                        INSERT INTO trading_rules
                        (rule_name, rule_description, source_lesson_id, verified)
                        VALUES (?, ?, ?, ?)
                    """, (rule_text[:100], rule_text, lesson_id, 0))
                    rule_id = cursor.lastrowid
                    existing_rules[normalized] = rule_id
                    saved_count += 1

                _save_rule_evidence(cursor, rule_id, lesson_id, rule)
    finally:
        connection.close()

    print(f"Strong Trading Rules Saved: {saved_count}")
    print(f"Duplicate Rules Skipped: {duplicate_count}")

def save_lesson_with_rules(lesson_name, transcript, video_info, frames, rules, market_type=None, processing_job_id=None):
    """Atomically save a lesson, rule candidates, and structured strategy records.

    market_type is explicit source metadata: binary_options_live, forex, otc, or None when unknown.
    Forex-source observations remain pending and are never auto-promoted to Binary Options rules.
    """
    if market_type is not None:
        if not isinstance(market_type, str):
            raise ValueError("market_type must be binary_options_live, forex, otc, or None")
        market_type = market_type.casefold().strip()
        if market_type not in ("binary_options_live", "forex", "otc"):
            raise ValueError("market_type must be binary_options_live, forex, otc, or None")

    # If the video metadata itself declares a market, it must agree with the
    # explicit ingestion label. Never let a Live Binary Options argument override OTC/unknown
    # source metadata and promote its rules into the Live Binary Options library.
    if isinstance(video_info, dict) and "market_type" in video_info:
        source_market = video_info.get("market_type")
        if not isinstance(source_market, str):
            raise ValueError(
                "video_info.market_type must be binary_options_live, forex, otc, or unknown"
            )
        source_market = source_market.casefold().strip()
        if source_market in ("binary_options_live", "forex", "otc"):
            if market_type != source_market:
                raise ValueError(
                    "market_type conflicts with video_info.market_type; "
                    "resolve the source market before saving lesson rules"
                )
        elif source_market == "unknown":
            if market_type is not None:
                raise ValueError(
                    "market_type conflicts with unknown video_info.market_type; "
                    "resolve the source market before saving lesson rules"
                )
        else:
            raise ValueError(
                "video_info.market_type must be binary_options_live, otc, or unknown"
            )

    connection = connect_db()
    saved_count = 0
    duplicate_count = 0

    try:
        cursor = connection.cursor()
        if processing_job_id is not None:
            if not isinstance(processing_job_id, str) or not processing_job_id.strip():
                raise ValueError("processing_job_id must be a non-empty string")
            cursor.execute(
                "SELECT id FROM lessons WHERE processing_job_id = ?",
                (processing_job_id,),
            )
            existing_lesson = cursor.fetchone()
            if existing_lesson is not None:
                connection.commit()
                return existing_lesson[0]
        persisted_video_info = (
            dict(video_info) if isinstance(video_info, dict) else video_info
        )
        if isinstance(persisted_video_info, dict):
            # This reserved marker is written only after the explicit argument
            # and source metadata have passed the consistency checks above.
            persisted_video_info.pop("market_type_explicitly_confirmed", None)
            persisted_video_info["market_type_explicitly_confirmed"] = (
                market_type in ("binary_options_live", "forex", "otc")
            )

        cursor.execute("""
            INSERT INTO lessons
            (lesson_name, transcript, video_info, frames, processing_job_id)
            VALUES (?, ?, ?, ?, ?)
        """, (
            lesson_name,
            json.dumps(transcript, ensure_ascii=False),
            json.dumps(persisted_video_info, ensure_ascii=False),
            json.dumps(frames, ensure_ascii=False),
            processing_job_id
        ))
        lesson_id = cursor.lastrowid

        cursor.execute("SELECT id, rule_description FROM trading_rules")
        existing_rules = {
            " ".join(row[1].casefold().split()): row[0]
            for row in cursor.fetchall()
        }

        # Strong candidates may enter the rule library only when the source
        # market is explicitly confirmed as normal Live Binary Options. Unknown market context
        # stays pending in strategy_records and must never be auto-promoted.
        for rule in rules if isinstance(rules, list) and market_type == "binary_options_live" else []:
            if not isinstance(rule, dict) or rule.get("confidence_level") != "strong":
                continue

            rule_text = rule["rule_text"]
            if not isinstance(rule_text, str) or not rule_text.strip():
                continue
            normalized = " ".join(rule_text.casefold().split())

            if normalized in existing_rules:
                duplicate_count += 1
                rule_id = existing_rules[normalized]
            else:
                cursor.execute("""
                    INSERT INTO trading_rules
                    (rule_name, rule_description, source_lesson_id, verified)
                    VALUES (?, ?, ?, ?)
                """, (rule_text[:100], rule_text, lesson_id, 0))
                rule_id = cursor.lastrowid
                existing_rules[normalized] = rule_id
                saved_count += 1

            _save_rule_evidence(cursor, rule_id, lesson_id, rule)

        review_saved = 0
        for rule in rules if isinstance(rules, list) and market_type != "otc" else []:
            if not isinstance(rule, dict) or rule.get("confidence_level") != "review":
                continue

            rule_text = rule.get("rule_text")
            if not isinstance(rule_text, str) or not rule_text.strip():
                continue
            normalized = " ".join(rule_text.casefold().split())
            evidence = {
                "start": rule.get("start"),
                "end": rule.get("end"),
                "source_excerpt": rule.get("source_excerpt"),
                "source_segment_index": rule.get("source_segment_index"),
                "sentence_index": rule.get("sentence_index"),
                "timestamp_precision": rule.get("timestamp_precision", "unknown"),
                "related_frames": rule.get("related_frames", []),
                "occurrences": rule.get("occurrences", [])
            }
            cursor.execute("""
                INSERT OR IGNORE INTO rule_candidates
                (source_lesson_id, rule_text, normalized_text, evidence_json)
                VALUES (?, ?, ?, ?)
            """, (
                lesson_id,
                rule_text,
                normalized,
                json.dumps(evidence, ensure_ascii=False)
            ))
            review_saved += cursor.rowcount

        # Create a structured record for every extracted candidate. Unknown
        # market context remains pending; OTC records are archived as excluded.
        from strategy_understanding import build_strategy_record

        for rule in rules if isinstance(rules, list) else []:
            if not isinstance(rule, dict):
                continue
            rule_text = rule.get("rule_text")
            if not isinstance(rule_text, str) or not rule_text.strip():
                continue

            strategy_input = dict(rule)
            strategy_input["source_lesson_id"] = lesson_id
            if rule.get("confidence_level") == "strong" and market_type != "otc":
                normalized_rule_text = " ".join(rule_text.casefold().split())
                strategy_input["source_rule_id"] = existing_rules.get(normalized_rule_text)
            else:
                strategy_input["source_rule_id"] = None
            strategy_record = build_strategy_record(
                strategy_input,
                market_type=market_type,
            )
            eligible = strategy_record["eligible_for_strategy_learning"]
            human_verified = strategy_record["human_verified"]
            strategy_status = (
                "excluded" if eligible is False
                else "approved" if eligible is True and human_verified
                else "pending"
            )
            normalized_strategy_text = " ".join(
                strategy_record["source_rule_text"].casefold().split()
            )
            cursor.execute("""
                INSERT OR IGNORE INTO strategy_records
                (source_rule_id, source_lesson_id, source_rule_text,
                 normalized_text, structured_json, status)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                strategy_record.get("source_rule_id"),
                lesson_id,
                strategy_record["source_rule_text"],
                normalized_strategy_text,
                json.dumps(strategy_record, ensure_ascii=False, allow_nan=False),
                strategy_status,
            ))

        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    print(f"Strong Trading Rules Saved: {saved_count}")
    print(f"Duplicate Rules Skipped: {duplicate_count}")
    print(f"Review Candidates Saved: {review_saved}")
    return lesson_id


def save_review_candidates(
    candidates,
    lesson_id,
    expected_transcript_segment_count,
):
    """Idempotently save transcript-grounded Review candidates as pending only."""
    if isinstance(lesson_id, bool) or not isinstance(lesson_id, int) or lesson_id <= 0:
        raise ValueError("lesson_id must be a positive integer")
    if (
        isinstance(expected_transcript_segment_count, bool)
        or not isinstance(expected_transcript_segment_count, int)
        or expected_transcript_segment_count <= 0
    ):
        raise ValueError("expected_transcript_segment_count must be a positive integer")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("candidates must be a non-empty list")

    connection = connect_db()
    results = []
    try:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT transcript, video_info FROM lessons WHERE id = ?",
            (lesson_id,),
        )
        lesson = cursor.fetchone()
        if lesson is None:
            return []
        try:
            transcript = json.loads(lesson[0]) if lesson[0] else []
            video_info = json.loads(lesson[1]) if lesson[1] else {}
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("lesson source data is not valid JSON") from exc
        if not isinstance(transcript, list) or len(transcript) != expected_transcript_segment_count:
            raise ValueError("transcript segment count changed; refusing candidate save")
        if (
            not isinstance(video_info, dict)
            or video_info.get("transcription_review_status") != "reviewed_against_audio"
        ):
            raise ValueError("source transcript has not been reviewed against audio")

        prepared = []
        for index, candidate in enumerate(candidates):
            if not isinstance(candidate, dict):
                raise ValueError(f"candidate {index} must be a dictionary")
            rule_text = candidate.get("rule_text")
            if (
                candidate.get("confidence_level") != "review"
                or not isinstance(rule_text, str)
                or len(rule_text.strip()) < 15
            ):
                raise ValueError(f"candidate {index} must be a non-empty Review candidate")
            normalized = " ".join(rule_text.casefold().split())
            if not normalized:
                raise ValueError(f"candidate {index} has empty normalized text")

            occurrences = candidate.get("occurrences")
            if not isinstance(occurrences, list) or not occurrences:
                occurrences = [{
                    "start": candidate.get("start"),
                    "end": candidate.get("end"),
                    "source_segment_index": candidate.get("source_segment_index"),
                    "sentence_index": candidate.get("sentence_index"),
                    "related_frames": candidate.get("related_frames", []),
                }]
            clean_occurrences = []
            for occurrence in occurrences:
                if not isinstance(occurrence, dict) or not _has_valid_source_span(occurrence):
                    raise ValueError(f"candidate {index} has invalid occurrence timing")
                segment_index = occurrence.get("source_segment_index")
                if (
                    isinstance(segment_index, bool)
                    or not isinstance(segment_index, int)
                    or segment_index < 0
                    or segment_index >= len(transcript)
                ):
                    raise ValueError(f"candidate {index} has invalid source segment index")
                segment = transcript[segment_index]
                if not isinstance(segment, dict):
                    raise ValueError(f"candidate {index} source segment is invalid")
                clean_occurrences.append({
                    "start": occurrence["start"],
                    "end": occurrence["end"],
                    "source_segment_index": segment_index,
                    "sentence_index": occurrence.get("sentence_index"),
                    "timestamp_precision": occurrence.get(
                        "timestamp_precision", "unknown"
                    ),
                    "transcript_context": occurrence.get("transcript_context"),
                    "related_frames": [
                        frame for frame in occurrence.get("related_frames", [])
                        if isinstance(frame, dict)
                    ] if isinstance(occurrence.get("related_frames", []), list) else [],
                })

            evidence = {
                "start": candidate.get("start", clean_occurrences[0]["start"]),
                "end": candidate.get("end", clean_occurrences[0]["end"]),
                "source_segment_index": candidate.get(
                    "source_segment_index", clean_occurrences[0]["source_segment_index"]
                ),
                "sentence_index": candidate.get("sentence_index"),
                "timestamp_precision": candidate.get("timestamp_precision", "unknown"),
                "related_frames": candidate.get("related_frames", []),
                "occurrences": clean_occurrences,
                "review_only": True,
            }
            if not _has_valid_source_span(evidence):
                raise ValueError(f"candidate {index} has invalid primary timing")
            prepared.append((rule_text.strip(), normalized, evidence))

        for rule_text, normalized, evidence in prepared:
            cursor.execute("""
                INSERT OR IGNORE INTO rule_candidates
                (source_lesson_id, rule_text, normalized_text, evidence_json, status)
                VALUES (?, ?, ?, ?, 'pending')
            """, (
                lesson_id,
                rule_text,
                normalized,
                json.dumps(evidence, ensure_ascii=False, allow_nan=False),
            ))
            inserted = cursor.rowcount == 1
            cursor.execute("""
                SELECT id, status FROM rule_candidates
                WHERE source_lesson_id = ? AND normalized_text = ?
            """, (lesson_id, normalized))
            existing = cursor.fetchone()
            results.append({
                "id": existing[0],
                "status": existing[1],
                "inserted": inserted,
            })
        connection.commit()
        return results
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_pending_rule_candidates():
    """Return Review candidates with their source lesson and chart evidence."""
    connection = connect_db()
    try:
        cursor = connection.cursor()
        cursor.execute("""
            SELECT candidates.id, candidates.source_lesson_id,
                   lessons.lesson_name, candidates.rule_text,
                   candidates.evidence_json, candidates.created_at,
                   lessons.transcript, lessons.video_info
            FROM rule_candidates AS candidates
            JOIN lessons ON lessons.id = candidates.source_lesson_id
            WHERE candidates.status = 'pending'
            ORDER BY candidates.id
        """)
        rows = cursor.fetchall()
        results = []
        for row in rows:
            try:
                evidence = json.loads(row[4]) if row[4] else {}
            except (TypeError, json.JSONDecodeError):
                evidence = {}
            if not isinstance(evidence, dict):
                evidence = {}

            try:
                transcript = json.loads(row[6]) if row[6] else []
            except (TypeError, json.JSONDecodeError):
                transcript = []
            if not isinstance(transcript, list):
                transcript = []

            try:
                video_info = json.loads(row[7]) if row[7] else {}
            except (TypeError, json.JSONDecodeError):
                video_info = {}
            if not isinstance(video_info, dict):
                video_info = {}
            transcription_review_status = video_info.get(
                "transcription_review_status", "review_status_unknown"
            )

            # Normalize supplied frame metadata before the UI iterates it.
            if "related_frames" in evidence:
                related_frames = evidence.get("related_frames")
                if not isinstance(related_frames, list):
                    related_frames = []
                evidence["related_frames"] = [
                    frame for frame in related_frames
                    if isinstance(frame, dict)
                ]

            # Attach the original ASR segment as review context without
            # changing the immutable candidate text or stored evidence JSON.
            occurrences = evidence.get("occurrences") or [evidence]
            if not isinstance(occurrences, list):
                occurrences = [evidence]
            occurrences = [
                occurrence for occurrence in occurrences
                if isinstance(occurrence, dict)
            ]
            if "occurrences" in evidence:
                evidence["occurrences"] = occurrences
            for occurrence in occurrences:
                if (
                    "transcription_diagnostics" in occurrence
                    and not isinstance(occurrence["transcription_diagnostics"], dict)
                ):
                    occurrence["transcription_diagnostics"] = {}
                if "related_frames" in occurrence:
                    related_frames = occurrence.get("related_frames")
                    if not isinstance(related_frames, list):
                        related_frames = []
                    occurrence["related_frames"] = [
                        frame for frame in related_frames
                        if isinstance(frame, dict)
                    ]
                segment_index = occurrence.get("source_segment_index")
                if (
                    isinstance(segment_index, int)
                    and not isinstance(segment_index, bool)
                    and 0 <= segment_index < len(transcript)
                    and isinstance(transcript[segment_index], dict)
                ):
                    source_segment = transcript[segment_index]
                    # Preserve the context snapshot captured with the candidate.
                    # Older candidates without a snapshot fall back to the saved
                    # transcript segment for backward compatibility.
                    source_text = occurrence.get("transcript_context")
                    if not isinstance(source_text, str):
                        source_text = source_segment.get("text", "")
                    occurrence["transcript_context"] = (
                        source_text if isinstance(source_text, str) else ""
                    )
                    occurrence["transcription_diagnostics"] = {
                        field: source_segment[field]
                        for field in (
                            "detected_language",
                            "language_probability",
                            "avg_logprob",
                            "no_speech_prob",
                            "compression_ratio"
                        )
                        if source_segment.get(field) is not None
                    }

            results.append({
                "id": row[0],
                "source_lesson_id": row[1],
                "lesson_name": row[2],
                "rule_text": row[3],
                "evidence": evidence,
                "transcription_review_status": transcription_review_status,
                "created_at": row[5]
            })
        return results
    finally:
        connection.close()


def _candidate_evidence_has_complete_source(evidence, video_info=None):
    """Require a checked excerpt and valid source timestamps before any approval."""
    if not isinstance(evidence, dict):
        return False
    occurrences = evidence.get("occurrences")
    if isinstance(occurrences, list) and occurrences:
        source_items = occurrences
    else:
        source_items = [evidence]
    duration = None
    if isinstance(video_info, dict):
        fps, frame_count = video_info.get("fps"), video_info.get("frames")
        if (_is_finite_nonnegative_number(fps) and fps > 0
                and _is_finite_nonnegative_number(frame_count) and frame_count > 0):
            candidate_duration = frame_count / fps
            if math.isfinite(candidate_duration):
                duration = candidate_duration
    for item in source_items:
        if not isinstance(item, dict):
            return False
        excerpt = (
            item.get("transcript_context")
            or item.get("source_excerpt")
            or item.get("transcript_excerpt")
            or evidence.get("source_excerpt")
        )
        start = item.get("start", evidence.get("start"))
        end = item.get("end", evidence.get("end"))
        if not (isinstance(excerpt, str) and excerpt.strip()
                and _has_valid_source_span({"start": start, "end": end})):
            return False
        if duration is not None and end > duration:
            return False
    return True


def _candidate_evidence_has_frames(evidence):
    """Return whether candidate evidence contains at least one linked chart frame."""
    if not isinstance(evidence, dict):
        return False
    if isinstance(evidence.get("related_frames"), list) and any(
        isinstance(frame, dict) and isinstance(frame.get("path"), str)
        and frame.get("path").strip()
        for frame in evidence["related_frames"]
    ):
        return True
    occurrences = evidence.get("occurrences", [])
    if isinstance(occurrences, list):
        for occurrence in occurrences:
            if not isinstance(occurrence, dict):
                continue
            frames = occurrence.get("related_frames", [])
            if isinstance(frames, list) and any(
                isinstance(frame, dict) and isinstance(frame.get("path"), str)
                and frame.get("path").strip()
                for frame in frames
            ):
                return True
    return False


def _candidate_evidence_frame_paths(evidence):
    """Collect every linked frame path from top-level and occurrence evidence."""
    paths = set()
    if not isinstance(evidence, dict):
        return paths
    frame_lists = [evidence.get("related_frames", [])]
    occurrences = evidence.get("occurrences", [])
    if isinstance(occurrences, list):
        frame_lists.extend(
            occurrence.get("related_frames", [])
            for occurrence in occurrences if isinstance(occurrence, dict)
        )
    for frames in frame_lists:
        if not isinstance(frames, list):
            continue
        for frame in frames:
            if (
                isinstance(frame, dict)
                and isinstance(frame.get("path"), str)
                and frame["path"].strip()
            ):
                paths.add(frame["path"])
    return paths


def _rule_chart_evidence_reviewed_for_current_source(
    cursor, rule_id, current_lesson_id, current_evidence,
    current_visual_evidence_reviewed,
):
    """Check older canonical frames, allowing the current strategy's reviewed subset."""
    current_paths = _candidate_evidence_frame_paths(current_evidence)
    cursor.execute(
        "SELECT source_lesson_id, evidence_json FROM trading_rule_evidence "
        "WHERE trading_rule_id = ?",
        (rule_id,),
    )
    for row in cursor.fetchall():
        try:
            evidence = json.loads(row[1]) if row[1] else {}
        except (TypeError, json.JSONDecodeError):
            return False
        if not isinstance(evidence, dict):
            return False
        paths = _candidate_evidence_frame_paths(evidence)
        if not paths:
            continue
        if (
            row[0] == current_lesson_id
            and current_visual_evidence_reviewed is True
            and paths.issubset(current_paths)
        ):
            continue
        attestation = evidence.get("review_attestation")
        if (
            not isinstance(attestation, dict)
            or attestation.get("linked_chart_frames_checked") is not True
        ):
            return False
    return True


def _rule_has_linked_frame_evidence(cursor, rule_id):
    """Return whether any saved source for a canonical rule links chart frames."""
    cursor.execute(
        "SELECT evidence_json FROM trading_rule_evidence WHERE trading_rule_id = ?",
        (rule_id,),
    )
    for row in cursor.fetchall():
        try:
            evidence = json.loads(row[0]) if row[0] else {}
        except (TypeError, json.JSONDecodeError):
            evidence = {}
        if _candidate_evidence_has_frames(evidence):
            return True
    return False


def _rule_all_sources_audio_reviewed(cursor, rule_id):
    """Require confirmed Live Binary Options and reviewed original audio for every saved source."""
    cursor.execute(
        "SELECT source_lesson_id FROM trading_rules WHERE id = ?",
        (rule_id,),
    )
    rule = cursor.fetchone()
    if rule is None:
        return False
    cursor.execute("""
        SELECT evidence.source_lesson_id, lessons.video_info
        FROM trading_rule_evidence AS evidence
        JOIN lessons ON lessons.id = evidence.source_lesson_id
        WHERE evidence.trading_rule_id = ?
    """, (rule_id,))
    rows = cursor.fetchall()
    if not rows or rule[0] not in {row[0] for row in rows}:
        return False
    for row in rows:
        try:
            video_info = json.loads(row[1]) if row[1] else {}
        except (TypeError, json.JSONDecodeError):
            return False
        if (
            not isinstance(video_info, dict)
            or video_info.get("market_type") != "binary_options_live"
            or video_info.get("market_type_explicitly_confirmed") is not True
            or video_info.get("transcription_review_status")
            != "reviewed_against_audio"
        ):
            return False
    return True


def approve_review_candidate(candidate_id, visual_evidence_reviewed=False):
    """Approve a pending candidate only after required human evidence checks."""
    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT candidates.source_lesson_id, candidates.rule_text,
                       candidates.normalized_text, candidates.evidence_json,
                       lessons.video_info
                FROM rule_candidates AS candidates
                JOIN lessons ON lessons.id = candidates.source_lesson_id
                WHERE candidates.id = ? AND candidates.status = 'pending'
            """, (candidate_id,))
            candidate = cursor.fetchone()
            if candidate is None:
                return False

            lesson_id, rule_text, normalized, evidence_json, video_info_json = candidate
            # A transcript-derived candidate must not become a verified rule
            # until a human has explicitly checked the transcript against the
            # original audio. Missing/legacy status is deliberately fail-closed.
            try:
                video_info = json.loads(video_info_json) if video_info_json else {}
            except (TypeError, json.JSONDecodeError):
                video_info = {}
            if (
                not isinstance(video_info, dict)
                or video_info.get("market_type") != "binary_options_live"
                or video_info.get("market_type_explicitly_confirmed") is not True
                or video_info.get("transcription_review_status")
                != "reviewed_against_audio"
            ):
                return False

            try:
                evidence = json.loads(evidence_json) if evidence_json else {}
            except (TypeError, json.JSONDecodeError):
                return False
            if not isinstance(evidence, dict):
                return False
            # Only source wording captured from transcript context or an
            # explicitly reviewed excerpt qualifies; never substitute a
            # normalized strategy label for the teacher's source wording.
            if not _candidate_evidence_has_complete_source(evidence, video_info):
                return False
            has_linked_frames = _candidate_evidence_has_frames(evidence)
            if visual_evidence_reviewed is not True and visual_evidence_reviewed is not False:
                return False
            if has_linked_frames and visual_evidence_reviewed is not True:
                return False
            evidence["review_attestation"] = {
                "audio_checked_against_source": True,
                "focused_strategy_video_checked": (
                    bool(strategy_video_clips) and video_evidence_reviewed is True
                ),
                "linked_chart_frames_checked": (
                    has_linked_frames and visual_evidence_reviewed is True
                ),
                "visual_evidence_status": (
                    "reviewed" if has_linked_frames and visual_evidence_reviewed is True
                    else "no_linked_chart_frames" if not has_linked_frames
                    else "not_reviewed"
                )
            }

            # Older or manually edited database rows may contain malformed
            # text. Leave the candidate pending for inspection instead of
            # crashing or approving a non-text rule.
            if not isinstance(rule_text, str) or not rule_text.strip():
                return False
            if not isinstance(normalized, str) or not normalized.strip():
                normalized = " ".join(rule_text.casefold().split())

            cursor.execute("SELECT id, rule_description FROM trading_rules")
            existing = {}
            for row in cursor.fetchall():
                description = row[1]
                if isinstance(description, str) and description.strip():
                    existing[" ".join(description.casefold().split())] = row[0]

            if normalized in existing:
                rule_id = existing[normalized]
                status = 'duplicate'
                canonical_visual_reviewed = (
                    _rule_chart_evidence_reviewed_for_current_source(
                        cursor, rule_id, lesson_id, evidence,
                        visual_evidence_reviewed,
                    )
                )
                canonical_audio_reviewed = _rule_all_sources_audio_reviewed(
                    cursor, rule_id
                )
                if not canonical_visual_reviewed or not canonical_audio_reviewed:
                    evidence["review_attestation"][
                        "canonical_rule_review_status"
                    ] = (
                        "existing_chart_evidence_not_reviewed"
                        if not canonical_visual_reviewed
                        else "all_source_audio_not_reviewed"
                    )
                else:
                    cursor.execute(
                        "UPDATE trading_rules SET verified = 1 WHERE id = ?",
                        (rule_id,)
                    )
            else:
                cursor.execute("""
                    INSERT INTO trading_rules
                    (rule_name, rule_description, source_lesson_id, verified)
                    VALUES (?, ?, ?, 1)
                """, (rule_text[:100], rule_text, lesson_id))
                rule_id = cursor.lastrowid
                status = 'approved'

            _save_rule_evidence(
                cursor, rule_id, lesson_id, evidence
            )
            cursor.execute("""
                UPDATE rule_candidates SET status = ?
                WHERE id = ? AND status = 'pending'
            """, (status, candidate_id))
            if cursor.rowcount != 1:
                return False
            cursor.execute("""
                INSERT INTO rule_candidate_review_events
                (candidate_id, source_lesson_id, decision, rule_text_snapshot,
                 evidence_snapshot_json, trading_rule_id)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                candidate_id, lesson_id, status, rule_text,
                json.dumps(evidence, ensure_ascii=False, allow_nan=False),
                rule_id,
            ))
            return True
    finally:
        connection.close()


def reject_review_candidate(candidate_id):
    """Reject one pending candidate without adding it to trading rules."""
    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT source_lesson_id, rule_text, evidence_json
                FROM rule_candidates
                WHERE id = ? AND status = 'pending'
            """, (candidate_id,))
            candidate = cursor.fetchone()
            if candidate is None:
                return False
            lesson_id, rule_text, evidence_json = candidate
            cursor.execute("""
                UPDATE rule_candidates SET status = 'rejected'
                WHERE id = ? AND status = 'pending'
            """, (candidate_id,))
            if cursor.rowcount != 1:
                return False
            cursor.execute("""
                INSERT INTO rule_candidate_review_events
                (candidate_id, source_lesson_id, decision, rule_text_snapshot,
                 evidence_snapshot_json)
                VALUES (?, ?, 'rejected', ?, ?)
            """, (candidate_id, lesson_id, rule_text, evidence_json))
            return True
    finally:
        connection.close()




def get_candidate_review_history(candidate_id=None):
    """Return immutable decision snapshots for one candidate or all candidates."""
    if candidate_id is not None and (
        isinstance(candidate_id, bool)
        or not isinstance(candidate_id, int)
        or candidate_id <= 0
    ):
        return []

    connection = connect_db()
    try:
        cursor = connection.cursor()
        query = """
            SELECT id, candidate_id, source_lesson_id, decision,
                   rule_text_snapshot, evidence_snapshot_json,
                   trading_rule_id, created_at
            FROM rule_candidate_review_events
        """
        params = ()
        if candidate_id is not None:
            query += " WHERE candidate_id = ?"
            params = (candidate_id,)
        query += " ORDER BY id"
        cursor.execute(query, params)
        results = []
        for row in cursor.fetchall():
            try:
                evidence = json.loads(row[5]) if row[5] else {}
            except (TypeError, json.JSONDecodeError):
                evidence = {}
            if not isinstance(evidence, dict):
                evidence = {}
            results.append({
                "id": row[0],
                "candidate_id": row[1],
                "source_lesson_id": row[2],
                "decision": row[3],
                "rule_text": row[4],
                "evidence": evidence,
                "trading_rule_id": row[6],
                "created_at": row[7],
            })
        return results
    finally:
        connection.close()

def approve_review_rule(rule, lesson_id, visual_evidence_reviewed=False):
    """Legacy approval entry point with the same fail-closed evidence gates."""
    if not isinstance(rule, dict) or rule.get("confidence_level") != "review":
        print("Only Review Rules can be approved here.")
        return False
    if isinstance(lesson_id, bool) or not isinstance(lesson_id, int) or lesson_id <= 0:
        return False

    rule_text = rule.get("rule_text")
    if not isinstance(rule_text, str) or not rule_text.strip():
        return False
    normalized = " ".join(rule_text.casefold().split())

    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute("SELECT video_info FROM lessons WHERE id = ?", (lesson_id,))
            lesson = cursor.fetchone()
            if lesson is None:
                print("Source lesson does not exist; review rule was not saved.")
                return False
            try:
                video_info = json.loads(lesson[0]) if lesson[0] else {}
            except (TypeError, json.JSONDecodeError):
                video_info = {}
            if (
                not isinstance(video_info, dict)
                or video_info.get("market_type") != "binary_options_live"
                or video_info.get("market_type_explicitly_confirmed") is not True
                or video_info.get("transcription_review_status") != "reviewed_against_audio"
            ):
                print("Review rule blocked: source must be reviewed Live Binary Options audio.")
                return False

            has_linked_frames = _candidate_evidence_has_frames(rule)
            if visual_evidence_reviewed is not True and visual_evidence_reviewed is not False:
                return False
            if has_linked_frames and visual_evidence_reviewed is not True:
                return False
            rule = dict(rule)
            rule["review_attestation"] = {
                "audio_checked_against_source": True,
                "linked_chart_frames_checked": (
                    has_linked_frames and visual_evidence_reviewed is True
                ),
                "visual_evidence_status": (
                    "reviewed" if has_linked_frames and visual_evidence_reviewed is True
                    else "no_linked_chart_frames" if not has_linked_frames
                    else "not_reviewed"
                )
            }

            cursor.execute("SELECT id, rule_description FROM trading_rules")
            existing_rules = {
                " ".join(row[1].casefold().split()): row[0]
                for row in cursor.fetchall()
                if isinstance(row[1], str) and row[1].strip()
            }

            if normalized in existing_rules:
                rule_id = existing_rules[normalized]
                canonical_visual_reviewed = (
                    _rule_chart_evidence_reviewed_for_current_source(
                        cursor, rule_id, lesson_id, rule,
                        visual_evidence_reviewed,
                    )
                )
                canonical_audio_reviewed = _rule_all_sources_audio_reviewed(
                    cursor, rule_id
                )
                if canonical_visual_reviewed and canonical_audio_reviewed:
                    cursor.execute(
                        "UPDATE trading_rules SET verified = 1 WHERE id = ?",
                        (rule_id,)
                    )
                else:
                    rule["review_attestation"]["canonical_rule_review_status"] = (
                        "existing_chart_evidence_not_reviewed"
                        if not canonical_visual_reviewed
                        else "all_source_audio_not_reviewed"
                    )
                evidence_added = _save_rule_evidence(cursor, rule_id, lesson_id, rule)
                message = (
                    "Duplicate Review Rule Linked and Verified!"
                    if evidence_added else "Review Rule Evidence Already Linked."
                )
            else:
                cursor.execute("""
                    INSERT INTO trading_rules
                    (rule_name, rule_description, source_lesson_id, verified)
                    VALUES (?, ?, ?, ?)
                """, (rule_text[:100], rule_text, lesson_id, 1))
                rule_id = cursor.lastrowid
                evidence_added = _save_rule_evidence(cursor, rule_id, lesson_id, rule)
                message = "Review Rule Approved and Saved!"

        print(message)
        return evidence_added
    finally:
        connection.close()


#     def approve_review_rule(rule, lesson_id):
#         if rule.get("confidence_level") != "review":
#         print("Only Review Rules can be approved here.")
#         return False
#
#     connection = connect_db()
#     cursor = connection.cursor()
#
#     cursor.execute("""
#         INSERT INTO trading_rules
#         (rule_name, rule_description, source_lesson_id, verified)
#         VALUES (?, ?, ?, ?)
#     """, (
#         rule["rule_text"][:100],
#         rule["rule_text"],
#         lesson_id,
#         1
#     ))
#
#     connection.commit()
#     connection.close()
#
#     print("Review Rule Approved and Saved!")
#     return True

def get_trading_rule_evidence(rule_id):
    """Return all lesson-level evidence linked to a saved trading rule."""
    connection = connect_db()
    try:
        cursor = connection.cursor()
        cursor.execute("""
            SELECT evidence.id, evidence.source_lesson_id,
                   lessons.lesson_name, evidence.evidence_json,
                   evidence.created_at
            FROM trading_rule_evidence AS evidence
            JOIN lessons ON lessons.id = evidence.source_lesson_id
            WHERE evidence.trading_rule_id = ?
            ORDER BY evidence.id
        """, (rule_id,))
        results = []
        for row in cursor.fetchall():
            try:
                evidence = json.loads(row[3]) if row[3] else {}
            except (TypeError, json.JSONDecodeError):
                evidence = {}
            if not isinstance(evidence, dict):
                evidence = {}
            evidence["evidence_type"] = (
                "legacy_source_link"
                if evidence.get("legacy_source_link_only")
                else "lesson_evidence"
            )
            results.append({
                "id": row[0],
                "source_lesson_id": row[1],
                "lesson_name": row[2],
                "evidence": evidence,
                "created_at": row[4]
            })
        return results
    finally:
        connection.close()

def get_trading_rules_with_evidence():
    """Return saved rules and all supporting evidence using one database query."""
    connection = connect_db()
    try:
        cursor = connection.cursor()
        cursor.execute("""
            SELECT rules.id, rules.rule_name, rules.rule_description,
                   rules.source_lesson_id, rules.verified, rules.created_at,
                   evidence.id, evidence.source_lesson_id,
                   lessons.lesson_name, evidence.evidence_json,
                   evidence.created_at, lessons.transcript, lessons.video_info
            FROM trading_rules AS rules
            LEFT JOIN trading_rule_evidence AS evidence
                ON evidence.trading_rule_id = rules.id
            LEFT JOIN lessons
                ON lessons.id = evidence.source_lesson_id
            ORDER BY rules.id DESC, evidence.id
        """)

        results_by_id = {}
        for row in cursor.fetchall():
            rule_id = row[0]
            if rule_id not in results_by_id:
                results_by_id[rule_id] = {
                    "id": rule_id,
                    "rule_name": row[1],
                    "rule_description": row[2],
                    "source_lesson_id": row[3],
                    "verified": bool(row[4]),
                    "created_at": row[5],
                    "evidence": []
                }

            if row[6] is None:
                continue

            try:
                evidence = json.loads(row[9]) if row[9] else {}
            except (TypeError, json.JSONDecodeError):
                evidence = {}
            if not isinstance(evidence, dict):
                evidence = {}

            try:
                transcript = json.loads(row[11]) if row[11] else []
            except (TypeError, json.JSONDecodeError):
                transcript = []
            if not isinstance(transcript, list):
                transcript = []

            related_frames = evidence.get("related_frames")
            if not isinstance(related_frames, list):
                related_frames = []
            evidence["related_frames"] = [
                frame for frame in related_frames
                if isinstance(frame, dict)
            ]

            occurrences = evidence.get("occurrences") or [evidence]
            if not isinstance(occurrences, list):
                occurrences = [evidence]
            occurrences = [
                occurrence for occurrence in occurrences
                if isinstance(occurrence, dict)
            ]
            if "occurrences" in evidence:
                evidence["occurrences"] = occurrences
            for occurrence in occurrences:
                if (
                    "transcription_diagnostics" in occurrence
                    and not isinstance(occurrence["transcription_diagnostics"], dict)
                ):
                    occurrence["transcription_diagnostics"] = {}
                occurrence_frames = occurrence.get("related_frames")
                if not isinstance(occurrence_frames, list):
                    occurrence_frames = []
                occurrence["related_frames"] = [
                    frame for frame in occurrence_frames
                    if isinstance(frame, dict)
                ]
                segment_index = occurrence.get("source_segment_index")
                if (
                    isinstance(segment_index, int)
                    and not isinstance(segment_index, bool)
                    and 0 <= segment_index < len(transcript)
                    and isinstance(transcript[segment_index], dict)
                ):
                    source_segment = transcript[segment_index]
                    # Keep the captured context snapshot for saved-rule evidence too.
                    source_text = occurrence.get("transcript_context")
                    if not isinstance(source_text, str):
                        source_text = source_segment.get("text", "")
                    occurrence["transcript_context"] = (
                        source_text if isinstance(source_text, str) else ""
                    )
                    occurrence["transcription_diagnostics"] = {
                        field: source_segment[field]
                        for field in (
                            "detected_language",
                            "language_probability",
                            "avg_logprob",
                            "no_speech_prob",
                            "compression_ratio"
                        )
                        if source_segment.get(field) is not None
                    }

            evidence["evidence_type"] = (
                "legacy_source_link"
                if evidence.get("legacy_source_link_only")
                else "lesson_evidence"
            )
            try:
                source_video_info = json.loads(row[12]) if row[12] else {}
            except (TypeError, json.JSONDecodeError):
                source_video_info = {}
            if not isinstance(source_video_info, dict):
                source_video_info = {}
            results_by_id[rule_id]["evidence"].append({
                "id": row[6],
                "source_lesson_id": row[7],
                "lesson_name": row[8],
                "source_market_type": source_video_info.get("market_type", "unknown"),
                "source_market_confirmed": (
                    source_video_info.get("market_type_explicitly_confirmed") is True
                ),
                "transcription_review_status": source_video_info.get(
                    "transcription_review_status", "review_status_unknown"
                ),
                "evidence": evidence,
                "created_at": row[10]
            })

        results = []
        for rule in results_by_id.values():
            evidence = rule["evidence"]
            lesson_ids = {item["source_lesson_id"] for item in evidence}
            detailed_evidence = [
                item for item in evidence
                if not item["evidence"].get("legacy_source_link_only")
            ]
            legacy_source_count = sum(
                1 for item in evidence
                if item["evidence"].get("legacy_source_link_only")
            )
            frame_count = sum(
                sum(
                    len(occurrence.get("related_frames", []))
                    for occurrence in item["evidence"].get("occurrences", [])
                )
                if item["evidence"].get("occurrences")
                else len(item["evidence"].get("related_frames", []))
                for item in detailed_evidence
            )
            rule["evidence_count"] = len(detailed_evidence)
            rule["lesson_count"] = len(lesson_ids)
            rule["legacy_source_count"] = legacy_source_count
            rule["frame_count"] = frame_count
            results.append(rule)

        return results
    finally:
        connection.close()



def approve_saved_trading_rule(rule_id, visual_evidence_reviewed=False):
    """Verify an unverified rule only after every source lesson is checked."""
    if isinstance(rule_id, bool) or not isinstance(rule_id, int) or rule_id <= 0:
        return False
    if (
        visual_evidence_reviewed is not True
        and visual_evidence_reviewed is not False
    ):
        return False

    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute(
                "SELECT source_lesson_id, verified FROM trading_rules WHERE id = ?",
                (rule_id,),
            )
            rule = cursor.fetchone()
            if rule is None or bool(rule[1]):
                return False

            cursor.execute("""
                SELECT evidence.id, evidence.source_lesson_id,
                       evidence.evidence_json, lessons.video_info
                FROM trading_rule_evidence AS evidence
                JOIN lessons ON lessons.id = evidence.source_lesson_id
                WHERE evidence.trading_rule_id = ?
                ORDER BY evidence.id
            """, (rule_id,))
            rows = cursor.fetchall()
            if not rows:
                return False

            source_ids = set()
            has_linked_frames = False
            updates = []
            for row in rows:
                source_ids.add(row[1])
                try:
                    video_info = json.loads(row[3]) if row[3] else {}
                    evidence = json.loads(row[2]) if row[2] else {}
                except (TypeError, json.JSONDecodeError):
                    return False
                if (not isinstance(video_info, dict) or not isinstance(evidence, dict)
                        or not _candidate_evidence_has_complete_source(evidence, video_info)):
                    return False
                if (
                    video_info.get("market_type") != "binary_options_live"
                    or video_info.get("market_type_explicitly_confirmed") is not True
                    or video_info.get("transcription_review_status")
                    != "reviewed_against_audio"
                ):
                    return False
                has_linked_frames = (
                    has_linked_frames or _candidate_evidence_has_frames(evidence)
                )
                updates.append((row[0], evidence))

            if rule[0] not in source_ids:
                return False
            if has_linked_frames and visual_evidence_reviewed is not True:
                return False
            if not has_linked_frames and visual_evidence_reviewed is not False:
                return False

            for evidence_id, evidence in updates:
                evidence["review_attestation"] = {
                    "audio_checked_against_source": True,
                    "linked_chart_frames_checked": (
                        has_linked_frames and visual_evidence_reviewed is True
                    ),
                    "visual_evidence_status": (
                        "reviewed" if has_linked_frames and visual_evidence_reviewed is True
                        else "no_linked_chart_frames"
                    ),
                    "all_rule_source_occurrences_reviewed": True,
                }
                cursor.execute(
                    "UPDATE trading_rule_evidence SET evidence_json = ? WHERE id = ?",
                    (
                        json.dumps(evidence, ensure_ascii=False, allow_nan=False),
                        evidence_id,
                    ),
                )

            cursor.execute(
                "UPDATE trading_rules SET verified = 1 WHERE id = ? AND verified = 0",
                (rule_id,),
            )
            return cursor.rowcount == 1
    finally:
        connection.close()


def save_strategy_record(record):
    """Persist one structured strategy record without overwriting reviewed data."""
    if not isinstance(record, dict):
        raise TypeError("record must be a dictionary")

    source_lesson_id = record.get("source_lesson_id")
    if (
        isinstance(source_lesson_id, bool)
        or not isinstance(source_lesson_id, int)
        or source_lesson_id <= 0
    ):
        raise ValueError("source_lesson_id must be a positive integer")

    rule_text = record.get("source_rule_text")
    if not isinstance(rule_text, str) or not rule_text.strip():
        raise ValueError("source_rule_text must be non-empty")

    source_rule_id = record.get("source_rule_id")
    if source_rule_id is not None and (
        isinstance(source_rule_id, bool)
        or not isinstance(source_rule_id, int)
        or source_rule_id <= 0
    ):
        raise ValueError("source_rule_id must be a positive integer or None")

    market_type = record.get("market_type")
    if market_type not in ("binary_options_live", "forex", "otc", "unknown"):
        raise ValueError("market_type must be binary_options_live, forex, otc, or unknown")

    eligible = record.get("eligible_for_strategy_learning")
    expected_eligibility = {
        "binary_options_live": True,
        "forex": None,
        "otc": False,
        "unknown": None,
    }[market_type]
    if eligible is not expected_eligibility:
        raise ValueError("market_type and strategy eligibility do not match")

    source_evidence = record.get("source_evidence")
    if not isinstance(source_evidence, dict):
        raise ValueError("source_evidence must be a dictionary")

    human_verified = record.get("human_verified", False)
    if not isinstance(human_verified, bool):
        raise ValueError("human_verified must be a boolean")
    if human_verified:
        raise ValueError(
            "strategy records must be approved through approve_strategy_record"
        )

    status = "excluded" if eligible is False else "pending"
    normalized = " ".join(rule_text.casefold().split())
    structured_json = json.dumps(record, ensure_ascii=False, allow_nan=False)

    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute("""
                INSERT OR IGNORE INTO strategy_records
                (source_rule_id, source_lesson_id, source_rule_text,
                 normalized_text, structured_json, status)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                source_rule_id,
                source_lesson_id,
                rule_text.strip(),
                normalized,
                structured_json,
                status,
            ))
            cursor.execute("""
                SELECT id FROM strategy_records
                WHERE source_lesson_id = ? AND normalized_text = ?
            """, (source_lesson_id, normalized))
            row = cursor.fetchone()
            if row is None:
                raise RuntimeError("strategy record could not be persisted")
            return row[0]
    finally:
        connection.close()



def save_manual_strategy_observation(
    lesson_id,
    observation_text,
    source_excerpt,
    start=None,
    end=None,
    evidence_checked=False,
):
    """Save a manually reviewed lesson observation without depending on ASR candidates.

    This is a human-reviewed interpretation, not a verified/profitable trading rule.
    """
    if isinstance(lesson_id, bool) or not isinstance(lesson_id, int) or lesson_id <= 0:
        raise ValueError("lesson_id must be a positive integer")
    if not isinstance(observation_text, str) or len(observation_text.strip()) < 10:
        raise ValueError("observation_text must contain at least 10 characters")
    if not isinstance(source_excerpt, str) or len(source_excerpt.strip()) < 5:
        raise ValueError("source_excerpt must contain the checked source wording/context")
    if not isinstance(evidence_checked, bool):
        raise TypeError("evidence_checked must be a boolean")

    def valid_time(value, label):
        if value is None or value == "":
            return None
        if isinstance(value, bool):
            raise ValueError(f"{label} must be a non-negative number")
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"{label} must be a non-negative number")
        if not math.isfinite(number) or number < 0:
            raise ValueError(f"{label} must be a non-negative number")
        return number

    start_value = valid_time(start, "start")
    end_value = valid_time(end, "end")
    if (start_value is None) != (end_value is None):
        raise ValueError("Provide both start and end timestamps, or neither")
    if evidence_checked and start_value is None:
        raise ValueError("checked manual evidence requires start and end timestamps")
    if start_value is not None and end_value <= start_value:
        raise ValueError("end timestamp must be greater than start timestamp")

    connection = connect_db()
    try:
        cursor = connection.cursor()
        cursor.execute(
            "SELECT video_info, frames FROM lessons WHERE id = ?",
            (lesson_id,),
        )
        row = cursor.fetchone()
        if row is None:
            raise ValueError("Source lesson does not exist")
        try:
            video_info = json.loads(row[0]) if row[0] else {}
        except (TypeError, json.JSONDecodeError):
            video_info = {}
        if not isinstance(video_info, dict):
            video_info = {}
        fps = video_info.get("fps")
        frame_count = video_info.get("frames")
        duration = None
        if (
            _is_finite_nonnegative_number(fps)
            and fps > 0
            and _is_finite_nonnegative_number(frame_count)
            and frame_count > 0
        ):
            calculated_duration = frame_count / fps
            if math.isfinite(calculated_duration):
                duration = calculated_duration
        if (
            start_value is not None
            and duration is not None
            and end_value > duration
        ):
            raise ValueError(
                f"end timestamp exceeds source lesson duration ({duration:.2f}s)"
            )
        try:
            lesson_frames = json.loads(row[1]) if row[1] else []
        except (TypeError, json.JSONDecodeError):
            lesson_frames = []
        if not isinstance(lesson_frames, list):
            lesson_frames = []
        market_type = video_info.get("market_type", "unknown")
        if market_type not in ("binary_options_live", "forex", "otc", "unknown"):
            market_type = "unknown"
        if (
            market_type == "binary_options_live"
            and video_info.get("market_type_explicitly_confirmed") is not True
        ):
            # A legacy metadata label is not sufficient to auto-approve a
            # manually reviewed strategy observation.
            market_type = "unknown"

        related_frames = []
        if start_value is not None:
            valid_frames = []
            for frame in lesson_frames:
                if not isinstance(frame, dict):
                    continue
                frame_path = frame.get("path")
                if not isinstance(frame_path, str) or not frame_path.strip():
                    continue
                try:
                    frame_time = float(frame.get("timestamp"))
                except (TypeError, ValueError, OverflowError):
                    continue
                if (
                    not math.isfinite(frame_time)
                    or frame_time < 0
                    or (duration is not None and frame_time > duration)
                ):
                    continue
                valid_frames.append({
                    "path": frame_path,
                    "timestamp": frame_time,
                })

            related_frames = [
                {
                    **frame,
                    "match_type": "within_observation",
                }
                for frame in valid_frames
                if start_value <= frame["timestamp"] <= end_value
            ]
            if not related_frames and valid_frames:
                midpoint = (start_value + end_value) / 2
                nearest = min(
                    valid_frames,
                    key=lambda frame: abs(frame["timestamp"] - midpoint),
                )
                if abs(nearest["timestamp"] - midpoint) <= 5.0:
                    related_frames = [{
                        **nearest,
                        "match_type": "nearest_fallback",
                        "offset_from_observation_midpoint_seconds": round(
                            nearest["timestamp"] - midpoint, 3
                        ),
                    }]

        evidence = {
            "evidence_type": "manually_reviewed_lesson_observation",
            "source_excerpt": source_excerpt.strip(),
            "evidence_checked": evidence_checked,
            "start": start_value,
            "end": end_value,
            "related_frames": related_frames,
            "occurrences": [],
        }
        candidate = {
            "rule_text": observation_text.strip(),
            "confidence_level": "manual_observation",
            "source_lesson_id": lesson_id,
            "evidence": evidence,
        }
        from strategy_understanding import build_strategy_record
        strategy = build_strategy_record(
            candidate,
            market_type=market_type if market_type in ("binary_options_live", "forex", "otc") else None,
            human_verified=evidence_checked,
        )
        strategy["source_evidence"].update(evidence)
        status = (
            "excluded" if strategy["eligible_for_strategy_learning"] is False
            else "approved" if evidence_checked and strategy["eligible_for_strategy_learning"] is True
            else "pending"
        )
        normalized = " ".join(observation_text.casefold().split())
        cursor.execute("""
            INSERT OR IGNORE INTO strategy_records
            (source_rule_id, source_lesson_id, source_rule_text,
             normalized_text, structured_json, status)
            VALUES (NULL, ?, ?, ?, ?, ?)
        """, (
            lesson_id,
            observation_text.strip(),
            normalized,
            json.dumps(strategy, ensure_ascii=False, allow_nan=False),
            status,
        ))
        inserted = cursor.rowcount == 1
        connection.commit()
        return {"saved": inserted, "status": status, "market_type": market_type}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

def get_strategy_records(status=None):
    """Return stored strategy records, optionally filtered by review status."""
    allowed_statuses = {"pending", "approved", "rejected", "excluded"}
    if status is not None and (
        not isinstance(status, str) or status not in allowed_statuses
    ):
        raise ValueError("unsupported strategy record status")

    connection = connect_db()
    try:
        cursor = connection.cursor()
        if status is None:
            cursor.execute("""
                SELECT strategy_records.id, strategy_records.structured_json,
                       strategy_records.status, strategy_records.created_at,
                       strategy_records.source_lesson_id, lessons.video_info
                FROM strategy_records
                JOIN lessons ON lessons.id = strategy_records.source_lesson_id
                ORDER BY strategy_records.id
            """)
        else:
            cursor.execute("""
                SELECT strategy_records.id, strategy_records.structured_json,
                       strategy_records.status, strategy_records.created_at,
                       strategy_records.source_lesson_id, lessons.video_info
                FROM strategy_records
                JOIN lessons ON lessons.id = strategy_records.source_lesson_id
                WHERE strategy_records.status = ? ORDER BY strategy_records.id
            """, (status,))

        results = []
        for row in cursor.fetchall():
            try:
                structured = json.loads(row[1])
            except (TypeError, json.JSONDecodeError):
                structured = {}
            if not isinstance(structured, dict):
                structured = {}
            try:
                video_info = json.loads(row[5]) if row[5] else {}
            except (TypeError, json.JSONDecodeError):
                video_info = {}
            if not isinstance(video_info, dict):
                video_info = {}
            source_duration = None
            fps = video_info.get("fps")
            frame_count = video_info.get("frames")
            if (
                _is_finite_nonnegative_number(fps)
                and fps > 0
                and _is_finite_nonnegative_number(frame_count)
                and frame_count > 0
            ):
                duration = frame_count / fps
                if math.isfinite(duration):
                    source_duration = duration
            results.append({
                "id": row[0],
                "source_lesson_id": row[4],
                "strategy": structured,
                "status": row[2],
                "transcription_review_status": video_info.get(
                    "transcription_review_status", "review_status_unknown"
                ),
                "source_market_type": video_info.get("market_type", "unknown"),
                "source_market_confirmed": (
                    video_info.get("market_type_explicitly_confirmed") is True
                ),
                "source_duration": source_duration,
                "created_at": row[3],
            })
        return results
    finally:
        connection.close()


def _has_valid_signal_logic(logic):
    """Match the final signal engine's strict structured-rule schema."""
    if (
        not isinstance(logic, dict)
        or type(logic.get("version")) is not int
        or logic.get("version") != 1
        or logic.get("direction") not in ("CALL", "PUT")
    ):
        return False
    conditions = logic.get("conditions")
    if not isinstance(conditions, list) or not 1 <= len(conditions) <= 5:
        return False
    allowed_fields = {
        "latest.open", "latest.high", "latest.low", "latest.close",
        "previous.open", "previous.high", "previous.low", "previous.close",
    }
    allowed_operators = {"gt", "gte", "lt", "lte", "eq"}
    for item in conditions:
        if not isinstance(item, dict) or set(item) != {"left", "operator", "right"}:
            return False
        if (
            not isinstance(item.get("left"), str)
            or item["left"] not in allowed_fields
            or not isinstance(item.get("operator"), str)
            or item["operator"] not in allowed_operators
        ):
            return False
        right = item.get("right")
        if isinstance(right, dict):
            if (
                set(right) != {"field"}
                or not isinstance(right.get("field"), str)
                or right["field"] not in allowed_fields
            ):
                return False
        elif not (_is_finite_nonnegative_number(right) and right > 0):
            return False
    return True


def get_signal_ready_strategies():
    """Return approved, separately signal-authorized live Binary Options records.

    This is a readiness filter, not a strategy evaluator. signal_engine performs
    the same safety checks again immediately before producing any signal.
    """
    ready = []
    for record in get_strategy_records("approved"):
        strategy = record.get("strategy")
        if not isinstance(strategy, dict):
            continue
        approval = strategy.get("signal_approval")
        evidence = strategy.get("source_evidence")
        if not isinstance(approval, dict) or not isinstance(evidence, dict):
            continue
        if not (
            record.get("status") == "approved"
            and record.get("source_market_type") == "binary_options_live"
            and record.get("source_market_confirmed") is True
            and strategy.get("market_type") == "binary_options_live"
            and strategy.get("eligible_for_strategy_learning") is True
            and strategy.get("human_verified") is True
            and strategy.get("needs_human_review") is False
            and strategy.get("signal_approved") is True
            and approval.get("approved_for_signal_generation") is True
            and approval.get("source_excerpt_reviewed") is True
            and approval.get("entry_conditions_reviewed") is True
            and approval.get("expiry_reviewed") is True
            and approval.get("chart_frames_reviewed") is True
            and approval.get("structured_logic_reviewed") is True
            and _has_valid_signal_logic(strategy.get("signal_logic"))
            and strategy.get("parse_status") in ("explicit_conditional", "explicit_until_then")
            and isinstance(strategy.get("condition"), str)
            and bool(strategy["condition"].strip())
            and isinstance(strategy.get("action"), str)
            and bool(strategy["action"].strip())
            and type(strategy.get("expiry_seconds")) is int
            and strategy["expiry_seconds"] > 0
            and type(strategy.get("source_lesson_id")) is int
            and strategy["source_lesson_id"] == record.get("source_lesson_id")
            and evidence.get("evidence_checked") is True
            and _has_valid_source_span(evidence)
            and isinstance(evidence.get("source_excerpt"), str)
            and bool(evidence["source_excerpt"].strip())
        ):
            continue
        attestation = evidence.get("review_attestation")
        if not isinstance(attestation, dict) or attestation.get("linked_chart_frames_checked") is not True:
            continue
        frame_paths = _candidate_evidence_frame_paths(evidence)
        if not frame_paths or not all(os.path.isfile(path) for path in frame_paths):
            continue
        if (record.get("source_duration") is not None
                and evidence["end"] > record["source_duration"]):
            continue
        ready.append(record)
    return ready


def approve_strategy_record(
    record_id, visual_evidence_reviewed=False, video_evidence_reviewed=False
):
    """Approve an eligible strategy only after required audio and chart checks."""
    if isinstance(record_id, bool) or not isinstance(record_id, int) or record_id <= 0:
        return False

    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT strategy_records.source_rule_id,
                       strategy_records.structured_json, lessons.video_info,
                       strategy_records.source_lesson_id
                FROM strategy_records
                JOIN lessons ON lessons.id = strategy_records.source_lesson_id
                WHERE strategy_records.id = ? AND strategy_records.status = 'pending'
            """, (record_id,))
            row = cursor.fetchone()
            if row is None:
                return False

            try:
                structured = json.loads(row[1])
            except (TypeError, json.JSONDecodeError):
                return False
            if not isinstance(structured, dict):
                return False
            if (
                structured.get("market_type") != "binary_options_live"
                or structured.get("eligible_for_strategy_learning") is not True
            ):
                return False

            try:
                video_info = json.loads(row[2]) if row[2] else {}
            except (TypeError, json.JSONDecodeError):
                video_info = {}
            if not isinstance(video_info, dict):
                video_info = {}
            # Revalidate the live source lesson, not only the market label
            # copied into the structured record when it was first created.
            if (
                video_info.get("market_type") != "binary_options_live"
                or video_info.get("market_type_explicitly_confirmed") is not True
            ):
                return False
            source_evidence = structured.get("source_evidence", {})
            if not isinstance(source_evidence, dict):
                return False
            # Structured records retain the original transcript occurrence
            # context. Validate every occurrence and its source span; do not
            # promote the normalized strategy label into a source excerpt.
            if not _candidate_evidence_has_complete_source(source_evidence, video_info):
                return False
            if not isinstance(source_evidence.get("source_excerpt"), str) or not source_evidence["source_excerpt"].strip():
                occurrences = source_evidence.get("occurrences", [])
                if isinstance(occurrences, list):
                    source_evidence["source_excerpt"] = next((
                        item.get("transcript_context", "").strip()
                        for item in occurrences
                        if isinstance(item, dict)
                        and isinstance(item.get("transcript_context"), str)
                        and item.get("transcript_context").strip()
                    ), "")
            if not isinstance(source_evidence.get("source_excerpt"), str) or not source_evidence["source_excerpt"].strip():
                return False
            structured["source_evidence"] = source_evidence
            # If the source has reliable duration metadata, never approve
            # evidence that points beyond the actual lesson recording.
            if _has_valid_source_span(source_evidence):
                fps = video_info.get("fps")
                frame_count = video_info.get("frames")
                if (
                    _is_finite_nonnegative_number(fps)
                    and fps > 0
                    and _is_finite_nonnegative_number(frame_count)
                    and frame_count > 0
                ):
                    source_duration = frame_count / fps
                    if (
                        math.isfinite(source_duration)
                        and source_evidence["end"] > source_duration
                    ):
                        return False
            strategy_video_clips = source_evidence.get("strategy_video_clips", [])
            if strategy_video_clips:
                if (
                    not isinstance(strategy_video_clips, list)
                    or video_evidence_reviewed is not True
                    or not all(
                        isinstance(clip, dict)
                        and isinstance(clip.get("path"), str)
                        and os.path.isfile(clip["path"])
                        for clip in strategy_video_clips
                    )
                ):
                    return False
            elif video_evidence_reviewed is not True and video_evidence_reviewed is not False:
                return False

            manual_evidence_checked = (
                isinstance(source_evidence, dict)
                and source_evidence.get("evidence_type")
                == "manually_reviewed_lesson_observation"
                and source_evidence.get("evidence_checked") is True
                and isinstance(source_evidence.get("source_excerpt"), str)
                and bool(source_evidence["source_excerpt"].strip())
            )
            transcript_checked = (
                video_info.get("transcription_review_status")
                == "reviewed_against_audio"
            )
            if not (manual_evidence_checked or transcript_checked):
                return False

            has_linked_frames = _candidate_evidence_has_frames(source_evidence)
            if visual_evidence_reviewed is not True and visual_evidence_reviewed is not False:
                return False
            if has_linked_frames and visual_evidence_reviewed is not True:
                return False
            source_evidence["review_attestation"] = {
                "audio_checked_against_source": transcript_checked,
                "source_evidence_checked": manual_evidence_checked,
                "linked_chart_frames_checked": (
                    has_linked_frames and visual_evidence_reviewed is True
                ),
                "visual_evidence_status": (
                    "reviewed" if has_linked_frames and visual_evidence_reviewed is True
                    else "no_linked_chart_frames" if not has_linked_frames
                    else "not_reviewed"
                )
            }
            structured["source_evidence"] = source_evidence

            structured["human_verified"] = True
            structured["needs_human_review"] = False
            cursor.execute("""
                UPDATE strategy_records
                SET structured_json = ?, status = 'approved'
                WHERE id = ? AND status = 'pending'
            """, (
                json.dumps(structured, ensure_ascii=False, allow_nan=False),
                record_id,
            ))
            if cursor.rowcount != 1:
                return False
            source_rule_id = row[0]
            if source_rule_id is not None:
                canonical_visual_reviewed = (
                    _rule_chart_evidence_reviewed_for_current_source(
                        cursor,
                        source_rule_id,
                        row[3],
                        source_evidence,
                        visual_evidence_reviewed,
                    )
                )
                canonical_audio_reviewed = _rule_all_sources_audio_reviewed(
                    cursor, source_rule_id
                )
                if not canonical_visual_reviewed or not canonical_audio_reviewed:
                    source_evidence["review_attestation"][
                        "canonical_rule_review_status"
                    ] = (
                        "existing_chart_evidence_not_reviewed"
                        if not canonical_visual_reviewed
                        else "all_source_audio_not_reviewed"
                    )
                    structured["source_evidence"] = source_evidence
                    cursor.execute(
                        "UPDATE strategy_records SET structured_json = ? WHERE id = ?",
                        (
                            json.dumps(structured, ensure_ascii=False, allow_nan=False),
                            record_id,
                        )
                    )
                else:
                    cursor.execute(
                        "UPDATE trading_rules SET verified = 1 WHERE id = ?",
                        (source_rule_id,)
                    )
            return True
    finally:
        connection.close()


def save_strategy_relationship(relationship):
    """Persist an evidence-backed relationship as pending unless human-verified."""
    if not isinstance(relationship, dict):
        raise TypeError("relationship must be a dictionary")

    source_id = relationship.get("source_strategy_id")
    target_id = relationship.get("target_strategy_id")
    lesson_id = relationship.get("source_lesson_id")
    relation_type = relationship.get("relation_type")
    relationship_text = relationship.get("relationship_text")
    evidence = relationship.get("evidence")
    human_verified = relationship.get("human_verified", False)

    for value, field in (
        (source_id, "source_strategy_id"),
        (target_id, "target_strategy_id"),
        (lesson_id, "source_lesson_id"),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{field} must be a positive integer")
    if source_id == target_id:
        raise ValueError("a strategy cannot have a relationship with itself")
    if not isinstance(relation_type, str) or relation_type not in {
        "prerequisite", "confirmation", "continuation",
        "invalidation", "alternative", "contradicts"
    }:
        raise ValueError("unsupported relationship type")
    if not isinstance(relationship_text, str) or not relationship_text.strip():
        raise ValueError("relationship_text must be non-empty")
    if not isinstance(evidence, dict) or not evidence:
        raise ValueError("evidence must be a non-empty dictionary")
    for key in ("start", "end"):
        value = evidence.get(key)
        if (
            not _is_finite_nonnegative_number(value)
        ):
            raise ValueError(f"evidence {key} must be a finite non-negative number")
    if evidence["start"] >= evidence["end"]:
        raise ValueError("evidence end must be after start")
    if not isinstance(human_verified, bool):
        raise ValueError("human_verified must be a boolean")

    if human_verified:
        raise ValueError(
            "strategy relationships must be approved through approve_strategy_relationship"
        )
    status = "pending"
    evidence_json = json.dumps(evidence, ensure_ascii=False, allow_nan=False)

    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            if evidence.get("evidence_checked") is not True:
                raise ValueError("relationship source evidence must be explicitly checked")
            if not isinstance(evidence.get("transcript_excerpt"), str) or not evidence["transcript_excerpt"].strip():
                raise ValueError("relationship evidence must include the checked source excerpt")

            cursor.execute(
                "SELECT video_info FROM lessons WHERE id = ?",
                (lesson_id,)
            )
            lesson_row = cursor.fetchone()
            if lesson_row is None:
                raise ValueError("relationship source lesson does not exist")
            try:
                lesson_info = json.loads(lesson_row[0]) if lesson_row[0] else {}
            except (TypeError, json.JSONDecodeError):
                lesson_info = {}
            if (
                not isinstance(lesson_info, dict)
                or lesson_info.get("market_type") != "binary_options_live"
                or lesson_info.get("market_type_explicitly_confirmed") is not True
            ):
                raise ValueError(
                    "strategy relationships require an explicitly confirmed Live Binary Options source lesson"
                )

            cursor.execute("""
                SELECT strategy_records.id, strategy_records.status, lessons.video_info
                FROM strategy_records
                JOIN lessons ON lessons.id = strategy_records.source_lesson_id
                WHERE strategy_records.id IN (?, ?)
            """, (source_id, target_id))
            parent_rows = cursor.fetchall()
            if len(parent_rows) != 2:
                raise ValueError("both related strategy records must exist")
            if any(row[1] != "approved" for row in parent_rows):
                raise ValueError("both strategy records must be approved before linking")
            for parent_row in parent_rows:
                try:
                    parent_lesson_info = (
                        json.loads(parent_row[2]) if parent_row[2] else {}
                    )
                except (TypeError, json.JSONDecodeError):
                    parent_lesson_info = {}
                if (
                    not isinstance(parent_lesson_info, dict)
                    or parent_lesson_info.get("market_type") != "binary_options_live"
                    or parent_lesson_info.get("market_type_explicitly_confirmed") is not True
                ):
                    raise ValueError(
                        "both strategy records require explicitly confirmed Live Binary Options source lessons"
                    )

            cursor.execute("""
                INSERT OR IGNORE INTO strategy_relationships
                (source_strategy_id, target_strategy_id, relation_type,
                 relationship_text, source_lesson_id, evidence_json, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                source_id,
                target_id,
                relation_type,
                relationship_text.strip(),
                lesson_id,
                evidence_json,
                status,
            ))
            cursor.execute("""
                SELECT id FROM strategy_relationships
                WHERE source_strategy_id = ? AND target_strategy_id = ?
                  AND relation_type = ? AND source_lesson_id = ?
            """, (source_id, target_id, relation_type, lesson_id))
            row = cursor.fetchone()
            if row is None:
                raise RuntimeError("strategy relationship could not be persisted")
            return row[0]
    finally:
        connection.close()


def get_pending_strategy_relationships():
    """Return pending relationships with their source evidence."""
    connection = connect_db()
    try:
        cursor = connection.cursor()
        cursor.execute("""
            SELECT id, source_strategy_id, target_strategy_id, relation_type,
                   relationship_text, source_lesson_id, evidence_json, created_at
            FROM strategy_relationships
            WHERE status = 'pending'
            ORDER BY id
        """)
        results = []
        for row in cursor.fetchall():
            try:
                evidence = json.loads(row[6])
            except (TypeError, json.JSONDecodeError):
                evidence = {}
            if not isinstance(evidence, dict):
                evidence = {}
            results.append({
                "id": row[0],
                "source_strategy_id": row[1],
                "target_strategy_id": row[2],
                "relation_type": row[3],
                "relationship_text": row[4],
                "source_lesson_id": row[5],
                "evidence": evidence,
                "created_at": row[7],
            })
        return results
    finally:
        connection.close()


def approve_strategy_relationship(relationship_id):
    """Approve a pending relationship only after both parent records are approved."""
    if (
        isinstance(relationship_id, bool)
        or not isinstance(relationship_id, int)
        or relationship_id <= 0
    ):
        return False

    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT relationships.source_strategy_id,
                       relationships.target_strategy_id,
                       relationships.evidence_json,
                       relationships.source_lesson_id,
                       relationship_lesson.video_info,
                       source.structured_json, source.status,
                       source_lesson.video_info,
                       target.structured_json, target.status,
                       target_lesson.video_info
                FROM strategy_relationships AS relationships
                JOIN lessons AS relationship_lesson
                  ON relationship_lesson.id = relationships.source_lesson_id
                JOIN strategy_records AS source
                  ON source.id = relationships.source_strategy_id
                JOIN lessons AS source_lesson
                  ON source_lesson.id = source.source_lesson_id
                JOIN strategy_records AS target
                  ON target.id = relationships.target_strategy_id
                JOIN lessons AS target_lesson
                  ON target_lesson.id = target.source_lesson_id
                WHERE relationships.id = ? AND relationships.status = 'pending'
            """, (relationship_id,))
            row = cursor.fetchone()
            if row is None:
                return False

            try:
                evidence = json.loads(row[2])
                relationship_lesson = json.loads(row[4]) if row[4] else {}
                source = json.loads(row[5])
                source_lesson = json.loads(row[7]) if row[7] else {}
                target = json.loads(row[8])
                target_lesson = json.loads(row[10]) if row[10] else {}
            except (TypeError, json.JSONDecodeError):
                return False
            if not all(isinstance(item, dict) for item in (
                evidence, relationship_lesson, source, source_lesson,
                target, target_lesson
            )):
                return False
            if (
                relationship_lesson.get("market_type") != "binary_options_live"
                or relationship_lesson.get("market_type_explicitly_confirmed") is not True
                or row[6] != "approved"
                or row[9] != "approved"
                or source_lesson.get("market_type") != "binary_options_live"
                or source_lesson.get("market_type_explicitly_confirmed") is not True
                or target_lesson.get("market_type") != "binary_options_live"
                or target_lesson.get("market_type_explicitly_confirmed") is not True
                or not isinstance(evidence.get("transcript_excerpt"), str)
                or not evidence["transcript_excerpt"].strip()
                or evidence.get("evidence_checked") is not True
            ):
                return False
            for parent in (source, target):
                if (
                    parent.get("human_verified") is not True
                    or parent.get("needs_human_review") is not False
                    or parent.get("market_type") != "binary_options_live"
                    or parent.get("eligible_for_strategy_learning") is not True
                ):
                    return False
            start = evidence.get("start")
            end = evidence.get("end")
            if any(
                not _is_finite_nonnegative_number(value)
                for value in (start, end)
            ) or start >= end:
                return False
            relationship_fps = relationship_lesson.get("fps")
            relationship_frames = relationship_lesson.get("frames")
            if (
                _is_finite_nonnegative_number(relationship_fps)
                and relationship_fps > 0
                and _is_finite_nonnegative_number(relationship_frames)
                and relationship_frames > 0
            ):
                relationship_duration = relationship_frames / relationship_fps
                if (
                    math.isfinite(relationship_duration)
                    and end > relationship_duration
                ):
                    return False

            cursor.execute("""
                SELECT COUNT(*) FROM strategy_records
                WHERE id IN (?, ?) AND status = 'approved'
            """, (row[0], row[1]))
            if cursor.fetchone()[0] != 2:
                return False

            cursor.execute("""
                UPDATE strategy_relationships
                SET status = 'approved'
                WHERE id = ? AND status = 'pending'
            """, (relationship_id,))
            return cursor.rowcount == 1
    finally:
        connection.close()


def reject_strategy_record(record_id):
    """Reject one pending strategy interpretation without deleting its evidence."""
    if isinstance(record_id, bool) or not isinstance(record_id, int) or record_id <= 0:
        return False

    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute("""
                UPDATE strategy_records
                SET status = 'rejected'
                WHERE id = ? AND status = 'pending'
            """, (record_id,))
            return cursor.rowcount == 1
    finally:
        connection.close()


def reject_strategy_relationship(relationship_id):
    """Reject one pending strategy relationship without deleting its evidence."""
    if (
        isinstance(relationship_id, bool)
        or not isinstance(relationship_id, int)
        or relationship_id <= 0
    ):
        return False

    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute("""
                UPDATE strategy_relationships
                SET status = 'rejected'
                WHERE id = ? AND status = 'pending'
            """, (relationship_id,))
            return cursor.rowcount == 1
    finally:
        connection.close()


def approve_strategy_for_signals(
    record_id,
    source_excerpt,
    condition,
    action,
    expiry_seconds,
    source_excerpt_reviewed=False,
    entry_conditions_reviewed=False,
    expiry_reviewed=False,
    chart_frames_reviewed=False,
    signal_direction=None,
    signal_conditions=None,
):
    """Separately approve an already-reviewed strategy for executable signal generation."""
    if signal_direction not in ("CALL", "PUT"):
        return False
    # Executable approval must include explicit OHLC comparisons, not just
    # free-text wording and a direction. This is the evaluator's actual logic.
    if not isinstance(signal_conditions, list) or not 1 <= len(signal_conditions) <= 5:
        return False
    allowed_fields = {
        "latest.open", "latest.high", "latest.low", "latest.close",
        "previous.open", "previous.high", "previous.low", "previous.close",
    }
    allowed_operators = {"gt", "gte", "lt", "lte", "eq"}
    for item in signal_conditions:
        if not isinstance(item, dict) or set(item) != {"left", "operator", "right"}:
            return False
        left = item.get("left")
        operator = item.get("operator")
        if (not isinstance(left, str) or left not in allowed_fields
                or not isinstance(operator, str) or operator not in allowed_operators):
            return False
        right = item.get("right")
        if isinstance(right, dict):
            right_field = right.get("field")
            if (set(right) != {"field"} or not isinstance(right_field, str)
                    or right_field not in allowed_fields):
                return False
        elif not (_is_finite_nonnegative_number(right) and right > 0):
            return False
    if isinstance(record_id, bool) or not isinstance(record_id, int) or record_id <= 0:
        return False
    if isinstance(expiry_seconds, bool) or not isinstance(expiry_seconds, int) or expiry_seconds <= 0:
        return False
    if not all(flag is True for flag in (
        source_excerpt_reviewed, entry_conditions_reviewed, expiry_reviewed,
        chart_frames_reviewed
    )):
        return False
    if not all(isinstance(value, str) and value.strip() for value in (
        source_excerpt, condition, action
    )):
        return False

    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT strategy_records.structured_json,
                       strategy_records.source_lesson_id,
                       strategy_records.status,
                       lessons.video_info,
                       strategy_records.source_rule_id
                FROM strategy_records
                JOIN lessons ON lessons.id = strategy_records.source_lesson_id
                WHERE strategy_records.id = ?
            """, (record_id,))
            row = cursor.fetchone()
            if row is None or row[2] != "approved":
                return False
            try:
                structured = json.loads(row[0])
                video_info = json.loads(row[3]) if row[3] else {}
            except (TypeError, json.JSONDecodeError):
                return False
            if not isinstance(structured, dict) or not isinstance(video_info, dict):
                return False
            if (
                structured.get("market_type") != "binary_options_live"
                or structured.get("eligible_for_strategy_learning") is not True
                or structured.get("human_verified") is not True
                or structured.get("needs_human_review") is not False
                or structured.get("signal_approved") is True
                or structured.get("source_lesson_id") != row[1]
                or video_info.get("market_type") != "binary_options_live"
                or video_info.get("market_type_explicitly_confirmed") is not True
            ):
                return False

            source_evidence = structured.get("source_evidence")
            if not isinstance(source_evidence, dict) or not _has_valid_source_span(source_evidence):
                return False
            fps = video_info.get("fps")
            frame_count = video_info.get("frames")
            if (
                _is_finite_nonnegative_number(fps) and fps > 0
                and _is_finite_nonnegative_number(frame_count) and frame_count > 0
            ):
                source_duration = frame_count / fps
                if math.isfinite(source_duration) and source_evidence["end"] > source_duration:
                    return False

            attestation = source_evidence.get("review_attestation")
            if not isinstance(attestation, dict):
                return False
            if not (
                attestation.get("audio_checked_against_source") is True
                or attestation.get("source_evidence_checked") is True
            ):
                return False
            frame_paths = _candidate_evidence_frame_paths(source_evidence)
            if (
                not frame_paths
                or not all(os.path.isfile(frame_path) for frame_path in frame_paths)
                or attestation.get("linked_chart_frames_checked") is not True
            ):
                return False
            if attestation.get("canonical_rule_review_status") in (
                "existing_chart_evidence_not_reviewed",
                "all_source_audio_not_reviewed",
            ):
                return False
            if row[4] is not None:
                cursor.execute(
                    "SELECT verified FROM trading_rules WHERE id = ?",
                    (row[4],)
                )
                canonical_rule = cursor.fetchone()
                if canonical_rule is None or canonical_rule[0] != 1:
                    return False

            source_evidence["source_excerpt"] = source_excerpt.strip()
            source_evidence["evidence_checked"] = True
            structured["source_evidence"] = source_evidence
            structured["condition"] = condition.strip()
            structured["action"] = action.strip()
            structured["parse_status"] = "explicit_conditional"
            structured["expiry_seconds"] = expiry_seconds
            structured["signal_approved"] = True
            structured["signal_logic"] = {
                "version": 1,
                "direction": signal_direction,
                "conditions": signal_conditions,
            }
            structured["signal_approval"] = {
                "approved_for_signal_generation": True,
                "source_excerpt_reviewed": True,
                "entry_conditions_reviewed": True,
                "expiry_reviewed": True,
                "chart_frames_reviewed": True,
                "structured_logic_reviewed": True,
                "approved_at": datetime.now(timezone.utc).isoformat(),
            }
            cursor.execute("""
                UPDATE strategy_records
                SET structured_json = ?
                WHERE id = ? AND status = 'approved'
            """, (
                json.dumps(structured, ensure_ascii=False, allow_nan=False),
                record_id,
            ))
            return cursor.rowcount == 1
    finally:
        connection.close()


def revoke_strategy_signal_approval(record_id):
    """Disable signal use while preserving the previous approval as audit evidence."""
    if isinstance(record_id, bool) or not isinstance(record_id, int) or record_id <= 0:
        return False
    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT structured_json FROM strategy_records
                WHERE id = ? AND status = 'approved'
            """, (record_id,))
            row = cursor.fetchone()
            if row is None:
                return False
            try:
                structured = json.loads(row[0])
            except (TypeError, json.JSONDecodeError):
                return False
            if not isinstance(structured, dict) or structured.get("signal_approved") is not True:
                return False
            structured["signal_approved"] = False
            approval = structured.get("signal_approval")
            if not isinstance(approval, dict):
                approval = {}
            approval["revoked_at"] = datetime.now(timezone.utc).isoformat()
            approval["approved_for_signal_generation"] = False
            structured["signal_approval"] = approval
            cursor.execute("""
                UPDATE strategy_records SET structured_json = ?
                WHERE id = ? AND status = 'approved'
            """, (
                json.dumps(structured, ensure_ascii=False, allow_nan=False),
                record_id,
            ))
            return cursor.rowcount == 1
    finally:
        connection.close()


def get_approved_strategy_knowledge():
    """Return only human-verified, eligible Live Binary Options strategy records for learners."""
    records = get_strategy_records("approved")
    approved = []
    for record in records:
        strategy = record.get("strategy")
        if not isinstance(strategy, dict):
            continue
        source_evidence = strategy.get("source_evidence")
        manual_evidence_checked = (
            isinstance(source_evidence, dict)
            and source_evidence.get("evidence_type")
            == "manually_reviewed_lesson_observation"
            and source_evidence.get("evidence_checked") is True
            and isinstance(source_evidence.get("source_excerpt"), str)
            and bool(source_evidence["source_excerpt"].strip())
        )
        transcript_checked = (
            record.get("transcription_review_status")
            == "reviewed_against_audio"
        )
        if (
            strategy.get("human_verified") is True
            and strategy.get("needs_human_review") is False
            and strategy.get("market_type") == "binary_options_live"
            and strategy.get("eligible_for_strategy_learning") is True
            and record.get("source_market_type") == "binary_options_live"
            and record.get("source_market_confirmed") is True
            and record.get("status") == "approved"
            and _has_valid_source_span(source_evidence)
            and (
                record.get("source_duration") is None
                or source_evidence["end"] <= record["source_duration"]
            )
            and (manual_evidence_checked or transcript_checked)
        ):
            approved.append(record)
    return approved



def get_approved_learning_context():
    """Build a read-only learner input from approved Live Binary Options knowledge only.

    This is a retrieval boundary, not a model-training or signal-generation
    operation. Both collections are sourced through their dedicated validators.
    """
    return {
        "schema_version": 1,
        "market_type": "binary_options_live",
        "knowledge": get_approved_strategy_knowledge(),
        "relationships": get_approved_strategy_relationships(),
        "learning_enabled": False,
    }


def get_approved_strategy_relationships():
    """Return approved relationships only when both parents remain eligible."""
    connection = connect_db()
    try:
        cursor = connection.cursor()
        cursor.execute("""
            SELECT relationships.id, relationships.source_strategy_id,
                   relationships.target_strategy_id, relationships.relation_type,
                   relationships.relationship_text, relationships.source_lesson_id,
                   relationships.evidence_json, relationships.created_at,
                   source.structured_json, target.structured_json,
                   lessons.video_info, source_lesson.video_info,
                   target_lesson.video_info
            FROM strategy_relationships AS relationships
            JOIN strategy_records AS source
              ON source.id = relationships.source_strategy_id
            JOIN lessons AS source_lesson
              ON source_lesson.id = source.source_lesson_id
            JOIN strategy_records AS target
              ON target.id = relationships.target_strategy_id
            JOIN lessons AS target_lesson
              ON target_lesson.id = target.source_lesson_id
            JOIN lessons ON lessons.id = relationships.source_lesson_id
            WHERE relationships.status = 'approved'
              AND source.status = 'approved'
              AND target.status = 'approved'
            ORDER BY relationships.id
        """)
        results = []
        for row in cursor.fetchall():
            try:
                source = json.loads(row[8])
                target = json.loads(row[9])
                evidence = json.loads(row[6])
                lesson_info = json.loads(row[10]) if row[10] else {}
                source_lesson_info = json.loads(row[11]) if row[11] else {}
                target_lesson_info = json.loads(row[12]) if row[12] else {}
            except (TypeError, json.JSONDecodeError):
                continue
            if not isinstance(source, dict) or not isinstance(target, dict):
                continue
            if not all(isinstance(item, dict) for item in (
                evidence, lesson_info, source_lesson_info, target_lesson_info
            )):
                continue
            if (
                lesson_info.get("market_type") != "binary_options_live"
                or lesson_info.get("market_type_explicitly_confirmed") is not True
                or source_lesson_info.get("market_type") != "binary_options_live"
                or source_lesson_info.get("market_type_explicitly_confirmed") is not True
                or target_lesson_info.get("market_type") != "binary_options_live"
                or target_lesson_info.get("market_type_explicitly_confirmed") is not True
                or evidence.get("evidence_checked") is not True
                or not isinstance(evidence.get("transcript_excerpt"), str)
                or not evidence["transcript_excerpt"].strip()
            ):
                continue
            parents = (source, target)
            if not all(
                item.get("human_verified") is True
                and item.get("needs_human_review") is False
                and item.get("market_type") == "binary_options_live"
                and item.get("eligible_for_strategy_learning") is True
                for item in parents
            ):
                continue
            start, end = evidence.get("start"), evidence.get("end")
            if any(
                not _is_finite_nonnegative_number(value)
                for value in (start, end)
            ) or start >= end:
                continue
            relationship_fps = lesson_info.get("fps")
            relationship_frames = lesson_info.get("frames")
            if (
                _is_finite_nonnegative_number(relationship_fps)
                and relationship_fps > 0
                and _is_finite_nonnegative_number(relationship_frames)
                and relationship_frames > 0
            ):
                relationship_duration = relationship_frames / relationship_fps
                if (
                    math.isfinite(relationship_duration)
                    and end > relationship_duration
                ):
                    continue
            results.append({
                "id": row[0],
                "source_strategy_id": row[1],
                "target_strategy_id": row[2],
                "relation_type": row[3],
                "relationship_text": row[4],
                "source_lesson_id": row[5],
                "source_market_type": lesson_info.get("market_type"),
                "source_market_confirmed": (
                    lesson_info.get("market_type_explicitly_confirmed") is True
                ),
                "evidence": evidence,
                "created_at": row[7],
            })
        return results
    finally:
        connection.close()

