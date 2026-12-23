from decimal import Decimal

import pytest
from conftest import make_claim, make_facts, make_item

from expense_pipeline.models import Category, Decision, Finding, StatedEvent
from expense_pipeline.policy import choose_category, decide, evaluate

APPROVED, REJECTED, REVIEW = Decision.APPROVED, Decision.REJECTED, Decision.MANUAL_REVIEW


def review(policy, facts, claimed=None):
    claim = make_claim(str(facts.total) if claimed is None else claimed)
    findings = evaluate(claim, facts, policy)
    return decide(findings), {finding.code for finding in findings}


@pytest.mark.parametrize(
    ("category", "amount", "changes", "expected"),
    [
        (Category.MEAL, "30.00", {}, APPROVED),
        (Category.MEAL, "30.01", {}, REJECTED),
        (Category.MEAL, "80.00", {"client_name": "Client Ltd"}, APPROVED),
        (Category.MEAL, "80.01", {"client_name": "Client Ltd"}, REJECTED),
        (Category.EQUIPMENT, "200.00", {}, APPROVED),
        (Category.EQUIPMENT, "200.01", {}, REVIEW),
        (Category.SOFTWARE, "200.01", {}, REVIEW),
        (Category.SERVICES, "200.01", {}, REVIEW),
        (Category.OTHER, "5.00", {}, REVIEW),
    ],
)
def test_category_limits(policy, category, amount, changes, expected):
    facts = make_facts(make_item(amount, category), **changes)
    assert review(policy, facts)[0] is expected


@pytest.mark.parametrize(
    ("amount", "nights", "expected"),
    [
        ("120.00", 1, APPROVED),
        ("120.01", 1, REJECTED),
        ("240.00", 2, APPROVED),
        ("240.02", 2, REJECTED),
        ("100.00", None, REVIEW),
        ("100.00", 0, REVIEW),
    ],
)
def test_accommodation_limit_is_per_night(policy, amount, nights, expected):
    facts = make_facts(make_item(amount, Category.ACCOMMODATION, nights=nights))
    assert review(policy, facts)[0] is expected


def test_accommodation_limit_ignores_meal_and_parking_on_the_same_bill(policy):
    facts = make_facts(
        make_item("120.00", Category.ACCOMMODATION, nights=1),
        make_item("25.00", Category.MEAL),
        make_item("15.00", Category.TRANSPORT, transport_kind="other"),
    )
    assert review(policy, facts) == (APPROVED, set())


def test_meal_limit_applies_to_the_sum_of_meal_lines(policy):
    facts = make_facts(make_item("20.00"), make_item("20.00"))
    assert review(policy, facts) == (REJECTED, {"meal_limit"})


def test_purchase_limit_applies_to_the_combined_total(policy):
    facts = make_facts(
        make_item("150.00", Category.EQUIPMENT), make_item("60.00", Category.SOFTWARE)
    )
    assert review(policy, facts) == (REVIEW, {"purchase_limit"})


@pytest.mark.parametrize("flag", ["is_alcohol", "is_personal"])
def test_non_reimbursable_items(policy, flag):
    excluded = make_item("5.00", **{flag: True})
    assert review(policy, make_facts(excluded))[0] is REJECTED
    assert review(policy, make_facts(excluded, make_item("5.00")))[0] is REVIEW


@pytest.mark.parametrize(("claimed", "expected"), [("10.01", APPROVED), ("10.02", REJECTED)])
def test_claimed_amount_must_match(policy, claimed, expected):
    assert review(policy, make_facts(), claimed)[0] is expected


@pytest.mark.parametrize(("kind", "expected"), [("public", APPROVED), ("taxi", REJECTED)])
def test_only_public_transport_needs_no_purpose(policy, kind, expected):
    item = make_item("10.00", Category.TRANSPORT, transport_kind=kind)
    assert review(policy, make_facts(item, purpose_is_clear=False))[0] is expected


def test_suspicion_and_harmless_mismatch_go_to_review(policy):
    suspicious = make_facts(suspicious_circumstances="The ride was at 03:00.")
    mismatch = make_facts(matches_description=False, mismatch_reason="It shows a chair.")
    assert review(policy, suspicious) == (REVIEW, {"suspicious_circumstances"})
    assert review(policy, mismatch) == (REVIEW, {"description_mismatch"})


def test_credit_note_is_always_reviewed_and_skips_limits(policy):
    facts = make_facts(make_item("-500.00", is_alcohol=True), document_kind="credit_note")
    assert review(policy, facts) == (REVIEW, {"credit_note"})
    assert review(policy, facts, claimed="500.00")[0] is REVIEW


def test_clear_violation_wins_over_a_reason_for_review(policy):
    facts = make_facts(make_item("31.00"), suspicious_circumstances="Odd hour.")
    assert review(policy, facts)[0] is REJECTED


def test_unreliable_data_wins_over_a_violation():
    violation = Finding("meal_limit", REJECTED, "too expensive")
    unreliable = Finding("total", REVIEW, "total not confirmed", "the total", blocking=True)
    assert decide([violation, unreliable]) is REVIEW


def test_category_with_the_largest_total_wins():
    items = [
        make_item("40.00", Category.SOFTWARE),
        make_item("30.00", Category.EQUIPMENT),
        make_item("30.00", Category.EQUIPMENT),
    ]
    assert choose_category(items) is Category.EQUIPMENT
    assert choose_category([]) is Category.OTHER


def test_credit_note_category_uses_absolute_amounts():
    items = [make_item("5.00", Category.SERVICES), make_item("-20.00", Category.EQUIPMENT)]
    assert choose_category(items) is Category.EQUIPMENT


def test_same_facts_give_the_same_findings(policy):
    facts = make_facts(make_item("95.00"), client_name="Client Ltd")
    claim = make_claim(str(Decimal("90")))
    assert evaluate(claim, facts, policy) == evaluate(claim, facts, policy)


@pytest.mark.parametrize(
    ("usual", "printed", "expected"),
    [
        (("08:00", "18:00"), "05:00", APPROVED),
        (("08:00", "18:00"), "04:59", REVIEW),
        (("08:00", "18:00"), "21:00", APPROVED),
        (("08:00", "18:00"), "21:01", REVIEW),
        (("20:00", "02:00"), "04:30", APPROVED),
        (("20:00", "02:00"), "12:00", REVIEW),
        (("00:00", "23:59"), "03:00", APPROVED),
        (("08:00", "18:00"), None, APPROVED),
    ],
)
def test_time_is_compared_with_the_usual_hours_of_the_event(policy, usual, printed, expected):
    event = StatedEvent(name="meeting", usual_start=usual[0], usual_end=usual[1])
    taxi = make_item("10.00", Category.TRANSPORT, transport_kind="taxi")
    bus = make_item("10.00", Category.TRANSPORT, transport_kind="public")
    assert review(policy, make_facts(taxi, stated_event=event, issue_time=printed))[0] is expected
    assert review(policy, make_facts(bus, stated_event=event, issue_time=printed))[0] is APPROVED
