from fakes import FakeModel

from ghostapi.remarks import RemarkReader


def said(*entries):
    return {"texts": [{"number": n, "reason": "because", "effect": e} for n, e in entries]}


def test_skipped_texts_are_asked_again():
    model = FakeModel(said((1, "no effect")), said((1, "stops it")))
    judged = RemarkReader(model).judge("invoice", ["Thank you", "Do not bill"])
    assert [judged[t][0] for t in ("Thank you", "Do not bill")] == ["no effect", "stops it"]


def test_a_text_the_agent_never_answers_is_unclear():
    model = FakeModel(*[said()] * 3)
    assert RemarkReader(model).judge("invoice", ["??"])["??"][0] == "unclear"


def test_a_judged_text_costs_nothing_the_second_time():
    model = FakeModel(said((1, "no effect")))
    reader = RemarkReader(model)
    reader.judge("invoice", ["Thank you"])
    reader.judge("invoice", ["Thank you"])
    assert len(model.asked) == 1
