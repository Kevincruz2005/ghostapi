from clinic import CUSTOMERS, SAMPLES, learned

from ghostapi.attack import protection
from ghostapi.laws import Law, check
from ghostapi.reader import Cell, Reading


def test_misprints_show_which_values_code_would_not_notice():
    found = {p.name: p for p in protection(*learned(), SAMPLES, CUSTOMERS)}
    # A cent or two is within rounding, so a few changed totals do pass.
    assert found["total"].caught > 0.8 * found["total"].tried > 0
    assert found["lines.quantity"].caught == found["lines.quantity"].tried > 0
    assert found["invoice_number"].caught == 0, "nothing on the page can confirm an invoice number"


def test_a_row_date_that_always_repeats_the_invoice_date_is_a_check():
    law = Law(form="repeats", parts=("lines.date",), result="invoice_date")
    cells = [
        Cell("invoice_date", "date", "01/02/26", [1], value="same"),
        Cell("date", "date", "09/02/26", [2], 0, value="other"),
    ]
    assert [p.kind for p in check([law], Reading(cells))] == ["broken law"]
    cells[1].value = "same"
    assert check([law], Reading(cells)) == []
