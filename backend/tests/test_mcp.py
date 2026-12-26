import pytest
from test_api import client, send  # noqa: F401
from test_service import SAMPLES, slip

HEADERS = {"accept": "application/json, text/event-stream", "mcp-protocol-version": "2025-06-18"}


@pytest.fixture
def ask(client):  # noqa: F811
    def ask(method, **params):
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        return client.post("/mcp/", json=body, headers=HEADERS).json()["result"]

    for page in send(client, *SAMPLES):
        client.post(f"/api/pages/{page}/decision", json={"action": "file"})
    send(client, slip("A-9", total=1.0))
    ask.client = client
    return ask


def call(ask, name, **arguments):
    return ask("tools/call", name=name, arguments=arguments)["structuredContent"]


def test_every_learned_document_becomes_a_typed_tool(ask):
    tools = {t["name"]: t for t in ask("tools/list")["tools"]}
    filters = tools["find_invoice"]["inputSchema"]["properties"]
    assert filters["invoice_date_from"]["format"] == "date"
    assert "note" not in filters


def test_an_agent_learns_what_is_missing_from_the_answer(ask):
    answer = call(ask, "find_invoice", invoice_date_from="2026-04-01", invoice_date_to="2026-04-05")
    assert [r["invoice_number"] for r in answer["records"]] == ["A-2"]
    assert answer["records"][0]["as_printed_at"]
    assert answer["pages_held_and_not_included"] == 1
    assert "total" in call(ask, "list_pages_that_wait_for_a_person")["pages"][0]["reasons"][0]


def test_without_a_token_there_is_nothing_to_see(ask):
    ask.client.headers["authorization"] = "Bearer wrong"
    assert [t["name"] for t in ask("tools/list")["tools"]] == ["list_pages_that_wait_for_a_person"]
    assert ask("tools/call", name="find_invoice", arguments={})["isError"]


def test_a_filter_that_does_not_exist_is_an_error_and_not_ignored(ask):
    assert "Unknown filters: colour" in call(ask, "find_invoice", colour="red")["error"]
