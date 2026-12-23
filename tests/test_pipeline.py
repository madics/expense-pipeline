import csv
import json

import pytest
from conftest import ROOT, make_facts, make_item

from expense_pipeline import __main__ as cli
from expense_pipeline import pipeline
from expense_pipeline.config import AISettings
from expense_pipeline.errors import ExtractionError, FatalError
from expense_pipeline.models import Category, Document
from expense_pipeline.output import write_results

HEADER = "id,employee,submitted_date,amount_eur,description,document\n"
ROW = {"id": "1", "category": "meal", "amount_eur": "1.00", "decision": "APPROVED"}


class FakeExtractor:
    """Returns prepared facts, or raises the prepared error, for each claim."""

    def __init__(self, answers):
        self.answers = answers

    def extract(self, claim_id, document, description):
        answer = self.answers[claim_id]
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def run_cli(tmp_path, monkeypatch):
    def execute(answers, claims, texts=None):
        (tmp_path / "claims.csv").write_text(HEADER + claims, encoding="utf-8")
        texts = texts or {}

        def load(folder, name):
            default = f"{name} 100/2026 2026-12-01 10.00 40.00"
            return Document(content=b"", text=texts.get(name, default))

        monkeypatch.setattr(pipeline, "load_document", load)
        monkeypatch.setattr(cli, "load_ai_settings", lambda: AISettings("key", "model"))
        monkeypatch.setattr(cli, "OpenAIExtractor", lambda **_: FakeExtractor(answers))
        code = cli.main(
            [
                *("--claims", str(tmp_path / "claims.csv")),
                *("--policy", str(ROOT / "config" / "policy.toml")),
                *("--output", str(tmp_path / "results.csv")),
                *("--audit", str(tmp_path / "audit.jsonl")),
            ]
        )
        return code, tmp_path

    return execute


def read_rows(folder):
    with (folder / "results.csv").open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def test_one_failed_document_does_not_affect_the_others(run_cli):
    answers = {
        "2": make_facts(issuer="A"),
        "1": ExtractionError("the AI service was unavailable after 5 attempts"),
        "3": make_facts(make_item("40.00"), issuer="B"),
    }
    claims = (
        "2,A,2026-12-01,10,Lunch,a.pdf\n1,B,2026-12-01,7.5,Lunch,b.pdf\n"
        "3,C,2026-12-01,40,Dinner,c.pdf\n"
    )
    code, folder = run_cli(answers, claims)
    assert code == 0
    rows = read_rows(folder)
    assert [(row["id"], row["decision"]) for row in rows] == [
        ("2", "APPROVED"),
        ("1", "MANUAL_REVIEW"),
        ("3", "REJECTED"),
    ]
    assert (rows[1]["category"], rows[1]["amount_eur"]) == ("other", "7.50")
    assert "unavailable" in rows[1]["reasoning"] and "should check" in rows[1]["reasoning"]


def test_copy_of_a_failed_document_is_not_approved(run_cli):
    answers = {"1": make_facts(), "2": ExtractionError("it failed")}
    claims = "1,A,2026-12-01,10,Lunch,a.pdf\n2,B,2026-12-01,10,Lunch,b.pdf\n"
    same = "100/2026 2026-12-01 10.00"
    _, folder = run_cli(answers, claims, {"a.pdf": same, "b.pdf": same})
    first, second = read_rows(folder)
    assert first["decision"] == second["decision"] == "MANUAL_REVIEW"
    assert "claim 2" in first["reasoning"] and "claim 1" in second["reasoning"]


def test_invalid_claim_amount_is_reviewed_not_approved(run_cli):
    _, folder = run_cli({"1": make_facts()}, "1,A,2026-12-01,ten,Lunch,a.pdf\n")
    [row] = read_rows(folder)
    assert (row["decision"], row["amount_eur"]) == ("MANUAL_REVIEW", "10.00")


def test_fatal_error_keeps_the_previous_results(run_cli, tmp_path, capsys):
    (tmp_path / "results.csv").write_text("previous", encoding="utf-8")
    answers = {"1": make_facts(), "2": FatalError("The quota is used up.")}
    claims = "1,A,2026-12-01,10,Lunch,a.pdf\n2,B,2026-12-01,10,Lunch,b.pdf\n"
    code, folder = run_cli(answers, claims)
    assert code == 1
    assert capsys.readouterr().err == "Error: The quota is used up.\n"
    assert (folder / "results.csv").read_text(encoding="utf-8") == "previous"


def test_audit_records_facts_and_every_triggered_rule(run_cli):
    facts = make_facts(make_item("40.00", Category.MEAL), suspicious_circumstances="Odd hour.")
    _, folder = run_cli({"1": facts}, "1,A,2026-12-01,10,Lunch,a.pdf\n")
    record = json.loads((folder / "audit.jsonl").read_text(encoding="utf-8"))
    assert record["facts"]["total"] == "40.00"
    assert [finding["code"] for finding in record["findings"]] == [
        "amount_mismatch",
        "suspicious_circumstances",
        "meal_limit",
    ]


@pytest.mark.parametrize(
    "change",
    [
        {"id": "2"},
        {"category": "food"},
        {"decision": "MANUAL REVIEW"},
        {"amount_eur": "1.5"},
        {"reasoning": " "},
    ],
)
def test_invalid_results_are_never_published(tmp_path, change):
    path = tmp_path / "results.csv"
    with pytest.raises(FatalError):
        write_results(path, [ROW | {"reasoning": "Fine."} | change], ["1"])
    assert list(tmp_path.iterdir()) == []
