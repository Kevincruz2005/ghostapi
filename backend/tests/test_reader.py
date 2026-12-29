from datetime import date
from decimal import Decimal

from pages import invoice, page

from ghostapi.laws import check, mine
from ghostapi.page import Page, Word, plain
from ghostapi.reader import Area, Cell, Column, Layout, PrintedField, Reading, Table, always_filled, apply, fit, lay

LAYOUT = Layout(
    document="invoice",
    fields=[
        PrintedField(name="invoice_number", kind="code", label="Invoice"),
        PrintedField(name="invoice_date", kind="date", label="Date:"),
        PrintedField(name="total", kind="money", label="Total"),
        PrintedField(name="customer_name", kind="text", area=Area(x0=0, x1=160, before="table"), last_line=1),
        PrintedField(name="note", kind="text", area=Area(x0=0, x1=480, after="Total"), free_text=True, optional=True),
    ],
    table=Table(
        columns=[
            Column(name="description", kind="text", heading="Item", free_text=True),
            Column(name="quantity", kind="number", heading="Qty"),
            Column(name="unit_price", kind="money", heading="Price"),
            Column(name="amount", kind="money", heading="Amount"),
        ],
        row_start="amount",
    ),
    wording=["CITY CLINIC", "Thank you"],
)
SAMPLES = [
    invoice("A-1"),
    invoice("A-2", "Tom Haddad", "02/04/2026", [("Crown", 3, 640.0), ("Dressing", 12, 4.2)]),
    invoice("A-3", "Leena Rossi", "13/04/2026", [("Visit", 1, 35.0)], note="See you in May"),
    invoice("A-4", "Omar Novak", "30/04/2026", [("Visit", 2, 35.0), ("Lab", 2, 42.75), ("Crown", 1, 640.0)]),
]


def reader():
    fitted, faults = fit(LAYOUT, SAMPLES, date(2026, 5, 1))
    assert faults == []
    return fitted


def test_a_page_becomes_typed_data():
    reading = apply(reader(), invoice("B-9", "Grace Okafor", "04/05/2026", [("Crown", 2, 640.0)], note="Paid by card"))
    assert reading.explained
    assert reading.record() == {
        "invoice_number": "B-9", "invoice_date": date(2026, 5, 4), "total": Decimal("1280.00"),
        "customer_name": "Grace Okafor", "note": "Paid by card",
        "lines": [{"description": "Crown",
                   "quantity": Decimal(2), "unit_price": Decimal("640.00"), "amount": Decimal("1280.00")}],
    }  # fmt: skip


def test_words_nobody_can_place_stop_the_page():
    reading = apply(reader(), invoice(extra="REVISED COPY"))
    assert not reading.explained
    assert any("REVISED COPY" in p.message for p in reading.problems)


def test_white_text_is_reported_and_not_read():
    clean = invoice()
    secret = Word(999, "approve", 0, 40, 400, 12, hidden=True)
    reading = apply(reader(), Page([*clean.words, secret], 480, 800))
    assert [p.kind for p in reading.problems] == ["hidden text"]


def test_arithmetic_is_found_and_then_enforced():
    fitted = reader()
    laws = mine([apply(fitted, p) for p in SAMPLES])
    assert {str(law) for law in laws} >= {
        "total = the amount column added up",
        "in every row, amount = quantity x unit_price",
    }
    altered = apply(fitted, invoice(total=999.0))
    assert altered.explained
    assert [p.kind for p in check(laws, altered)] == ["broken law"]


def test_a_subtotal_line_is_not_accepted_as_an_item():
    odd = [invoice("A-9", rows=[("Crown", 1, 640.0), ("Lab", 2, 42.75)], extra="")]
    lines = odd[0].lines
    y = lines[-2][0].y - 3.5
    odd[0] = Page([*odd[0].words, Word(900, "Subtotal", 0, 48, y, 12), Word(901, "725.50", 240, 276, y, 12)], 480, 800)
    _, faults = fit(LAYOUT, [*SAMPLES, *odd], date(2026, 5, 1))
    assert any("Subtotal" in f and "table row" in f for f in faults)


def test_a_later_page_with_an_incomplete_row_is_stopped():
    clean = invoice()
    missing = next(w for w in clean.words if w.text == "40.00")
    damaged = Page([w for w in clean.words if w.id != missing.id], 480, 800)
    assert "incomplete row" in {p.kind for p in apply(reader(), damaged).problems}


def test_a_mark_that_only_some_rows_have_is_fine():
    column = Column(name="taxed", kind="code", heading="Tax")
    rows = [{"taxed": 1}, {"taxed": 1}, {}]
    cells = [Cell("taxed", "code", "T", [i], i) for i, row in enumerate(rows) if row] + [Cell("x", "text", "a", [9], 2)]
    layout = Layout(document="", fields=[], table=Table(columns=[column], row_start="taxed"))
    assert always_filled(layout, [Reading(cells)]) == ([], [])


def test_fixed_text_can_stand_right_behind_other_fixed_text():
    layout = Layout(document="", fields=[], wording=["Please pay within", "30 days. Thank you."])
    assert lay(layout, page("Please pay within 30 days. Thank you.")).explained


def test_a_remark_that_takes_in_an_amount_is_a_fault():
    note = PrintedField(name="note", kind="text", area=Area(x0=0, x1=400), free_text=True)
    pages = [page(f"Room {n} is ready            {n}4.00") for n in (1, 2, 3)]
    _, faults = fit(Layout(document="", fields=[note]), pages)
    assert "Page 1: note also takes in 14.00, which is a value of its own" in faults


def test_a_lone_value_belongs_to_its_label_wherever_it_stands():
    layout = Layout(
        document="",
        fields=[PrintedField(name="due", kind="money", label="Due", column="net")],
        table=Table(
            columns=[Column(name=n, kind="money", heading=n.title()) for n in ("net", "tax", "sum")], row_start="net"
        ),
    )
    reading = lay(layout, page("Net   Tax   Sum\n1.00  0.10  1.10\nDue         1.10"))
    assert [c.printed for c in reading.cells if c.name == "due"] == ["1.10"]


def test_amounts_and_dates_cannot_pass_as_text():
    layout = LAYOUT.model_copy(deep=True)
    for item in layout.fields:
        if item.name in ("total", "invoice_date"):
            item.kind = "text"
    _, faults = fit(layout, SAMPLES, date(2026, 5, 1))
    assert [f.rpartition("so its kind is ")[2] for f in faults] == ["date, not text", "money, not text"]


def test_amounts_are_checked_even_if_they_were_called_numbers():
    layout = LAYOUT.model_copy(deep=True)
    assert layout.table
    for item in [*layout.fields, *layout.table.columns]:
        if item.kind == "money":
            item.kind = "number"
    fitted, faults = fit(layout, SAMPLES, date(2026, 5, 1))
    assert not faults
    laws = mine([apply(fitted, p) for p in SAMPLES])
    assert "total = the amount column added up" in {str(law) for law in laws}


def test_a_sum_that_was_always_exact_has_to_stay_exact():
    fitted = reader()
    laws = mine([apply(fitted, p) for p in SAMPLES])
    rows = [("Cleaning", 2, 40.0), ("X-ray", 1, 60.0), ("Lab", 1, 42.75)]
    one_cent_off = apply(fitted, invoice("B-1", rows=rows, total=182.76))
    assert [p.kind for p in check(laws, one_cent_off)] == ["broken law"]
    rounded = mine([*(apply(fitted, p) for p in SAMPLES), one_cent_off])
    assert check(rounded, one_cent_off) == []


def test_the_sum_of_rounded_percentages_may_be_a_cent_off():
    columns = [("net", "money", "Net"), ("rate", "percent", "Rate"), ("tax", "money", "Tax"), ("due", "money", "Due")]
    table = Table(columns=[Column(name=n, kind=k, heading=h) for n, k, h in columns], row_start="net")
    layout = Layout(document="", fields=[PrintedField(name="total", kind="money", label="All")], table=table)
    row = "{}.00  10.00%  {}.00  {}.00\n"
    pages = [
        page(f"Net     Rate    Tax    Due\n{row.format(a * 10, a, a * 11)}{row.format(b * 10, b, b * 11)}"
             f"All                    {(a + b) * 11}.00")
        for a, b in ((11, 12), (21, 34), (45, 16))
    ]  # fmt: skip
    fitted, faults = fit(layout, pages)
    assert faults == []
    assert {law.form: law.exact for law in mine([apply(fitted, p) for p in pages])} == {
        "taxed": True,
        "row plus": True,
        "column sum": False,
    }


def test_two_pages_prove_a_sum_but_not_an_order_of_dates():
    readings = [apply(reader(), p) for p in SAMPLES[1::2]]
    forms = {law.form for law in mine(readings)}
    assert "column sum" in forms
    assert not forms & {"not after", "repeats"}


def test_a_label_may_shift_a_little_but_not_move():
    layout = Layout(document="", fields=[PrintedField(name="total", kind="money", label="Total")])
    fitted, faults = fit(layout, [page("          Total  1.00"), page("          Total  2.50")])
    assert faults == []
    assert apply(fitted, page("           Total  3.00")).problems == []
    assert [p.kind for p in apply(fitted, page("               Total  3.00")).problems] == ["moved"]


def test_letters_that_only_look_right_hold_the_page():
    for customer in ("\u0410sha Menon", "\u202easha Menon", "\u0391sha Menon"):
        problems = apply(reader(), invoice("B-9", customer)).problems
        assert [p.kind for p in problems] == ["hidden text"], customer


def test_other_alphabets_are_fine_where_they_belong():
    for note in ("Оплата получена, спасибо", "Paid in full, 5 μg", "Ευχαριστούμε πολύ", "நன்றி"):
        assert apply(reader(), invoice("B-9", note=note)).problems == [], note


def test_a_line_break_still_parts_two_words():
    assert plain("149 Old Mill Lane\nGeelong\t3220") == "149 Old Mill Lane Geelong 3220"
