from datetime import date
from decimal import Decimal

import pytest

from ghostapi.values import Ambiguous, Notation, Unreadable, candidates, loose, prints, read, show


def notations(kind, *samples):
    return [n for n in candidates(kind, samples[0]) if all(prints(kind, n, s) for s in samples)]


def test_a_date_with_two_meanings_is_not_read():
    both = notations("date", "03/04/2026")
    with pytest.raises(Ambiguous) as error:
        read("date", both, "05/06/2026")
    assert set(error.value.meanings) == {date(2026, 6, 5), date(2026, 5, 6)}


def test_one_clear_sample_settles_the_notation():
    settled = notations("date", "03/04/2026", "25/04/2026")
    assert read("date", settled, "05/06/2026") == date(2026, 6, 5)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("$1,234.50", "1234.50"),
        ("1.234,50 €", "1234.50"),
        ("(12.00)", "-12.00"),
        ("Rs. 12,34,567.00", "1234567.00"),
        ("7.5-", "-7.5"),
    ],
)
def test_money_is_read_and_printed_back(text, value):
    fitting = notations("money", text)
    assert any(show("money", n, Decimal(value)) == text for n in fitting)


def test_thousands_and_decimals_are_told_apart_by_evidence():
    with pytest.raises(Ambiguous):
        read("number", notations("number", "1,234"), "5,678")
    settled = notations("number", "1,234", "1,234,567")
    assert read("number", settled, "5,678") == Decimal(5678)


def test_another_currency_is_not_accepted():
    with pytest.raises(Unreadable):
        read("money", notations("money", "$10.00", "$1,250.00"), "€10.00")


def test_impossible_dates_are_unreadable():
    with pytest.raises(Unreadable):
        read("date", [Notation(date="dd/mm/yyyy")], "31/02/2026")


def test_numbers_with_varying_decimals_are_read_as_printed():
    results = loose("number", ["13.2", "0.64", "154"])
    assert read("number", results, "11.05") == Decimal("11.05")
    assert loose("money", ["13.2", "0.64"]) == []


@pytest.mark.parametrize("text", ["04-OCT-2027", "4 OCT 2027", "Oct 4, 2027", "4-Oct-2027"])
def test_months_can_be_short_and_in_capitals(text):
    assert read("date", candidates("date", text), text) == date(2027, 10, 4)
