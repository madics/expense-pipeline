import io
from decimal import Decimal

import pytest
from pypdf import PdfWriter

from expense_pipeline.errors import ExtractionError, FatalError
from expense_pipeline.loading import load_claims, load_document

HEADER = "id,employee,submitted_date,amount_eur,description,document\n"


def write(tmp_path, text):
    path = tmp_path / "claims.csv"
    path.write_text(text, encoding="utf-8")
    return path


def test_loads_quoted_and_accented_values(tmp_path):
    path = write(tmp_path, HEADER + '1,Đorđe,2026-12-01,-12.5,"Lunch, client",a.pdf\n')
    [claim] = load_claims(path)
    assert claim.employee == "Đorđe"
    assert claim.description == "Lunch, client"
    assert claim.amount == Decimal("-12.5")
    assert claim.problems == ()


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("id,employee\n1,Ana\n", "missing columns"),
        (HEADER, "no claims"),
        (HEADER + "7,A,2026-12-01,1,x,a.pdf\n7,B,2026-12-01,1,x,b.pdf\n", "repeated claim ids: 7"),
        (HEADER + ",A,2026-12-01,1,x,a.pdf\n", "without an id"),
    ],
)
def test_structural_problems_are_fatal(tmp_path, text, message):
    with pytest.raises(FatalError, match=message):
        load_claims(write(tmp_path, text))


def test_missing_file_is_fatal(tmp_path):
    with pytest.raises(FatalError, match="Cannot read"):
        load_claims(tmp_path / "claims.csv")


@pytest.mark.parametrize("amount", ["abc", "", "NaN", "Infinity"])
def test_bad_cells_only_mark_their_own_claim(tmp_path, amount):
    text = HEADER + f"1,A,2026-13-01,{amount},x,a.pdf\n2,B,2026-12-01,5,x,b.pdf\n"
    broken, valid = load_claims(write(tmp_path, text))
    assert broken.amount is None and broken.submitted_date is None
    assert len(broken.problems) == 2
    assert valid.problems == ()


def test_reads_pdf(tmp_path):
    buffer = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.write(buffer)
    (tmp_path / "a.pdf").write_bytes(buffer.getvalue())
    assert load_document(tmp_path, "a.pdf").content == buffer.getvalue()


@pytest.mark.parametrize("name", ["missing.pdf", "damaged.pdf", "../outside.pdf", ""])
def test_unusable_documents_raise_a_claim_level_error(tmp_path, name):
    (tmp_path / "damaged.pdf").write_bytes(b"not a pdf")
    with pytest.raises(ExtractionError):
        load_document(tmp_path, name)
