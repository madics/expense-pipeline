"""Step 7: check and write results.csv and the audit log."""

from __future__ import annotations

import csv
import json
import os
from collections.abc import Iterable, Sequence
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from .errors import FatalError
from .models import Category, Decision, round_money

RESULT_COLUMNS = ("id", "category", "amount_eur", "decision", "reasoning")


def write_results(path: Path, rows: Sequence[dict[str, str]], claim_ids: Sequence[str]) -> None:
    """Replace the results only after the new file has been written and checked."""
    temporary = path.with_name(f"{path.name}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with temporary.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, RESULT_COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        check_results(temporary, claim_ids)
        os.replace(temporary, path)
    except OSError as error:
        raise FatalError(f"Cannot write {path}: {error.strerror}. Is it open elsewhere?") from error
    finally:
        temporary.unlink(missing_ok=True)


def check_results(path: Path, claim_ids: Sequence[str]) -> None:
    """Read the file back and verify every requirement on its format."""
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)
    if tuple(reader.fieldnames or ()) != RESULT_COLUMNS:
        raise FatalError("The results have unexpected columns")
    if [row["id"] for row in rows] != list(claim_ids):
        raise FatalError("The results do not contain exactly one row per claim, in order")
    for row in rows:
        valid = (
            row["category"] in set(Category)
            and row["decision"] in set(Decision)
            and row["amount_eur"] == f"{round_money(Decimal(row['amount_eur'])):.2f}"
            and row["reasoning"].strip()
        )
        if not valid:
            raise FatalError(f"The result for claim {row['id']} is not valid")


def write_audit(path: Path, outcomes: Iterable) -> None:
    """Record facts, triggered rules and the decision for each claim, one JSON per line."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as file:
        for outcome in outcomes:
            record = {
                "claim": asdict(outcome.claim),
                "facts": outcome.facts.model_dump(mode="json") if outcome.facts else None,
                "findings": [asdict(finding) for finding in outcome.findings],
                "result": asdict(outcome.result),
            }
            file.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
