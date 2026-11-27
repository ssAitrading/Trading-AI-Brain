
import sqlite3
import json


DB_NAME = "trading_ai_memory.db"


def connect_db():
    return sqlite3.connect(DB_NAME)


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


def save_trading_rules(rules, lesson_id):
    connection = connect_db()
    cursor = connection.cursor()

    saved_count = 0

    for rule in rules:
        if rule.get("confidence_level") != "strong":
            continue

        cursor.execute("""
            INSERT INTO trading_rules
            (rule_name, rule_description, source_lesson_id, verified)
            VALUES (?, ?, ?, ?)
        """, (
            rule["rule_text"][:100],
            rule["rule_text"],
            lesson_id,
            0
        ))
        saved_count += 1

    connection.commit()
    connection.close()

    print(f"Strong Trading Rules Saved: {saved_count}")
def approve_review_rule(rule, lesson_id):
    if rule.get("confidence_level") != "review":
        print("Only Review Rules can be approved here.")
        return False

    connection = connect_db()
    cursor = connection.cursor()

    cursor.execute("""
        INSERT INTO trading_rules
        (rule_name, rule_description, source_lesson_id, verified)
        VALUES (?, ?, ?, ?)
    """, (
        rule["rule_text"][:100],
        rule["rule_text"],
        lesson_id,
        1
    ))

    connection.commit()
    connection.close()

    print("Review Rule Approved and Saved!")
    return True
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