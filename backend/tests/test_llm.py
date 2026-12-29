import httpx
import pytest
from pydantic import BaseModel

from ghostapi import llm
from ghostapi.llm import Model, Refused, Silent


class Answer(BaseModel):
    total: str


def model(*replies, monkeypatch):
    waiting = list(replies)
    monkeypatch.setattr(llm.time, "sleep", lambda _: None)
    made = Model("http://model.test/v1/", "key", "test")
    made._http = httpx.Client(base_url="http://model.test/v1/", transport=httpx.MockTransport(lambda _: waiting.pop(0)))
    return made


def reply(content):
    usage = {"prompt_tokens": 7, "completion_tokens": 3}
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}], "usage": usage})


def test_a_busy_service_and_a_broken_answer_are_tried_again(monkeypatch):
    asked = model(httpx.Response(429), reply('{"total": "1'), reply('{"total": "12.00"}'), monkeypatch=monkeypatch)
    assert asked.ask(Answer, []).total == "12.00"
    assert asked.usage.tokens == 20


def test_an_answer_with_missing_parts_is_not_a_crash(monkeypatch):
    empty = httpx.Response(200, json={"choices": None, "usage": None})
    assert model(empty, reply('{"total": "1"}'), monkeypatch=monkeypatch).ask(Answer, []).total == "1"


def test_several_answers_come_from_one_question(monkeypatch):
    said = [{"message": {"content": c}} for c in ('{"total": "1"}', "cut o", '{"total": "2"}')]
    asked = model(httpx.Response(200, json={"choices": said}), monkeypatch=monkeypatch)
    assert [a.total for a in asked.answers(Answer, [], "low", 0.2, 3)] == ["1", "2"]


@pytest.mark.parametrize(
    "said",
    ['{\n{"total": "1"}', '**Short answer{ \t"total": "1"}', '{{"total": "1"}}', '{"{"total": "1"}', '{"total": "1"}'],
)
def test_words_or_a_brace_before_the_answer_do_no_harm(said, monkeypatch):
    assert model(reply(said), monkeypatch=monkeypatch).ask(Answer, []).total == "1"


@pytest.mark.parametrize("said", ['{"total": "1"} or {"total": "2"}', '{"lines": {"total": "1"}', "none", "", None])
def test_an_answer_that_is_not_one_whole_object_is_asked_for_again(said, monkeypatch):
    assert model(reply(said), reply('{"total": "9"}'), monkeypatch=monkeypatch).ask(Answer, []).total == "9"


def test_a_service_that_gives_one_answer_at_a_time_is_asked_more_often(monkeypatch):
    refusal = httpx.Response(400, json={"error": {"message": "'n' is not supported for values greater than 1"}})
    asked = model(refusal, reply('{"total": "1"}'), reply('{"total": "2"}'), monkeypatch=monkeypatch)
    assert sorted(a.total for a in asked.answers(Answer, [], "low", 0.2, 2)) == ["1", "2"]


def test_a_text_the_service_will_not_read_is_told_apart_from_an_outage(monkeypatch):
    refusal = httpx.Response(400, json={"error": {"code": "content_filter"}})
    with pytest.raises(Refused):
        model(refusal, refusal, monkeypatch=monkeypatch).ask(Answer, [])
    with pytest.raises(Silent):
        model(*[httpx.Response(503)] * 5, monkeypatch=monkeypatch).ask(Answer, [])


def test_a_key_that_is_no_longer_taken_is_not_tried_again_and_not_told_to_visitors(monkeypatch):
    with pytest.raises(Silent) as told:
        model(httpx.Response(401, text="Invalid bearer token"), monkeypatch=monkeypatch).ask(Answer, [])
    assert str(told.value) == "The language model does not answer at the moment"
