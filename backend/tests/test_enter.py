from decimal import Decimal

import pytest
from clerk import WANTED
from old_program import OldProgram

from ghostapi.enter import Refused, Typist
from ghostapi.store import Store, now
from ghostapi.terminal import Terminal


class Office:
    """The real program, its printer, and someone who types into it."""

    def __init__(self, way):
        self.printer_works, self.filed = True, []
        self.program = OldProgram(lambda job: self.printer_works and self.typist.takes_paper("w", job))
        self.store = Store()
        self.store.add("workspace", id="w", created=now())
        learned = way.model_dump(mode="json")
        self.store.add(
            "way", workspace="w", program="billing", document="invoice", learned=learned, created=now(), approved=1
        )
        self.typist = self.hire()

    def hire(self) -> Typist:
        def file(workspace, program, job):
            self.filed.append(job)
            return len(self.filed)

        return Typist(self.store, lambda _, watch: Terminal(self.program.address, watch), file, paper=0.4)

    def enter(self, key="k1", wanted=WANTED):
        return self.typist.work("w", self.typist.ask("w", "billing", key, wanted)["id"])

    def at(self, state, what):
        """Do something the first time that a request gets into a state."""
        change, done = self.typist._change, []

        def changed(request, now_in, message=None, **values):
            change(request, now_in, message, **values)
            if now_in == state and not done:
                done.append(what())

        self.typist._change = changed

    def times(self, row):
        return sum(e["reference"] == row["wanted"]["reference"] for e in self.program.books.values())


@pytest.fixture
def office(way):
    office = Office(way)
    yield office
    office.program.stop()


def test_an_entry_counts_once_the_printout_shows_it(office):
    row = office.enter()
    assert (row["state"], row["number"], row["tries"]) == ("done", "000501", 1)
    saved = office.program.books[501]
    assert (saved["customer"], saved["date"]) == ("C107", "20/12/2026")
    assert saved["lines"] == [("Air filter", 3, Decimal("41.20")), ("Bulb", 12, Decimal("2.35"))]
    assert len(office.filed) == 1 and office.program.next_number == 502


@pytest.mark.parametrize("moment", ["typing", "final"])
def test_a_dropped_line_never_leads_to_a_second_entry(office, moment):
    office.enter("k0")
    office.at(moment, office.program.pull_the_plug)
    row = office.enter()
    assert row["state"] == "done" and office.times(row) == 1


def test_what_a_crash_kept_from_being_printed_is_found_at_the_first_look(office):
    office.enter("k0")
    office.program.stops_before_printing = True
    row = office.enter()
    assert (row["state"], row["tries"], row["looks"], office.times(row)) == ("done", 1, 1, 1)


def test_a_number_that_is_taken_after_a_crash_does_no_harm(office):
    row = office.enter("k0")
    office.program.next_number = 501  # the program lost its count, as it does when it is not left through the menu
    second = office.enter()
    assert (second["state"], second["number"]) == ("done", "000502")
    assert office.times(row) == office.times(second) == 1


@pytest.mark.parametrize("state", ["typing", "final"])
def test_after_a_restart_it_finds_out_first(office, state):
    class Stopped(BaseException):
        pass

    def stop():
        raise Stopped

    office.enter("k0")
    office.at(state, stop)
    with pytest.raises(Stopped):
        office.enter()
    office.typist = office.hire()
    assert office.typist.resume() == [("w", 2)]
    row = office.typist.work("w", 2)
    assert row["state"] == "done" and office.times(row) == 1


def test_a_page_that_shows_something_else_goes_to_a_person(office):
    take = office.typist.takes_paper
    office.typist.takes_paper = lambda w, job: take(w, job.replace(b"Bulb   ", b"Fuse   "))
    row = office.enter()
    assert row["state"] == "person" and "'Bulb' and printed as 'Fuse'" in row["message"]
    assert not office.filed


def test_a_matching_reference_alone_is_no_proof(office):
    first = office.enter("k0")
    office.store.change("request", {"id": first["id"]}, state="doubt", number="000999", looks=0)
    row = office.typist.work("w", first["id"])  # the program prints a ghost: its reference on a page without lines
    assert row["state"] == "person" and "2 lines were typed and 0 are printed" in row["message"]


def test_a_dead_printer_is_no_reason_to_type_again(office):
    office.printer_works = False
    row = office.enter()
    assert (row["state"], row["tries"], office.times(row)) == ("person", 1, 1)


def test_what_the_program_refuses_is_told_in_its_own_words(office):
    office.program.refuse_customer = "C107"
    row = office.enter()
    assert row["state"] == "person" and "No such customer" in row["message"]
    assert not office.program.books


def test_a_value_that_does_not_fit_is_not_cut_off(office):
    row = office.enter(wanted=WANTED | {"customer": "C1070000"})
    assert row["state"] == "person" and "does not fit into 6 characters" in row["message"]


def test_the_same_key_is_the_same_request(office):
    assert office.enter()["id"] == office.enter()["id"]
    assert len(office.program.books) == 1
    with pytest.raises(Refused, match="used before"):
        office.enter(wanted=WANTED | {"customer": "C108"})


def test_values_that_were_never_practised_are_refused(office):
    with pytest.raises(Refused, match="customer, date, lines"):
        office.enter(wanted=WANTED | {"discount": "5"})
