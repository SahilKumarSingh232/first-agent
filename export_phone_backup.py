"""Export existing SQLite expenses for the mobile app's Restore backup button."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from database import Database
from config import DB_PATH


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="spend-studio-backup.json")
    parser.add_argument("--database", default=str(DB_PATH))
    args = parser.parse_args()
    if not Path(args.database).is_file():
        parser.error("The SQLite database file was not found.")
    rows = Database(args.database).list_expenses()
    backup = {"format": "spend-studio", "version": 1,
              "exported_at": datetime.now(timezone.utc).isoformat(), "expenses": rows}
    # Exclusive creation prevents accidentally overwriting an earlier backup.
    with Path(args.output).open("x", encoding="utf-8") as output:
        json.dump(backup, output, indent=2, ensure_ascii=False)
    print(f"Exported {len(rows)} expenses to {args.output}")


if __name__ == "__main__":
    main()
