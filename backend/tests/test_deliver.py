import json

import httpx
import pytest

from ghostapi.deliver import Delivery, signature
from ghostapi.store import Store


@pytest.fixture
def filed():
    store = Store()
    store.add("workspace", id="local", created="now")
    entry = {"document": "invoice", "page": 1, "printed": "then", "filed": "now", "record": {"total": "5.00"}}
    for key in ("A-1", "A-2"):
        store.add("entry", workspace="local", key=key, **entry)
    return store


def deliver(store, *answers):
    seen, waiting = [], list(answers)

    def receive(request):
        seen.append(request)
        answer = waiting.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer)

    http = httpx.Client(transport=httpx.MockTransport(receive))
    return Delivery(store, "local", "http://books.test/in", "secret", http), seen


def test_records_arrive_signed_and_only_once(filed):
    delivery, seen = deliver(filed, 200, 201)
    assert delivery.send_waiting()
    assert delivery.send_waiting()
    assert [json.loads(r.content)["key"] for r in seen] == ["A-1", "A-2"]
    assert seen[0].headers["x-ghostapi-signature"] == signature("secret", seen[0].content)


def test_an_outage_delays_a_record_but_does_not_lose_it(filed):
    delivery, seen = deliver(filed, httpx.ConnectError("down"), 503, 200, 200)
    assert [delivery.send_waiting() for _ in range(3)] == [False, False, True]
    assert len({r.headers["idempotency-key"] for r in seen[:3]}) == 1
    assert filed.count("entry", delivered=None) == 0


def test_a_refused_record_is_reported_and_does_not_block_the_next(filed):
    delivery, _ = deliver(filed, 422, 200)
    assert delivery.send_waiting()
    assert "refused this record with status 422: invoice A-1" in filed.one("event")["what"]
    assert filed.one("entry", key="A-1")["delivered"] == "refused (422)"
