"""The whole way of a page, with prepared agent answers: printed, learned, confirmed, trusted, held, ruled on."""

from copy import copy
from datetime import date

import pytest
from clinic import CUSTOMERS

from ghostapi.capture import page_from_job
from ghostapi.learn import ByEye, CannotLearn, Meaning, learn
from ghostapi.llm import Asks, ModelError, Silent, Usage
from ghostapi.remarks import Judgements, RuleText
from ghostapi.service import PRINTER_DESK, NotPossible, Service
from ghostapi.store import Store

CUSTOMER_AT = {"A-1": "Asha Menon", "A-2": "Tom Haddad", "A-3": "Leena Rossi"}


def slip(number, customer="Asha Menon", day="25/03/2026", rows=(("Cleaning", 2, 40.0), ("X-ray", 1, 60.0)), total=None,
         note="", date_label="Date:"):  # fmt: skip
    total = sum(q * p for _, q, p in rows) if total is None else total
    lines = [f"CITY CLINIC                 Invoice {number}", f"{customer:<28}{date_label} {day}", "",
             "Item                 Qty      Price     Amount",
             *(f"{name:<20} {q:>3} {p:>10.2f} {q * p:>10.2f}" for name, q, p in rows),
             f"Total {total:>40.2f}", note, "Thank you"]  # fmt: skip
    return "\r\n".join(lines).encode()


SAMPLES = [
    slip("A-1"),
    slip("A-2", "Tom Haddad", "02/04/2026", [("Crown", 3, 640.0), ("Dressing", 12, 4.2)]),
    slip("A-3", "Leena Rossi", "13/04/2026", [("Visit", 1, 35.0), ("Lab", 2, 42.75)], note="See you in May"),
]


class Agents(Asks):
    """Answers each kind of question the way a good agent would."""

    def __init__(self):
        self.usage = Usage()
        self.date_label = "Date:"

    def copy(self):
        other = copy(self)
        other.usage = Usage()
        return other

    def answers(self, shape, messages, effort, temperature, count):
        return [self.one(shape, messages) for _ in range(count)]

    def one(self, shape, messages):
        self.usage.tokens_in += 10
        text = messages[-1]["content"]
        if shape is Meaning:
            return self.meaning()
        if shape is ByEye:
            return ByEye(values=[])
        if shape is RuleText:
            return RuleText(statement="Visits covered by a warranty are not billed")
        assert issubclass(shape, Judgements)
        ruled = "warranty are not billed" in messages[0]["content"]
        entries = []
        for number, line in enumerate(text.split("\n")[1:], 1):
            covered = "warranty" in line or "guarantee" in line
            rule = 1 if covered and ruled else 0
            entries.append({"number": number, "reason": "covered" if covered else "harmless", "steers": False,
                            "effect": "stops it" if covered else "no effect", "rule": rule})  # fmt: skip
        return Judgements.model_validate({"texts": entries})

    def meaning(self):
        kinds = [("Item", "description", "text"), ("Qty", "quantity", "number"), ("Price", "unit_price", "money")]
        columns = [*kinds, ("Amount", "amount", "money")]
        when = (self.date_label, "invoice_date", "date")
        labels = [("Invoice", "invoice_number", "code"), when, ("Total", "total", "money")]
        return Meaning.model_validate({
            "columns": [{"heading": h, "name": n, "kind": k, "free_text": k == "text"} for h, n, k in columns],
            "labels": [{"label": t, "column": None, "prefix": "", "name": n, "kind": k, "free_text": False}
                       for t, n, k in labels],
            "blocks": [
                {"name": "customer_name", "kind": "text", "free_text": False,
                 "quotes": [{"page": i, "text": name} for i, name in enumerate(CUSTOMER_AT.values(), 1)]},
                {"name": "note", "kind": "text", "free_text": True, "quotes": [{"page": 1, "text": "See you in May"}]},
            ],
            "document": "invoice",
        })  # fmt: skip


@pytest.fixture
def clinic():
    service = Service(Store(), Agents(), patience=0)  # type: ignore[arg-type]
    service.open("w", sorted(CUSTOMERS))
    return service


def show(service, *jobs):
    numbers = []
    for job in jobs:
        number, done = service.receive("w", "till", job)
        done.result(10)
        numbers.append(number)
    assert service.wait_until_idle(10)
    return [service.store.one("page", id=n) for n in numbers]


def trusted(service):
    for page in show(service, *SAMPLES):
        service.resolve("w", page["id"], "file")
    return service


def test_three_pages_are_enough_to_learn_and_a_person_confirms_the_first_ones(clinic):
    pages = show(clinic, *SAMPLES)
    assert [p["status"] for p in pages] == ["proposed"] * 3
    assert pages[1]["record"]["total"] == "1970.40"
    assert clinic.store.count("entry") == 0
    trusted_after = [clinic.resolve("w", p["id"], "file") or clinic.store.one("layout")["trusted"] for p in pages]
    assert trusted_after == [0, 0, 1]


def test_a_trusted_layout_files_on_its_own_and_only_once(clinic):
    trusted(clinic)
    job = slip("A-7", "Omar Novak", "30/04/2026", [("Crown", 1, 640.0)])
    first, again = show(clinic, job, job)
    assert (first["status"], again["status"]) == ("filed", "repeat")
    assert clinic.store.count("entry", key="A-7") == 1


def test_a_person_can_teach_that_a_sum_is_sometimes_rounded(clinic):
    trusted(clinic)
    rows = [("Crown", 1, 640.0), ("Lab", 2, 42.75)]
    (page,) = show(clinic, slip("A-7", rows=rows, total=725.51))
    assert (page["status"], page["problems"][0]["kind"]) == ("held", "broken law")
    clinic.resolve("w", page["id"], "file")
    (rounded, wrong) = show(clinic, slip("A-8", rows=rows, total=725.51), slip("A-9", rows=rows, total=725.6))
    assert (rounded["status"], wrong["status"]) == ("filed", "held")


def test_the_same_number_with_other_values_is_held(clinic):
    trusted(clinic)
    (page,) = show(clinic, slip("A-1", rows=[("Cleaning", 3, 40.0)]))
    assert (page["status"], page["problems"][0]["kind"]) == ("held", "already filed")


def test_a_program_with_customers_nobody_listed_can_be_used(clinic):
    clinic.store.remove("customer", workspace="w")
    first = show(clinic, *SAMPLES)
    assert [p["status"] for p in first] == ["held"] * 3
    for page in first:
        assert [p["kind"] for p in page["problems"]] == ["unknown customer"]
        clinic.resolve("w", page["id"], "file")
    assert clinic.store.one("layout")["trusted"] == 1
    known, new = show(clinic, slip("A-7", "Tom Haddad"), slip("A-8", "Omar Novak"))
    assert (known["status"], new["status"]) == ("filed", "held")


def test_other_pages_of_a_new_customer_go_ahead_once_a_person_knows_the_name(clinic):
    trusted(clinic)
    one, other = show(clinic, slip("A-7", "Asha Kumar"), slip("A-8", "Asha Kumar"))
    clinic.resolve("w", one["id"], "file")
    assert clinic.wait_until_idle(10)
    assert clinic.store.one("page", id=other["id"])["status"] == "filed"


def test_an_altered_total_is_held(clinic):
    trusted(clinic)
    (page,) = show(clinic, slip("A-8", total=999.0))
    assert page["problems"][0]["kind"] == "broken law"


def test_a_decision_becomes_a_rule_for_remarks_that_mean_the_same(clinic):
    trusted(clinic)
    (held,) = show(clinic, slip("A-9", note="Do not bill, warranty visit"))
    assert held["status"] == "held"
    rule = clinic.propose("w", held["id"], "skip")
    assert [t["page"] for t in clinic.store.one("rule", id=rule)["trial"]] == [held["id"]]
    clinic.approve_rule("w", rule)
    assert clinic.wait_until_idle(10)
    (similar,) = show(clinic, slip("A-10", note="Free under guarantee"))
    assert clinic.store.one("page", id=held["id"])["status"] == "skipped"
    assert (similar["status"], similar["decided_by"]) == ("skipped", "rule 1")


def test_held_pages_need_no_agent_once_a_rule_is_approved(clinic, monkeypatch):
    trusted(clinic)
    held = show(clinic, *(slip(f"A-{n}", note=f"Free, warranty case {n}") for n in (9, 10, 11)))
    rule = clinic.propose("w", held[0]["id"], "skip")
    asked, one = [], Agents.one
    monkeypatch.setattr(Agents, "one", lambda *args: asked.append(1) or one(*args))
    clinic.approve_rule("w", rule)
    assert clinic.wait_until_idle(10)
    assert [clinic.store.one("page", id=p["id"])["status"] for p in held] == ["skipped"] * 3
    assert len(asked) == 2  # two readings of the remarks in saved tests; the others were judged with the suggestion


def test_saved_tests_ask_about_all_their_remarks_together(clinic, monkeypatch):
    trusted(clinic)
    for page in show(clinic, *(slip(f"A-{n}", note=f"Free, warranty case {n}") for n in (9, 10, 11))):
        clinic.resolve("w", page["id"], "skip")
    clinic.store.remove("remark", workspace="w")
    asked = []
    monkeypatch.setattr(
        Agents,
        "one",
        lambda self, shape, messages, one=Agents.one: asked.append(messages) or one(self, shape, messages),
    )
    assert clinic.run_tests("w") == 0
    assert len(asked) == 2  # two readings of one list


def test_a_rule_cannot_undo_what_a_person_decided(clinic):
    trusted(clinic)
    filed, held = show(clinic, slip("A-9", note="Paid by warranty"), slip("A-10", note="Do not bill, warranty visit"))
    clinic.resolve("w", filed["id"], "file")
    rule = clinic.propose("w", held["id"], "skip")
    with pytest.raises(NotPossible, match="undo a decision"):
        clinic.approve_rule("w", rule)


def test_one_rejected_page_takes_trust_away(clinic):
    pages = show(clinic, *SAMPLES)
    clinic.resolve("w", pages[0]["id"], "file")
    clinic.resolve("w", pages[1]["id"], "skip")
    assert clinic.store.one("layout")["approved"] == 0
    assert clinic.store.one("saved_test", expected="stop")["page"] == pages[1]["id"]


def test_a_changed_layout_is_held_and_then_learned_again(clinic):
    trusted(clinic)
    clinic.model.date_label = "Issued:"
    pages = show(clinic, *(slip(f"B-{n}", customer, day, rows, date_label="Issued:") for n, customer, day, rows in [
        (1, "Asha Menon", "25/05/2026", [("Crown", 2, 640.0), ("Lab", 1, 42.75)]),
        (2, "Tom Haddad", "26/05/2026", [("Visit", 1, 35.0)]),
        (3, "Leena Rossi", "27/05/2026", [("Lab", 3, 42.75), ("Visit", 2, 35.0)]),
    ]))  # fmt: skip
    assert clinic.store.count("layout") == 2
    assert [clinic.store.one("page", id=p["id"])["status"] for p in pages] == ["proposed"] * 3


def test_a_page_that_was_not_read_cannot_be_filed(clinic):
    trusted(clinic)
    (page,) = show(clinic, slip("A-11", note="").replace(b"CITY CLINIC ", b"CITY CLINIC COPY "))
    with pytest.raises(NotPossible, match="not read completely"):
        clinic.resolve("w", page["id"], "file")


def test_the_allowance_of_a_visitor_does_not_limit_the_network_printer():
    service = Service(Store(), Agents(), allowance=0)  # type: ignore[arg-type]
    for desk in ("visitor", PRINTER_DESK):
        service.open(desk, [])
    assert service.agent(PRINTER_DESK).ask(RuleText, [{"content": ""}])
    with pytest.raises(ModelError, match="allowance"):
        service.agent("visitor").ask(RuleText, [{"content": ""}])


def test_an_empty_allowance_stops_agent_work_but_loses_nothing(clinic):
    clinic.allowance = 0
    pages = show(clinic, *SAMPLES)
    assert {p["status"] for p in pages} == {"learning"}


def test_one_stack_of_pages_is_learned_once(clinic):
    show(clinic, *SAMPLES, slip("A-4", "Omar Novak", "30/04/2026", [("Visit", 2, 35.0)]))
    assert clinic.store.count("layout") == 1


def test_a_page_that_arrives_while_learning_is_not_forgotten(clinic, monkeypatch):
    meaning = clinic.model.meaning

    def slowly():
        monkeypatch.setattr(clinic.model, "meaning", meaning)
        clinic.receive("w", "till", slip("A-5", "Omar Novak", "30/04/2026", [("Visit", 2, 35.0)]))[1].result(10)
        return meaning()

    monkeypatch.setattr(clinic.model, "meaning", slowly)
    show(clinic, *SAMPLES)
    assert [p["status"] for p in clinic.store.find("page")] == ["proposed"] * 4


def test_a_record_knows_when_its_page_was_printed_and_not_only_when_it_was_filed(clinic):
    pages = show(clinic, *SAMPLES)
    clinic.store.change("page", {"id": pages[0]["id"]}, received="2026-12-01T08:00:00+00:00")
    clinic.resolve("w", pages[0]["id"], "file")
    entry = clinic.store.one("entry", key="A-1")
    assert entry["printed"] == "2026-12-01T08:00:00+00:00" < entry["filed"]


def test_a_layout_is_not_trusted_while_a_changed_amount_would_go_unnoticed(clinic):
    pages = show(clinic, *SAMPLES)
    clinic.store.change("layout", {"id": pages[0]["layout"]}, laws=[])
    clinic._strengthen = lambda *_: None  # no further evidence comes in
    for page in pages:
        clinic.resolve("w", page["id"], "file")
    assert clinic.store.one("layout")["approved"] == 3
    assert clinic.store.one("layout")["trusted"] == 0


def test_all_desks_together_have_a_limit_for_the_day():
    service = Service(Store(), Agents(), patience=0, daily=25)  # type: ignore[arg-type]
    service.open("one", [])
    service.open("two", [])
    question = [{"content": ""}]
    service.agent("one").ask(RuleText, question)
    for _ in range(2):
        service.agent("two").ask(RuleText, question)
    with pytest.raises(ModelError, match="today"):
        service.agent("one").ask(RuleText, question)
    service.day._day = date(2026, 1, 1)
    assert service.agent("one").ask(RuleText, question)


def test_every_desk_hears_that_the_model_is_silent_and_a_moment_later_it_is_asked_again(monkeypatch):
    agents = Agents()
    service = Service(Store(), agents, patience=0)  # type: ignore[arg-type]
    for desk in ("one", "two"):
        service.open(desk, [])

    def silent(*_):
        raise Silent

    with monkeypatch.context() as broken:
        broken.setattr(agents, "answers", silent)
        with pytest.raises(Silent):
            service.agent("one").ask(RuleText, [{"content": ""}])
    assert "does not answer" in service.agent("two").why_not()
    service.day.silent_until = 0.0
    assert service.agent("two").why_not() == ""
    assert service.agent("two").ask(RuleText, [{"content": ""}])


def test_a_desk_can_see_whether_agents_are_still_at_work(clinic, monkeypatch):
    seen = []

    def give_up(*_):
        seen.append(clinic.learning("w"))
        raise CannotLearn("no two agents agree")

    monkeypatch.setattr("ghostapi.service.learn", give_up)
    pages = show(clinic, *SAMPLES)
    assert seen == [[pages[0]["program"]]]
    assert clinic.learning("w") == []
    assert {p["status"] for p in pages} == {"learning"}


def test_a_complaint_that_no_layout_can_settle_is_not_made_again_and_again(monkeypatch):
    agents, written = Agents(), []
    monkeypatch.setattr(agents, "meaning", lambda: written.append(1) or Agents().meaning())
    monkeypatch.setattr("ghostapi.learn.unguarded", lambda *_: ["A changed 'price' would go unnoticed"])
    assert learn(agents, [page_from_job(s) for s in SAMPLES]).reader.layout.fields
    assert len(written) <= 3  # two writers, one of whom may have begun a correction
