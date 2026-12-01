
import sqlite3
import json


DB_NAME = "trading_ai_memory.db"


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
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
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

    cursor.execute("""
        INSERT INTO lessons
        (lesson_name, transcript, video_info, frames)
        VALUES (?, ?, ?, ?)
    """, (
        lesson_name,
        json.dumps(transcript, ensure_ascii=False),
        json.dumps(video_info, ensure_ascii=False),
        json.dumps(frames, ensure_ascii=False)
    ))

    lesson_id = cursor.lastrowid

    connection.commit()
    connection.close()

    return lesson_id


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

    evidence = {
        "start": rule.get("start"),
        "end": rule.get("end"),
        "source_segment_index": rule.get("source_segment_index"),
        "sentence_index": rule.get("sentence_index"),
        "related_frames": rule.get("related_frames", []),
        "occurrences": rule.get("occurrences", [])
    }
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

def save_lesson_with_rules(lesson_name, transcript, video_info, frames, rules):
    """Atomically save a lesson, Strong rules, and pending Review candidates."""
    connection = connect_db()
    saved_count = 0
    duplicate_count = 0

    try:
        cursor = connection.cursor()
        cursor.execute("""
            INSERT INTO lessons
            (lesson_name, transcript, video_info, frames)
            VALUES (?, ?, ?, ?)
        """, (
            lesson_name,
            json.dumps(transcript, ensure_ascii=False),
            json.dumps(video_info, ensure_ascii=False),
            json.dumps(frames, ensure_ascii=False)
        ))
        lesson_id = cursor.lastrowid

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

        review_saved = 0
        for rule in rules if isinstance(rules, list) else []:
            if not isinstance(rule, dict) or rule.get("confidence_level") != "review":
                continue

            rule_text = rule.get("rule_text")
            if not isinstance(rule_text, str) or not rule_text.strip():
                continue
            normalized = " ".join(rule_text.casefold().split())
            evidence = {
                "start": rule.get("start"),
                "end": rule.get("end"),
                "source_segment_index": rule.get("source_segment_index"),
                "sentence_index": rule.get("sentence_index"),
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


def get_pending_rule_candidates():
    """Return Review candidates with their source lesson and chart evidence."""
    connection = connect_db()
    try:
        cursor = connection.cursor()
        cursor.execute("""
            SELECT candidates.id, candidates.source_lesson_id,
                   lessons.lesson_name, candidates.rule_text,
                   candidates.evidence_json, candidates.created_at,
                   lessons.transcript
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
                "created_at": row[5]
            })
        return results
    finally:
        connection.close()


def approve_review_candidate(candidate_id):
    """Approve one pending candidate and add it as a verified trading rule."""
    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute("""
                SELECT source_lesson_id, rule_text, normalized_text, evidence_json
                FROM rule_candidates
                WHERE id = ? AND status = 'pending'
            """, (candidate_id,))
            candidate = cursor.fetchone()
            if candidate is None:
                return False

            lesson_id, rule_text, normalized, evidence_json = candidate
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
                # Explicit teacher-rule approval also verifies the canonical duplicate.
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

            try:
                evidence = json.loads(evidence_json) if evidence_json else {}
            except (TypeError, json.JSONDecodeError):
                evidence = {}
            if not isinstance(evidence, dict):
                evidence = {}

            _save_rule_evidence(
                cursor, rule_id, lesson_id, evidence
            )
            cursor.execute("""
                UPDATE rule_candidates SET status = ?
                WHERE id = ? AND status = 'pending'
            """, (status, candidate_id))
            return cursor.rowcount == 1
    finally:
        connection.close()


def reject_review_candidate(candidate_id):
    """Reject one pending candidate without adding it to trading rules."""
    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()
            cursor.execute("""
                UPDATE rule_candidates SET status = 'rejected'
                WHERE id = ? AND status = 'pending'
            """, (candidate_id,))
            return cursor.rowcount == 1
    finally:
        connection.close()


def approve_review_rule(rule, lesson_id):
    if rule.get("confidence_level") != "review":
        print("Only Review Rules can be approved here.")
        return False

    connection = connect_db()
    try:
        with connection:
            cursor = connection.cursor()

            cursor.execute("SELECT 1 FROM lessons WHERE id = ?", (lesson_id,))
            if cursor.fetchone() is None:
                print("Source lesson does not exist; review rule was not saved.")
                return False

            rule_text = rule["rule_text"]
            normalized = " ".join(rule_text.casefold().split())

            cursor.execute("SELECT id, rule_description FROM trading_rules")
            existing_rules = {
                " ".join(row[1].casefold().split()): row[0]
                for row in cursor.fetchall()
            }

            if normalized in existing_rules:
                rule_id = existing_rules[normalized]
                cursor.execute(
                    "UPDATE trading_rules SET verified = 1 WHERE id = ?",
                    (rule_id,)
                )
                evidence_added = _save_rule_evidence(
                    cursor, rule_id, lesson_id, rule
                )
                message = (
                    "Duplicate Review Rule Linked and Verified!"
                    if evidence_added
                    else "Review Rule Evidence Already Linked."
                )
            else:
                cursor.execute("""
                    INSERT INTO trading_rules
                    (rule_name, rule_description, source_lesson_id, verified)
                    VALUES (?, ?, ?, ?)
                """, (rule_text[:100], rule_text, lesson_id, 1))
                rule_id = cursor.lastrowid
                evidence_added = _save_rule_evidence(
                    cursor, rule_id, lesson_id, rule
                )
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
                   evidence.created_at, lessons.transcript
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
            results_by_id[rule_id]["evidence"].append({
                "id": row[6],
                "source_lesson_id": row[7],
                "lesson_name": row[8],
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
