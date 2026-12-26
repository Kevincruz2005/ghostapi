from pages import page

from ghostapi.learn import NamedBlock, Quote, merged, never_changes, picture
from ghostapi.reader import Area, Layout, PrintedField
from ghostapi.shape import fixed_text, locate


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
