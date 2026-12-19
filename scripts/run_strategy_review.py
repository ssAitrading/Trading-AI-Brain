"""Launch the Streamlit review UI against a selected SQLite database.

This keeps smoke-test review data separate from the default project database.
Run from the repository root:
    python scripts/run_strategy_review.py --database lesson_review_artifacts_dpm2ka0h/trading_ai_memory.db
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Open the strategy review dashboard using a chosen SQLite database."
    )
    parser.add_argument(
        "--database",
        required=True,
        help="Path to an existing Trading AI SQLite database.",
    )
    args = parser.parse_args()

    database_path = Path(args.database).expanduser()
    if not database_path.is_absolute():
        database_path = (ROOT / database_path).resolve()
    if not database_path.is_file():
        parser.error(f"Database file does not exist: {database_path}")

    # Set the database path before Streamlit executes main.py. The app imports
    # this module in the same Python process, so all database helpers use it.
    import lesson_database

    lesson_database.DB_NAME = str(database_path)

    try:
        from streamlit.web import cli as stcli
    except ImportError as exc:
        parser.error(f"Streamlit is not installed in this environment: {exc}")

    sys.argv = ["streamlit", "run", str(ROOT / "main.py")]
    result = stcli.main()
    return int(result or 0)


if __name__ == "__main__":
    raise SystemExit(main())
