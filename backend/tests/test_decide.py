from clinic import CUSTOMERS, invoice, learned
from fakes import FakeModel

from ghostapi.decide import decide
from ghostapi.remarks import RemarkReader, Rule


def judged(effect, rule=0):
    """An agent that says the same about every text it is asked about."""

    def answer(shape, messages):
        count = messages[-1]["content"].count("\n")
        entries = [
            {"number": n + 1, "reason": "because", "steers": False, "effect": effect, "rule": rule}
            for n in range(count)
        ]
        return shape.model_validate({"texts": entries})

    return FakeModel(*[answer] * 5)


def outcome(page, model, rules=()):
    return decide(*learned(), page, CUSTOMERS, RemarkReader(model, list(rules)))


def test_a_clean_page_goes_ahead():
    assert outcome(invoice(), judged("no effect")).go


def test_the_agent_is_not_asked_when_code_already_found_a_reason_to_hold():
    model = judged("no effect")
    decision = outcome(invoice(total=1.0), model)
    assert [p.kind for p in decision.problems] == ["broken law"]
    assert model.asked == []


def test_an_unknown_customer_is_held():
    assert [p.kind for p in outcome(invoice(customer="Asha Menom"), judged("no effect")).problems] == [
        "unknown customer"
    ]


def test_a_remark_on_a_page_of_a_new_customer_is_not_kept_quiet():
    decision = outcome(invoice(customer="Asha Kumar", note="VOID"), judged("stops it"))
    assert {p.kind for p in decision.problems} == {"unknown customer", "remark stops it"}


def test_a_doubtful_remark_is_held_until_a_rule_covers_it():
    page = invoice(note="Do not bill")
    assert not outcome(page, judged("stops it")).go
    assert outcome(page, judged("stops it", 1), [Rule(1, "Warranty visits", "skip")]).skip_rule == 1
    assert outcome(page, judged("stops it", 1), [Rule(1, "Paid later", "file")]).go


def test_a_remark_is_judged_even_if_the_layout_does_not_call_it_free_text():
    reader, laws = learned()
    note = next(f for f in reader.layout.fields if f.name == "note")
    note.free_text = False
    model = judged("stops it")
    decision = decide(reader, laws, invoice(note="CANCELLED"), CUSTOMERS, RemarkReader(model))
    assert not decision.go
    assert "note: CANCELLED" in model.asked[0][-1]["content"]


def test_words_the_table_keeps_using_are_not_judged():
    reader, laws = learned()
    assert "Crown" in reader.familiar["description"]
    model = judged("no effect")
    decide(reader, laws, invoice(rows=[("Crown", 2, 640.0)]), CUSTOMERS, RemarkReader(model))
    assert model.asked == []


def test_an_ordinary_invoice_number_is_not_judged():
    reader, _ = learned()
    assert reader.familiar["invoice_number"] == ["A-#"]
    assert "note" not in reader.familiar
