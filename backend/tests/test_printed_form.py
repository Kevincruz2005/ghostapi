"""Programs that fill in paper forms: values at fixed heights, labels and even headings that are not printed."""

from decimal import Decimal

from ghostapi.capture import from_text
from ghostapi.laws import check, mine
from ghostapi.learn import Meaning, NamedLabel, build, with_only_date
from ghostapi.page import Page
from ghostapi.reader import Cell, Column, Layout, Reading, Table, always_filled, apply, fit

ROWS = {
    1001: [("Brake pads", 2, "450.50", "10.00%", "810.90")],
    1002: [("Oil filter", 1, "95.00", "", "95.00"), ("Labour", 3, "600.00", "", "1800.00")],
    1003: [("Wiper blade", 4, "80.25", "5.00%", "304.95"), ("Battery", 1, "4899.00", "", "4899.00")],
    1004: [("Battery", 2, "4899.00", "", "9798.00"), ("Labour", 1, "600.00", "50.00%", "300.00")],
}
SHIPPING = {1001: "120.00", 1002: "", 1003: "60.00", 1004: "85.50"}


def form(number: int, clock: str, *, shipping: str | None = None, disc_heading: bool = True) -> Page:
    rows = ROWS[number]
    net = sum(Decimal(r[4]) for r in rows)
    sent = SHIPPING[number] if shipping is None else shipping
    lines = [""] * 20
    lines[0] = "12 Harbour Road"
    lines[2] = f"INVOICE             Page 1 of 1 {number - 990}/12/2026 {clock}"
    lines[3] = f"Inv: {number}"
    lines[5] = "Item             Qty     Cost  " + ("Disc" if disc_heading else "    ") + "        Net"
    for i, (name, count, cost, less, amount) in enumerate(rows, 6):
        lines[i] = f"{name:<15}{count:>5}{cost:>9} {less:>6}{amount:>10}"
    lines[14] = f"Terms:  30{net:>36}"
    lines[16] = f"{sent:>46}"
    lines[18] = f"Total Due:{net + Decimal(sent or 0):>36}"
    return from_text("\n".join(lines).encode())


PAGES = [form(1001, "09:15"), form(1002, "09:47", disc_heading=False), form(1003, "11:02")]


def meaning() -> Meaning:
    columns = [("Item", "description", "text"), ("Qty", "quantity", "number"), ("Cost", "unit_price", "money")]
    columns += [("Disc", "discount", "percent"), ("Net", "amount", "money")]
    labels = [("Inv:", "invoice_number", "code"), ("Terms:", "terms", "number"), ("Total Due:", "total", "money")]
    dates = [{"page": n, "text": f"1 of 1 {n + 10}/12/2026 {c}"} for n, c in ((1, "09:15"), (2, "09:47"), (3, "11:02"))]
    return Meaning.model_validate({
        "document": "invoice",
        "columns": [{"heading": h, "name": n, "kind": k, "free_text": False} for h, n, k in columns],
        "labels": [
            {"label": text, "column": None, "prefix": "", "name": n, "kind": k, "free_text": False}
            for text, n, k in labels
        ],
        "blocks": [{"name": "invoice_date", "kind": "date", "free_text": False, "quotes": dates}],
    })  # fmt: skip


def learned(pages=PAGES):
    layout, faults, _ = build(meaning(), pages, len(pages))
    reader, unread = fit(layout, pages)
    assert not faults and not unread
    return reader


def test_amounts_without_a_label_are_found_by_their_height():
    record = apply(learned(), PAGES[0]).record()
    assert (record["terms_amount"], record["amount_below_1"]) == (Decimal("810.90"), Decimal("120.00"))
    assert "amount_below_1" not in apply(learned(), PAGES[1]).record()


def test_the_unlabelled_amounts_are_checked_like_any_other():
    reader = learned()
    laws = mine([apply(reader, p) for p in PAGES])
    assert "total = amount_below_1 + terms_amount" in {str(law) for law in laws}
    unseen = apply(reader, form(1004, "16:30"))
    assert unseen.explained and not check(laws, unseen)


def test_the_time_behind_a_date_is_a_value_of_its_own():
    record = apply(learned(), PAGES[2]).record()
    assert (str(record["invoice_date"]), record["invoice_date_time"]) == ("2026-12-13", "11:02")


def test_the_only_date_of_a_page_is_found_without_the_agent():
    given = meaning()
    given.blocks = []
    given.labels.append(
        NamedLabel(label="Date:", column=None, prefix="", name="invoice_date", kind="date", free_text=False)
    )
    with_only_date(given, PAGES, ("invoice_date",))
    assert [item.label for item in given.labels] == ["Inv:", "Terms:", "Total Due:"]
    assert [q.text for q in given.blocks[0].quotes] == ["11/12/2026", "12/12/2026", "13/12/2026"]


def test_a_value_is_read_under_a_heading_that_was_left_out():
    reading = apply(learned(), form(1003, "12:00", disc_heading=False))
    assert reading.explained
    assert reading.record()["lines"][0]["discount"] == Decimal("5.00")


def test_a_row_may_leave_a_zero_empty_but_a_subtotal_is_no_row():
    columns = [Column(name=n, kind="money", heading=n) for n in ("cost", "discount", "net")]
    layout = Layout(document="invoice", fields=[], table=Table(columns=columns, row_start="cost"))

    def rows(*names):
        return Reading([Cell(n, "money", "1.00", [], row) for row, filled in enumerate(names) for n in filled])

    full = ("cost", "discount", "net")
    assert always_filled(layout, [rows(full, full, ("cost", "net"))]) == (["cost", "net"], [])
    assert always_filled(layout, [rows(full, full, ("net",))])[1]


def test_a_time_that_all_samples_share_is_still_a_value():
    pages = [form(n, "09:15") for n in (1001, 1002, 1003)]
    assert apply(learned(pages), form(1004, "17:20")).explained
