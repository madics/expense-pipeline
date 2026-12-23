from conftest import make_facts

from expense_pipeline.duplicates import find_duplicates


def test_matches_despite_formatting_differences():
    facts = {
        "1": make_facts(issuer="Café  Ltd.", document_number="12/2026"),
        "2": make_facts(issuer="CAFE LTD", document_number="12-2026"),
        "3": make_facts(issuer="Cafe Ltd", document_number="13/2026"),
    }
    assert find_duplicates(facts, {}) == {"1": ["2"], "2": ["1"]}


def test_lists_all_other_copies_in_claim_order():
    texts = {"9": "same text", "10": "Same  text", "2": "same text"}
    assert find_duplicates({}, texts)["2"] == ["9", "10"]


def test_text_finds_a_copy_the_ai_failed_on():
    assert find_duplicates({"1": make_facts()}, {"1": "x", "2": "x"}) == {"1": ["2"], "2": ["1"]}


def test_missing_numbers_and_empty_texts_never_match():
    facts = {"1": make_facts(document_number=None), "2": make_facts(document_number=None)}
    assert find_duplicates(facts, {"1": "", "2": " "}) == {}
