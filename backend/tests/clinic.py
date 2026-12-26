"""One learned layout and the pages it was learned from, shared by several tests."""

from datetime import date

from pages import invoice
from test_reader import LAYOUT, SAMPLES

from ghostapi.laws import Law, mine
from ghostapi.reader import Reader, apply, fit

CUSTOMERS = {"Asha Menon", "Tom Haddad", "Leena Rossi", "Omar Novak"}


def learned() -> tuple[Reader, list[Law]]:
    reader, faults = fit(LAYOUT, SAMPLES, date(2026, 5, 1))
    assert not faults
    return reader, mine([apply(reader, page) for page in SAMPLES])


__all__ = ["CUSTOMERS", "SAMPLES", "invoice", "learned"]
