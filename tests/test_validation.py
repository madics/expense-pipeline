from datetime import date

import pytest
from conftest import make_claim, make_facts, make_item

from expense_pipeline.validation import validate

TEXT = "Seller Ltd No. 100/2026\nDate: 01 Dec 2026\nItem 1 10.00 10.00\nTOTAL 10.00 EUR"


def codes(policy, facts, text=TEXT, claim=None):
    findings = validate(claim or make_claim(), facts, text, policy)
    assert all(finding.blocking and finding.check for finding in findings)
    return {finding.code for finding in findings}


def test_confirmed_facts_have_no_findings(policy):
    assert codes(policy, make_facts()) == set()


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"total": "12.00"}, {"total_mismatch", "unconfirmed_values"}),
        ({"currency": "USD"}, {"foreign_currency"}),
        ({"issue_date": None}, {"missing_date"}),
        ({"issue_date": date(2026, 12, 9)}, {"future_date", "unconfirmed_values"}),
        ({"issue_date": date(212, 2, 12)}, {"unconfirmed_values"}),
        ({"issue_time": "03:10"}, {"unconfirmed_values"}),
        ({"document_number": "999/2026"}, {"unconfirmed_values"}),
        ({"client_name": "Invented Ltd"}, {"unconfirmed_values"}),
    ],
)
def test_wrong_values_are_caught(policy, changes, expected):
    assert codes(policy, make_facts(**changes)) == expected


def test_client_may_be_named_only_in_the_description(policy):
    claim = make_claim(description="Lunch with Müller GmbH")
    assert codes(policy, make_facts(client_name="Muller GmbH"), claim=claim) == set()


def test_invented_line_amounts_are_caught_even_when_they_add_up(policy):
    facts = make_facts(make_item("4.00"), make_item("6.00"))
    assert codes(policy, facts) == {"unconfirmed_values"}


@pytest.mark.parametrize("printed", ["1234.50", "1,234.50", "1.234,50", "-1234,50"])
def test_amount_formats(policy, printed):
    text = f"100/2026 2026-12-01 {printed}"
    assert codes(policy, make_facts(make_item("1234.50")), text) == set()


def test_part_of_a_larger_number_does_not_confirm_an_amount(policy):
    assert codes(policy, make_facts(), "100/2026 1.12.2026 110.00") == {"unconfirmed_values"}


def test_image_only_document_cannot_be_confirmed(policy):
    assert codes(policy, make_facts(), " ") == {"no_text_layer"}


def test_invalid_claim_data_is_reported(policy):
    assert codes(policy, make_facts(), claim=make_claim(problems=("bad",))) == {"invalid_claim"}
