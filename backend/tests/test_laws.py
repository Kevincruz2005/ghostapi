from decimal import Decimal

from ghostapi.laws import check, mine
from ghostapi.reader import Cell, Reading


def reading(**values) -> Reading:
    return Reading([Cell(n, "percent" if n == "rate" else "money", v, [], value=Decimal(v)) for n, v in values.items()])


def says(*pages: Reading) -> set[str]:
    return {str(law) for law in mine(list(pages))}


SHIPPED = [
    reading(net="50.00", tax="9.00", shipping="12.50", total="71.50"),
    reading(net="80.00", tax="4.00", shipping="7.25", total="91.25"),
    reading(net="31.10", tax="2.20", shipping="3.00", total="36.30"),
]


def test_a_sum_can_have_three_parts():
    assert says(*SHIPPED) == {"total = net + shipping + tax"}


def test_something_can_be_taken_away():
    pages = [
        reading(net="50.00", tax="9.00", discount="5.50", total="53.50"),
        reading(net="80.00", tax="4.00", discount="7.25", total="76.75"),
    ]
    assert says(*pages) == {"total = net + tax - discount"}


def test_a_part_that_is_not_printed_counts_as_nothing_once_samples_show_it():
    without = reading(net="20.00", tax="1.50", total="21.50")
    laws = mine([*SHIPPED[:2], without])
    assert not check(laws, without)
    lost = reading(net="50.00", tax="9.00", total="71.50")  # the shipping line was removed from the page
    assert check(laws, lost)
    assert not check(mine(SHIPPED), lost)  # no sample left it out, so nothing is known about such a page


def test_a_share_of_the_whole_page_is_found():
    pages = [reading(net=n, rate=r, tax=t) for n, r, t in (("50.00", "18", "9.00"), ("81.00", "5", "4.05"))]
    assert "tax = net x rate" in says(*pages)


def test_long_sums_do_not_repeat_what_short_ones_say():
    pages = [
        reading(net=n, tax=t, total=s, due=s) for n, t, s in (("50.00", "9.00", "59.00"), ("81.00", "4.05", "85.05"))
    ]
    assert not {law for law in mine(pages) if len(law.parts) > 2}


def test_two_taxes_that_are_always_equal_are_still_part_of_the_total():
    pages = [
        reading(net="100.00", cgst="2.50", sgst="2.50", total="105.00"),
        reading(net="240.00", cgst="6.00", sgst="6.00", total="252.00"),
    ]
    assert says(*pages) == {"sgst = cgst", "total = cgst + net + sgst"}
