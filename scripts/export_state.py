"""Export plugin SQLite state to a new directory; use the same plugin version when restoring."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plugin.core.storage import SQLiteStateStore  # noqa: E402

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_directory", type=Path)
    parser.add_argument("destination", type=Path, help="Must not exist yet")
    args = parser.parse_args()
    if not (args.data_directory / "state.sqlite3").is_file():
        parser.error("state.sqlite3 does not exist")
    print(
        f"Exported {SQLiteStateStore(args.data_directory).export_json(args.destination)} state records"
    )
