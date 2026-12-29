import socket
import time

import pytest
from clinic import CUSTOMERS
from fastapi.testclient import TestClient
from test_service import SAMPLES, Agents, slip

from ghostapi import api
from ghostapi.service import Service
from ghostapi.store import Store


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api.demo, "customers", lambda: sorted(CUSTOMERS))
    service = Service(Store(), Agents(), patience=0)  # type: ignore[arg-type]
    with TestClient(api.create_app(service)) as client:
        client.service = service  # type: ignore[attr-defined]
        token = client.post("/api/workspaces?empty=true").json()["token"]
        client.headers["authorization"] = f"Bearer {token}"
        yield client


def send(client, *jobs):
    pages = [client.post("/api/print/till", content=job).json()["page"] for job in jobs]
    assert client.service.wait_until_idle(10)
    return pages


def test_a_printed_page_becomes_an_api_record(client):
    for page in send(client, *SAMPLES):
        assert client.post(f"/api/pages/{page}/decision", json={"action": "file"}).status_code == 204
    record = client.get("/v1/invoice/A-2").json()
    assert record["customer_name"] == "Tom Haddad"
    assert record["lines"][0]["quantity"] == "3"
    assert record["as_printed_at"]
    assert client.get("/v1/invoice", params={"customer_name": "Leena Rossi"}).json()["count"] == 1
    early_april = {"invoice_date_from": "2026-04-01", "invoice_date_to": "2026-04-05"}
    assert [r["key"] for r in client.get("/v1/invoice", params=early_april).json()["records"]] == ["A-2"]
    described = client.get("/v1/openapi.json").json()
    assert "invoice_date_to" in {p["name"] for p in described["paths"]["/v1/invoice"]["get"]["parameters"]}
    assert described["components"]["schemas"]["invoice"]["properties"]["invoice_date"]["format"] == "date"


def test_every_word_of_a_page_is_accounted_for(client):
    page = client.get(f"/api/pages/{send(client, *SAMPLES)[0]}").json()
    explained = page["fixed"] + [w for cell in page["cells"] for w in cell["words"]]
    assert sorted(explained) == [w["id"] for w in page["words"]]


def test_workspaces_cannot_see_each_other(client):
    page = send(client, slip("A-1"))[0]
    other = client.post("/api/workspaces").json()["token"]
    assert client.get(f"/api/pages/{page}", headers={"authorization": f"Bearer {other}"}).status_code == 404
    assert client.get("/api/state", headers={"authorization": "Bearer wrong"}).status_code == 401


def test_bad_requests_get_a_reason(client):
    assert client.post("/api/print/till", content=b"").status_code == 422
    assert client.post("/api/print/till", content=b"x" * 2_000_001).status_code == 413
    assert client.post("/api/print/bad name!", content=b"x").status_code == 422
    page = send(client, slip("A-1"))[0]
    refused = client.post(f"/api/pages/{page}/decision", json={"action": "file"})
    assert (refused.status_code, "not read completely" in refused.json()["detail"]) == (409, True)


def test_a_new_desk_has_two_learned_programs_that_still_read_every_page(client, monkeypatch):
    monkeypatch.undo()  # this desk comes with its own customers
    token = client.post("/api/workspaces").json()["token"]
    client.headers["authorization"] = f"Bearer {token}"
    state = client.get("/api/state").json()
    assert {x["program"] for x in state["layouts"] if x["trusted"]} == {"medibill", "gnucash"}
    assert {p["status"] for p in state["pages"]} == {"filed", "held"}
    assert client.post("/api/tests/run").json()["failed"] == 0
    for page in state["pages"]:
        detail = client.get(f"/api/pages/{page['id']}").json()
        explained = detail["fixed"] + [w for cell in detail["cells"] for w in cell["words"]]
        assert sorted(explained) == [w["id"] for w in detail["words"]]


def test_no_offered_invoice_has_a_number_that_is_on_the_desk_already(client):
    token = client.post("/api/workspaces").json()["token"]
    pages = client.get("/api/state", headers={"authorization": f"Bearer {token}"}).json()["pages"]
    offered = {s["number"] for s in client.get("/api/samples").json()}
    assert offered and not offered & {p["record"].get("invoice_number") for p in pages}


def test_samples_can_be_fetched_by_name_only(client):
    name = client.get("/api/samples").json()[0]["name"]
    assert client.get(f"/api/samples/{name}").content.startswith(b"%PDF-")
    assert client.get("/api/samples/..%2Fseed").status_code == 404


def test_the_container_serves_the_frontend_next_to_the_api(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<title>GhostAPI</title>")
    monkeypatch.setenv("GHOSTAPI_FRONTEND", str(tmp_path))
    with TestClient(api.create_app(Service(Store(), None))) as client:
        assert "GhostAPI" in client.get("/").text
        assert client.get("/health").json() == {"ok": True, "agents": None, "types_into": None}
        client.headers["authorization"] = f"Bearer {client.post('/api/workspaces?empty=true').json()['token']}"
        assert client.get("/api/state").json()["agents_off"] == "No language model is connected"


def test_a_job_sent_to_the_printer_port_arrives_on_a_desk_that_needs_its_token():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    service = Service(Store(), None)
    with TestClient(api.create_app(service, printer_port=port, printer_token="secret")) as client:
        with socket.create_connection(("127.0.0.1", port)) as printer:
            printer.sendall(slip("A-1"))
        deadline = time.monotonic() + 5
        while not service.store.count("page", workspace="local") and time.monotonic() < deadline:
            time.sleep(0.02)
        assert client.get("/api/state", headers={"authorization": "Bearer local"}).status_code == 401
        state = client.get("/api/state", headers={"authorization": "Bearer secret"}).json()
        assert [p["program"] for p in state["pages"]] == ["printer"]


def test_known_customers_can_come_from_a_file(tmp_path, monkeypatch):
    (tmp_path / "names.txt").write_text("Asha Menon\n\n  Tom Haddad \n")
    monkeypatch.setenv("GHOSTAPI_CUSTOMERS", str(tmp_path / "names.txt"))
    service = Service(Store(), None)
    for _ in range(2):  # a second start adds nothing twice
        with TestClient(api.create_app(service, printer_port=0)):
            assert service._customers("local") == {"Asha Menon", "Tom Haddad"}


def test_without_a_printer_its_token_opens_nothing():
    with TestClient(api.create_app(Service(Store(), None), printer_token="secret")) as client:
        for token in ("secret", "local", ""):
            assert client.get("/api/state", headers={"authorization": f"Bearer {token}"}).status_code == 401
