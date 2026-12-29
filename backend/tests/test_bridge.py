import time
from datetime import date

import pytest
from clerk import Clerk, take
from clinic import CUSTOMERS
from fastapi.testclient import TestClient
from old_program import OldProgram
from pages import printed
from test_reader import LAYOUT

from ghostapi import api, demo, enter
from ghostapi.bridge import Between, Bridge, CannotCarry, Plan, carry, checked, compared, differences
from ghostapi.capture import page_from_job
from ghostapi.laws import mine
from ghostapi.program import Program, Task
from ghostapi.reader import apply, fit
from ghostapi.service import Service
from ghostapi.store import Store, now

JOBS = [
    printed("A-1", "Asha Menon", "25/03/2026", [("Cleaning", 2, 40.0), ("X-ray", 1, 60.0)]),
    printed("A-2", "Tom Haddad", "02/04/2026", [("Crown", 3, 640.0), ("Dressing", 12, 4.2)]),
    printed("A-3", "Leena Rossi", "13/04/2026", [("Visit", 1, 35.0)]),
    printed("A-4", "Omar Novak", "30/04/2026", [("Visit", 2, 35.0), ("Lab", 2, 42.75), ("Crown", 1, 640.0)]),
]
TABLES = {"customers": {name: f"C10{n}" for n, name in enumerate(sorted(CUSTOMERS), 1)}}
PLAN = Plan(**Clerk.connects, sums={"total": ["total"], "lines.amount": ["lines.amount"]})
PAGES = [page_from_job(job.encode()) for job in JOBS]
READER, FAULTS = fit(LAYOUT, PAGES, date(2026, 5, 1))
RECORDS = [apply(READER, page).record() for page in PAGES]


class Office:
    """A clinic that prints bills with one program and enters them into another one."""

    def __init__(self, client, service, old, program, bridge, way):
        self.client, self.service, self.old, self.program, self.bridge = client, service, old, program, bridge
        self.token = client.post("/api/workspaces?empty=true").json()["token"]
        client.headers["authorization"] = f"Bearer {self.token}"
        program.keep(self.token, way, approved=True)
        laws = [law.model_dump() for law in mine([apply(READER, page) for page in PAGES])]
        service.store.add("layout", workspace=self.token, program="clinic", document="invoice", created=now(),
                          reader=READER.model_dump(mode="json"), laws=laws, approved=3, trusted=1)  # fmt: skip

    def prints(self, *jobs):
        """Print, wait until everything has come to rest, and return what the screen would show."""
        for job in jobs:
            self.client.post("/api/print/clinic", content=job.encode())
        end = time.monotonic() + 60
        while time.monotonic() < end:
            assert self.service.wait_until_idle(30)
            carried = self.all_carried()  # before looking at the requests, because it makes new ones
            state = self.state()
            if carried and not any(r["state"] in enter.OPEN for r in state["requests"]):
                return state
            time.sleep(0.05)
        raise AssertionError(state["requests"])

    def all_carried(self):
        row, entries = self.bridge.row(self.token), self.service.store.find("entry", "id DESC", 1, workspace=self.token)
        return not row or not row["approved"] or not entries or row["since"] >= entries[0]["id"]

    def state(self):
        return self.client.get("/api/state").json()


@pytest.fixture
def office(hurry, way, monkeypatch):
    assert not FAULTS
    monkeypatch.setattr(demo, "customers", lambda: CUSTOMERS)
    old = OldProgram(lambda job: program.printed(job), shared=True)
    service = Service(Store(), Clerk(), patience=0)  # type: ignore[arg-type]
    program = Program(service, "billing", old.address, Task(document="invoice", advice="", again="", examples=[]), True)
    bridge = Bridge(service, program, Between(source="clinic", tables=TABLES))
    with TestClient(api.create_app(service, program=program, bridge=bridge)) as client:
        yield Office(client, service, old, program, bridge, way)
    old.stop()


def test_a_printed_page_is_entered_into_the_other_program_once(office):
    office.bridge.keep(office.token, PLAN, approved=True)
    state = office.prints(JOBS[1], JOBS[1])
    (request,) = state["requests"]
    assert (request["state"], request["tries"]) == ("done", 1)
    assert [c["request"] for c in state["carried"]] == [request["id"]]
    (entry,) = office.old.books.values()
    assert entry["customer"] == TABLES["customers"]["Tom Haddad"]
    assert [(item, quantity) for item, quantity, _ in entry["lines"]] == [("Crown", 3), ("Dressing", 12)]


def test_a_page_that_was_changed_on_the_way_never_reaches_the_other_program(office):
    office.bridge.keep(office.token, PLAN, approved=True)
    state = office.prints(printed("A-9", "Tom Haddad", "02/04/2026", [("Crown", 3, 640.0)], total=2020.0))
    assert [p["status"] for p in state["pages"]] == ["held"]
    assert state["requests"] == [] and office.old.books == {}


def test_a_customer_that_the_other_program_does_not_know_waits_for_a_person(office):
    office.bridge.keep(office.token, PLAN, approved=True)
    office.bridge.between.tables = {"customers": {}}
    state = office.prints(JOBS[2])
    (waiting,) = state["carried"]
    assert waiting["problem"] == "'Leena Rossi' is not in the list 'customers'" and state["requests"] == []
    assert any(e["who"] == "bridge" and "A-3 is not entered" in e["what"] for e in state["events"])
    office.bridge.between.tables = TABLES
    assert office.client.post(f"/api/carried/{waiting['entry']}/again").status_code == 204
    assert [r["state"] for r in office.prints()["requests"]] == ["done"]
    assert office.client.post(f"/api/carried/{waiting['entry']}/again").status_code == 409


def test_nobody_else_can_use_the_key_of_a_page(office):
    wanted = carry(PLAN, TABLES, RECORDS[0])
    for key in ("printed/1", "printed/abc"):
        answer = office.client.post("/v1/invoice", json=wanted, headers={"idempotency-key": key})
        assert answer.status_code == 409 and "cannot begin with printed/" in answer.json()["detail"]
    assert office.state()["requests"] == []


def test_approving_twice_does_not_skip_what_is_still_on_its_way(office):
    office.bridge.keep(office.token, PLAN, approved=True)
    store = office.service.store
    store.change("bridge", {"workspace": office.token}, since=-5)
    office.client.post("/api/bridge/approve")
    assert store.one("bridge", workspace=office.token)["since"] == -5


def test_nothing_is_carried_before_a_person_approved_it_nor_from_before(office):
    office.bridge.keep(office.token, PLAN)
    assert office.prints(JOBS[0])["requests"] == []
    office.client.post("/api/bridge/approve")
    state = office.prints(JOBS[1])
    assert [r["wanted"]["customer"] for r in state["requests"]] == [TABLES["customers"]["Tom Haddad"]]


def test_a_page_that_comes_while_another_one_is_typed_is_not_lost(office):
    service, typist = office.service, office.program.typist
    office.program.shared = False  # as in an office with one printer, where only the second program names its pages
    service.open("local", [*CUSTOMERS])
    typist._at_work.add("local")
    office.program.printed(JOBS[0].encode())
    office.program.printed(b'\x1b%-12345X@PJL JOB NAME="books"\r\n' + JOBS[1].encode())
    assert [p["program"] for p in service.store.find("page", workspace="local")] == ["printer"]
    assert JOBS[1].encode() in typist._paper["local"].get(timeout=1)


def test_more_pages_than_can_wait_are_all_carried_in_the_end(office, monkeypatch):
    monkeypatch.setattr(enter, "MOST_WAITING", 1)
    office.bridge.keep(office.token, PLAN, approved=True)
    assert [r["state"] for r in office.prints(*JOBS)["requests"]] == ["done"] * 4
    assert len(office.old.books) == 4


def test_two_papers_that_do_not_agree_go_to_a_person(office):
    office.bridge.keep(office.token, PLAN.model_copy(update={"sums": {"total": ["lines.amount"]}}), approved=True)
    (request,) = office.prints(JOBS[0])["requests"]
    assert request["state"] == "person"
    assert "total is 140.00 on the first paper, and lines.amount is 80.00, 60.00 on this one" in request["message"]


def test_an_agent_says_what_goes_where_and_code_finds_the_amounts_on_a_practice_copy(office):
    office.prints(*JOBS)
    assert office.client.post("/api/bridge/learn").status_code == 202
    office.prints()
    bridge = office.state()["bridge"]
    assert bridge["approved"] == 0 and not bridge["learning"]
    assert bridge["plan"]["sums"] == {"total": ["total"], "lines.amount": ["lines.amount"]}
    assert bridge["plan"]["left_out"] == ["invoice_number"]  # the old program has no place for it, so a person is told
    assert bridge["plan"]["required"] == {"note": "None"}
    assert {entry["reference"] for entry in office.old.books.values()} == {"PRACTICE"}  # the small program has one book


def test_an_answer_with_mistakes_is_not_taken(way):
    answer = PLAN.model_copy(update={"page": [take_("customer", "customer_name", "clients"), take_("date", "total")]})
    faults = checked(answer, LAYOUT, way, TABLES, RECORDS)[1]
    assert faults == ["There is no list 'clients'", "'date' and 'total' are not both a date"]
    faults = checked(PLAN.model_copy(update={"page": []}), LAYOUT, way, TABLES, RECORDS)[1]
    assert faults == ["`to` in 'page' has to be each of these once, and nothing else: customer, date"]


def take_(*values):
    return type(PLAN.page[0])(**take(*values))


def test_an_amount_that_is_nowhere_on_the_second_paper_stops_the_plan(way):
    plan = PLAN.model_copy(deep=True)
    second = {"total": "1.00", "lines": [{"amount": "80.00"}, {"amount": "60.00"}]}
    assert compared(plan, LAYOUT, way, [(RECORDS[0], second)]) == [
        "No amount on the second paper is the same as 'total'"
    ]


def test_programs_may_round_differently_but_not_more():
    first = {"total": "8882.86", "lines": [{"amount": "10.00"}] * 3}
    assert differences(PLAN, first, first | {"total": "8882.90"}) == []
    assert differences(PLAN, first, first | {"total": "8882.91"})
    assert differences(PLAN, first, first | {"lines": [{"amount": "10.00"}] * 2})
    assert differences(PLAN, first, first | {"total": None})


def test_what_never_varied_has_to_stay_the_same():
    plan = PLAN.model_copy(update={"required": {"lines.taxable": "T"}})
    rows = [row | {"taxable": taxable} for row, taxable in zip(RECORDS[0]["lines"], ["T", None], strict=True)]
    with pytest.raises(CannotCarry, match=r"lines.taxable is blank, but the other program was only taught 'T'"):
        carry(plan, TABLES, RECORDS[0] | {"lines": rows})
