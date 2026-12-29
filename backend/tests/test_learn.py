import pytest
from clinic import SAMPLES, learned
from fakes import FakeModel
from pages import page

from ghostapi.laws import Law
from ghostapi.learn import (
    CannotLearn,
    Meaning,
    NamedBlock,
    Quote,
    agree,
    build,
    complete_rows,
    learn,
    merged,
    never_changes,
    picture,
    settle_names,
    share_columns,
    standing,
    unguarded,
)
from ghostapi.reader import Area, Cell, Column, Layout, PrintedField, Table, fit, lay
from ghostapi.shape import by_order, closing, fixed_text, headings, inner_text, leftovers, locate


def test_a_wrapped_description_is_not_shown_as_a_remark():
    shown = picture(page("Item         Qty   Price\nBlood panel    1   42.75\n(CBC)\nPlease call us"))
    assert "(goes on with the text above it: (CBC))" in shown


def test_fixed_words_inside_a_quoted_remark_are_kept():
    quote = Quote(page=1, text="Sent to you in error Thank you")
    block = NamedBlock(name="note", kind="text", free_text=True, quotes=[quote])
    assert merged([block], ["Thank you", "you"])[0][1] == {1: "Sent to you in error"}


def test_a_letterhead_with_digits_is_fixed_text_but_a_date_is_not():
    pages = [page(f"12 Harbour Road\nPrinted 27/12/2026\nNo. {n}") for n in (101, 102, 103)]
    empty = Layout(document="", fields=[])
    assert fixed_text(pages, empty) == ["No.", "Printed"]
    assert fixed_text(pages, empty, digits=True) == ["12 Harbour Road", "No.", "Printed"]


def test_fixed_text_goes_on_after_a_number():
    pages = [page(f"Please pay within 30 days\nNo. {n}") for n in (101, 102, 103)]
    layout = Layout(document="", fields=[], wording=["Please pay within"])
    assert "30 days" in fixed_text(pages, layout, digits=True)


def test_a_label_the_writer_left_out_is_optional_if_other_pages_lack_it():
    with_note, without = page("Total  5\nRemarks  Call us"), page("Total  7")
    item = PrintedField(name="note", kind="text", free_text=True)
    found = locate(Layout(document="", fields=[]), item, [(with_note, "Call us")], [without])
    assert isinstance(found, PrintedField)
    assert (found.label, found.optional) == ("Remarks", True)


def test_payment_terms_that_never_change_are_not_a_remark():
    pages = [page(f"No.  {n}\nPlease pay within 30 days") for n in (101, 102, 103)]
    terms = PrintedField(name="terms", kind="text", free_text=True, area=Area(x0=0, x1=400, after="No."))
    layout = Layout(document="", fields=[PrintedField(name="number", kind="code", label="No."), terms])
    assert never_changes(layout, terms, pages)


def test_stacked_headings_are_read_whole():
    pages = [page(f"Item     Unit    Total\n         Price\nCrown    {n}.00    {n}.00") for n in (4, 5, 6)]
    assert headings(pages)[0] == ["Item", "Unit Price", "Total"]


def test_half_of_a_wrapped_label_is_not_a_label_of_its_own():
    pages = [page("Amount Due  5"), page("Amount  7\nDue")]
    assert standing("Amount Due", pages, {"Amount Due", "Amount", "Due"}) == ("Amount Due", 2)
    assert standing("Amount", pages, {"Amount Due", "Amount", "Due"}) == ("Amount", 0)
    assert standing("Balance", pages, set()) == ("", 0)


def test_remarks_can_be_found_from_what_nothing_else_explains():
    pages = [page("Total  5\nCall us\nThank you"), page("Total  7\nThank you")]
    layout = Layout(
        document="", fields=[PrintedField(name="total", kind="number", label="Total")], wording=["Thank you"]
    )
    examples, clean = leftovers(layout, pages)
    assert ([text for _, text in examples], clean) == (["Call us"], [pages[1]])


def test_values_that_share_a_label_are_told_apart_by_their_columns():
    table = Table(
        row_start="net", columns=[Column(name=n.lower(), kind="money", heading=n) for n in ("Net", "Tax", "Total")]
    )
    fields = [PrintedField(name=n, kind="money", label="Sum") for n in ("a", "b", "c")]
    share_columns(fields, table, [page("Item  Net   Tax   Total\nSum   1.00  0.10  1.10".replace("Item", "    "))])
    assert [f.column for f in fields] == ["net", "tax", "total"]


def test_a_quote_that_is_not_on_its_page_is_a_fault_and_not_a_crash():
    item = PrintedField(name="note", kind="text", free_text=True)
    found = locate(Layout(document="", fields=[]), item, [(page("Call us"), "Call us"), (page("Bye"), "Hello")], [])
    assert found == "'note': not every quoted text is printed like that in one place"


def test_a_layout_without_any_check_on_its_amounts_is_weak():
    reader, laws = learned()
    assert unguarded(reader, laws, SAMPLES) == []
    assert any("A changed 'total' would go unnoticed" in fault for fault in unguarded(reader, [], SAMPLES))


def test_a_check_that_only_some_pages_have_does_not_guard_the_others():
    columns = [Column(name=n, kind="money", heading=n.title(), optional=n == "tax") for n in ("net", "tax", "amount")]
    total = PrintedField(name="total", kind="money", label="Total")
    layout = Layout(document="", fields=[total], table=Table(columns=columns, row_start="amount"))
    taxed = [page(f"Net    Tax   Amount\n{n}.00   1.00  {n + 1}.00\nTotal        {n + 1}.00") for n in (4, 5, 6, 7)]
    plain = [page(f"Net    Amount\n{n}.00   {n}.00\nTotal    {n}.00") for n in (4, 5, 6)]
    reader, faults = fit(layout, [*taxed, *plain])
    assert not faults
    law = Law(form="row plus", parts=("lines.net", "lines.tax"), result="lines.amount")
    assert any("'amount'" in f for f in unguarded(reader, [law], plain))
    assert not any("'amount'" in f for f in unguarded(reader, [law], taxed))


def test_the_checker_only_objects_to_a_different_value():
    total = Cell("total", "money", "$1,836.48", [])
    assert agree(total, "1,836.48")
    assert not agree(total, "$1,705.33")
    assert agree(Cell("customer_name", "text", "Asha Menon", []), "Asha Menon 12 Lake View Road")
    assert not agree(Cell("invoice_date", "date", "03/04/26", []), "04/03/26")


def test_a_subtotal_the_writer_left_out_is_added():
    columns = [Column(name=n.lower(), kind="money", heading=n) for n in ("Net", "Tax", "Total")]
    fields = [PrintedField(name=n, kind="money", label="Sum", column=n) for n in ("net", "tax")]
    pages = [page("      Net   Tax   Total\nSum   1.00  0.10  1.10")]
    complete_rows(fields, Table(row_start="net", columns=columns), pages)
    assert [(f.name, f.column, f.optional) for f in fields[2:]] == [("sum_total", "total", False)]


def test_a_name_printed_twice_is_read_once():
    pages = [
        page(f"{n}\n{n}\n{s} Lake Road\nNo.  {i}") for i, (n, s) in enumerate([("Asha Menon", 4), ("Tom Rossi", 9)])
    ]
    plain_text = {"kind": "text", "free_text": False}
    names = [{"page": 1, "text": "Asha Menon Asha Menon"}, {"page": 2, "text": "Tom Rossi Tom Rossi"}]
    streets = [{"page": 1, "text": "4 Lake Road"}, {"page": 2, "text": "9 Lake Road"}]
    number = {"label": "No.", "column": None, "prefix": "", "name": "number", "kind": "code", "free_text": False}
    blocks = [
        plain_text | {"name": "customer_name", "quotes": names},
        plain_text | {"name": "address", "quotes": streets},
    ]
    meaning = Meaning.model_validate({"columns": [], "labels": [number], "blocks": blocks, "document": "letter"})
    layout, _, _ = build(meaning, pages, 2)
    assert next(c.printed for c in lay(layout, pages[0]).cells if c.name == "customer_name") == "Asha Menon"


def test_the_checker_settles_which_value_carries_a_name():
    pages = [page(f"Number  {n}\nReference  {r}") for n, r in (("48200", "300/20"), ("48207", "419/27"))]
    fields = [
        PrintedField(name="patient_number", kind="number", label="Number"),
        PrintedField(name="invoice_number", kind="code", label="Reference"),
    ]
    layout = Layout(document="", fields=fields)
    assert settle_names(layout, [{"invoice_number": "48200"}, {"invoice_number": "48207"}], pages)
    assert [(f.name, f.kind) for f in layout.fields] == [("invoice_number", "code"), ("reference", "code")]
    assert not settle_names(layout, [{"invoice_number": "48200"}, {"invoice_number": "48207"}], pages)
    assert not settle_names(layout, [{"invoice_number": "300/20"}, {"invoice_number": "48207"}], pages)


def test_a_value_that_gives_up_its_name_does_not_get_it_back_from_its_label():
    pages = [page(f"Total  Price ${n}.00\nAmount Due  ${n}.00") for n in (12, 45)]
    fields = [
        PrintedField(name="total", kind="money", label="Total"),
        PrintedField(name="amount_due", kind="money", label="Amount Due"),
    ]
    layout = Layout(document="", fields=fields)
    assert settle_names(layout, [{"total": "$12.00"}, {"total": "$45.00"}], pages)
    assert [f.name for f in layout.fields] == ["other_total", "total"]
    assert fit(layout, pages)[1] == []


def test_a_closing_line_ends_the_table():
    body = "Test     Result  Unit\nGlucose  {}     mg/dL"
    pages = [page(body.format(n) + "\nEnd of report") for n in (71, 83)]
    pages.append(page(body.format(99) + "\nComment  Sample was old\nEnd of report"))
    assert closing(pages, ["Test", "Result", "Unit"]) == ["End of report"]


def test_an_invoice_number_keeps_its_leading_zeros():
    label = {
        "label": "No.",
        "column": None,
        "prefix": "",
        "name": "invoice_number",
        "kind": "number",
        "free_text": False,
    }
    meaning = Meaning.model_validate({"columns": [], "labels": [label], "blocks": [], "document": "invoice"})
    layout, _, _ = build(meaning, [page("No.  00481"), page("No.  00482")], 2)
    assert layout.fields[0].kind == "code"


def test_writers_that_got_stuck_start_afresh_once(monkeypatch):
    results = [CannotLearn(["stuck"]), "a lesson", CannotLearn(["stuck"]), CannotLearn(["really stuck"])]

    def race(*_):
        if isinstance(result := results.pop(0), CannotLearn):
            raise result
        return result

    monkeypatch.setattr("ghostapi.learn._race", race)
    pages = [page("Total 1.00")] * 3
    assert learn(FakeModel(), pages) == "a lesson"
    with pytest.raises(CannotLearn, match="really stuck"):
        learn(FakeModel(), pages)


@pytest.mark.parametrize(
    ("printed", "prefix", "kind", "read"),
    [
        ("INV-4200", "INV-", "text", "INV-4200"),
        ("INV-4200", "INV-", "number", "INV-4200"),
        ("#A-77", "#", "code", "A-77"),
    ],
)
def test_letters_in_front_of_a_code_belong_to_it(printed, prefix, kind, read):
    label = {"label": "Invoice", "column": None, "prefix": prefix, "name": "invoice_number", "kind": kind}
    meaning = Meaning.model_validate(
        {"columns": [], "labels": [label | {"free_text": False}], "blocks": [], "document": "invoice"}
    )
    pages = [page(f"Invoice  {printed}"), page(f"Invoice  {printed[:-1]}9")]
    layout, _, _ = build(meaning, pages, 2)
    assert lay(layout, pages[0]).cells[0].printed == read


def test_an_empty_label_is_a_fault_the_writer_can_correct():
    label = {"label": " ", "column": None, "prefix": "", "name": "x", "kind": "text", "free_text": False}
    meaning = Meaning.model_validate({"columns": [], "labels": [label], "blocks": [], "document": "invoice"})
    _, faults, _ = build(meaning, [page("Total  1.00"), page("Total  2.00")], 2)
    assert "The label ' ' does not stand on its own on any page" in faults


def test_a_name_above_the_table_is_not_a_part_of_its_headings():
    names = ("KARL WEBER", "MINA SATO", "ASHA KURIAN")
    pages = [page(f"GUEST {n}\nCHARGE          QTY     RATE\nROOM              2    10.00") for n in names]
    assert headings(pages) == (["CHARGE", "QTY", "RATE"], set())


def test_fixed_words_between_a_value_and_a_date_part_the_two():
    pages = [
        page(f"No F{n} du {day}/05/2027\nPay by {day}/06/2027 without discount") for n, day in ((71, 13), (72, 24))
    ]
    assert inner_text(pages) == ["du", "without discount"]
    fields = [
        PrintedField(name="number", kind="code", label="No"),
        PrintedField(name="date", kind="date", label="du"),
        PrintedField(name="due", kind="date", label="Pay by"),
    ]
    reading = lay(Layout(document="", fields=fields, inner=inner_text(pages)), pages[0])
    assert [c.printed for c in reading.cells] == ["F71", "13/05/2027", "13/06/2027"] and not reading.problems


def test_a_unit_behind_an_amount_stays_with_it():
    assert inner_text([page("Total 95,00 EUR\nWeight 5 kg"), page("Total 12,50 EUR\nWeight 7 kg")]) == []


def test_values_that_do_not_stand_under_their_headings_are_read_in_order():
    pages = [page("No     Description     Qty\n1  Denim                2\n2  Silk                 4")]
    columns = [Column(name=n, kind="text", heading=n) for n in ("No", "Description", "Qty")]
    table = Table(columns=columns, row_start="No")
    assert by_order(table, pages)
    table.in_order = True
    cells = lay(Layout(document="", fields=[], table=table), pages[0]).cells
    assert [c.printed for c in cells] == ["1", "Denim", "2", "2", "Silk", "4"]


def test_a_currency_sign_behind_a_label_does_not_make_it_another_label():
    pages = [page("Grand Total \u20b9 2,768.28"), page("Grand Total \u20b9 881.46")]
    assert standing("Grand Total", pages, {"Grand Total \u20b9"}) == ("Grand Total", 2)
    assert standing("Total", pages, {"Grand Total"}) == ("", 0)
