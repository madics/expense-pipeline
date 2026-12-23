"""Compare pipeline results with hand-labelled expectations.

Usage: python eval/evaluate.py results.csv [more_runs.csv ...]

Exits with code 1 when a run misses a threshold or when runs disagree with each other.
The labels are our own reading of the policy, not an official answer key.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

EXPECTED = Path(__file__).with_name("expected.csv")
FIELDS = ("category", "amount_eur", "decision")
THRESHOLDS = {"category": 0.95, "amount_eur": 1.0, "decision": 0.95}


def read(path: Path) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as file:
        return {row["id"]: row for row in csv.DictReader(file)}


def evaluate(expected: dict, actual: dict) -> bool:
    if expected.keys() != actual.keys():
        print(f"  FAIL  claim ids differ: {sorted(expected.keys() ^ actual.keys())}")
        return False
    passed = True
    for field in FIELDS:
        wrong = [key for key in expected if expected[key][field] != actual[key][field]]
        share = 1 - len(wrong) / len(expected)
        ok = share >= THRESHOLDS[field]
        passed &= ok
        print(f"  {'ok  ' if ok else 'FAIL'}  {field}: {share:.1%}")
        for key in wrong:
            print(f"        claim {key}: {expected[key][field]} -> {actual[key][field]}")
    false_approvals = [
        key
        for key in expected
        if actual[key]["decision"] == "APPROVED" and expected[key]["decision"] != "APPROVED"
    ]
    reviews = sum(row["decision"] == "MANUAL_REVIEW" for row in actual.values())
    print(f"  {'FAIL' if false_approvals else 'ok  '}  wrong approvals: {len(false_approvals)}")
    print(f"        manual review share: {reviews / len(actual):.1%}")
    return passed and not false_approvals


def is_stable(runs: list[dict]) -> bool:
    unstable = [
        key
        for key in runs[0]
        if len({tuple(run.get(key, {}).get(field) for field in FIELDS) for run in runs}) > 1
    ]
    print(f"Stability over {len(runs)} runs: {len(unstable)} claims changed {unstable or ''}")
    return not unstable


def main(paths: list[str]) -> int:
    if not paths:
        print(__doc__)
        return 2
    expected = read(EXPECTED)
    runs, passed = [], True
    for path in paths:
        print(path)
        runs.append(read(Path(path)))
        passed &= evaluate(expected, runs[-1])
    if len(runs) > 1:
        passed &= is_stable(runs)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
