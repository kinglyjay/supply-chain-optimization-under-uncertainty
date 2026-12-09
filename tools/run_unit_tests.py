"""Run every unit test and save each one's outcome and compared values to a JSON file.

    .venv\\Scripts\\python.exe tools\\run_unit_tests.py output.json
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from northstar import testlog  # noqa: E402


def main():
    suite = unittest.TestLoader().discover(str(ROOT / "tests"))
    records = testlog.run_suite(suite)
    with open(sys.argv[1], "w", encoding="utf-8") as handle:
        json.dump(records, handle, indent=1)
    failed = [r for r in records if r["outcome"] != "PASS"]
    print(f"Ran {len(records)} tests; {len(failed)} failed.")
    for r in failed:
        print(f"{r['outcome']} {r['id']}: {r['message']}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
