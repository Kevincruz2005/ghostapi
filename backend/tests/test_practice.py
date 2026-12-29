"""What GhostAPI learns by using a practice copy of an old program."""

import pytest
from clerk import EXAMPLES, CarelessClerk
from conftest import learn

from ghostapi.route import DoesNotFit, typed
from ghostapi.terminal import Field


def test_the_way_is_learned_on_a_practice_copy(way):
    assert [s.value or s.text for s in way.enter.before] == ["1", "customer", "reference", "date"]
    assert [s.value for s in way.enter.line] == ["item", "quantity", "unit_price"]
    assert way.enter.before[0].key == ""  # the menu took the choice at once, whatever the agent said
    assert (way.enter.ends_below, way.enter.most_lines) == (True, 3)
    assert way.links.page == {"customer": ["customer_id"], "reference": ["ref"], "date": ["invoice_date"]}
    assert way.links.line == {"item": ["item"], "quantity": ["quantity"], "unit_price": ["unit_price"]}
    assert not way.links.unproven(EXAMPLES[0])


def test_a_way_that_fails_for_the_next_example_is_learned_again(hurry, way):
    assert learn(CarelessClerk()).enter == way.enter


@pytest.mark.parametrize(
    ("value", "width", "shown", "expected"),
    [
        (2, 5, "00000", "00002"),
        ("1450.5", 10, "0000000.00", "0001450.50"),
        ("2026-12-14", 10, "29/12/2026", "14/12/2026"),
        ("2027-01-08", 10, "05/01/2027", "08/01/2027"),  # shown on a day that could be read both ways
        ("Oil", 6, "Tyres ", "Oil   "),  # or it would become Oiles
    ],
)
def test_a_value_takes_the_form_that_the_field_shows(value, width, shown, expected):
    assert typed(value, Field(0, 0, width, shown)) == expected


@pytest.mark.parametrize(
    ("value", "width", "shown"),
    [("Oil filter", 6, " " * 6), (123456, 5, "00000"), ("1.005", 7, "0000.00"), ("-5", 5, "00000"),
     ("soon", 5, "00000"), ("tomorrow", 10, "29/12/2026"), ("a\rb", 6, " " * 6)],
)  # fmt: skip
def test_what_does_not_fit_is_never_changed_to_fit(value, width, shown):
    with pytest.raises(DoesNotFit):
        typed(value, Field(0, 0, width, shown))
