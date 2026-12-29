"""What GhostAPI learns by using a practice copy of an old program."""

import pytest
from clerk import EXAMPLES, CarelessClerk
from conftest import learn

from ghostapi.practice import Way
from ghostapi.route import DoesNotFit, OffRoute, Step, take, typed
from ghostapi.terminal import Field, Screen


def test_the_way_is_learned_on_a_practice_copy(way):
    assert [s.value or s.text for s in way.enter.before] == ["1", "customer", "reference", "date"]
    assert [s.value for s in way.enter.line] == ["item", "quantity", "unit_price"]
    assert way.enter.before[0].key == ""  # the menu took the choice at once, whatever the agent said
    assert (way.enter.ends_below, way.enter.most_lines) == (True, 3)
    assert way.links.page == {"customer": ["customer_id"], "reference": ["ref"], "date": ["invoice_date"]}
    assert way.links.line == {"item": ["item"], "quantity": ["quantity"], "unit_price": ["unit_price"]}
    assert not way.links.unproven(EXAMPLES[0])


def test_a_way_whose_look_up_could_save_something_does_not_exist(way):
    learned = way.model_dump()
    learned["look_up"]["after"] = learned["enter"]["after"]
    with pytest.raises(ValueError, match="goes through the key that saves"):
        Way.model_validate(learned)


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


def test_half_a_date_before_the_end_of_an_older_one_is_not_taken_for_the_new_one():
    class Slow:
        """Shows key after key, and one of them arrived twice."""

        closed = False
        shown = iter(["29/12/2026", "07/12/2026", "07/12/2026", "07/12/2006", "07/12/2006"])
        column = iter([0, 8, 8, 9, 9])
        last = ("", 0)

        def look(self, quiet=None, until=None):
            self.last = next(self.shown, self.last[0]), next(self.column, self.last[1])
            return Screen(lines=(f"Date: [{self.last[0]}]",), row=0, column=7 + self.last[1])

        screen = look

        def send(self, keys):
            pass

    step = Step(title="Date:", label="Date:", row=0, column=7, width=10, shown="29/12/2026", value="date", key="\r")
    with pytest.raises(OffRoute, match="07/12/2006"):
        take(Slow(), step, "2026-12-07")  # type: ignore[arg-type]
