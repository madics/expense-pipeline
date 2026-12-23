import pytest
from conftest import make_facts

from expense_pipeline.models import Category, Decision, Finding
from expense_pipeline.reasoning import explain

REJECT = Finding("limit", Decision.REJECTED, "the limit is exceeded")
REVIEW = Finding("odd", Decision.MANUAL_REVIEW, "the time is unusual", "the time")


def test_rejection_names_only_the_violations():
    text = explain(Decision.REJECTED, Category.MEAL, [REVIEW, REJECT], make_facts())
    assert text == "The limit is exceeded."


def test_review_says_what_to_check_with_unreliable_data_first():
    unreliable = Finding("sum", Decision.MANUAL_REVIEW, "the lines do not add up", "the sum", True)
    text = explain(Decision.MANUAL_REVIEW, Category.MEAL, [REVIEW, unreliable], None)
    assert text == (
        "The lines do not add up; the time is unusual. "
        "The reviewer should check the sum, and the time."
    )


def test_approval_states_amount_and_purpose():
    text = explain(Decision.APPROVED, Category.MEAL, [], make_facts(purpose_summary="team trip."))
    assert "10.00 EUR meal" in text and text.endswith("Purpose: team trip.")


def test_approval_without_facts_is_a_bug():
    with pytest.raises(ValueError):
        explain(Decision.APPROVED, Category.MEAL, [], None)
