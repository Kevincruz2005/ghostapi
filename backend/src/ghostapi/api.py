"""The web interface: printing, decisions, and a typed API over everything an old program has printed."""

import logging
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import demo
from .bridge import Between, Bridge
from .capture import BadJob, PrinterServer
from .deliver import Delivery
from .enter import Refused, shown_request
from .llm import Model, ModelError
from .mcp import PrintedRecords
from .page import join
from .practice import Way, approved_ways
from .program import Fault, Program, Task
from .reader import apply
from .records import MOST, public, search
from .remarks import Action
from .schema import openapi_for
from .service import PRINTER_DESK, NotPossible, Service, laws_of, means, page_of, reader_of
from .store import Store

LARGEST_UPLOAD = 2_000_000  # bytes
MOST_PAGES = 200  # in one workspace
NEW_WORKSPACES = 100  # from one address in an hour, which can be a whole office

log = logging.getLogger(__name__)


class DecisionBody(BaseModel):
    action: Action


class FaultBody(BaseModel):
    fault: Fault


class DateBody(BaseModel):
    printed: str
    meaning: date


class Slower:
    """Counts requests by address, so that one visitor cannot use up the demo for everybody."""

    def __init__(self, most: int, seconds: float):
        self.most, self.seconds = most, seconds
        self._seen: defaultdict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, who: str) -> None:
        with self._lock:
            seen, moment = self._seen[who], time.monotonic()
            while seen and moment - seen[0] > self.seconds:
                seen.popleft()
            if len(seen) >= self.most:
                raise HTTPException(429, "Too many requests. Please try again later")
            seen.append(moment)


def workspace_of(request: Request, authorization: Annotated[str, Header()] = "") -> str:
    workspace = request.app.state.desk_of(authorization)
    if workspace is None:
        raise HTTPException(401, "Unknown workspace")
    return workspace


Workspace = Annotated[str, Depends(workspace_of)]


def create_app(service: Service, printer_port: int | None = None, printer_token: str = "",
               program: Program | None = None, bridge: Bridge | None = None) -> FastAPI:  # fmt: skip
    printer_token = printer_token or secrets.token_urlsafe(24)

    def desk_of(authorization: str) -> str | None:
        """The workspace that a bearer token opens. What the printer receives is only for those who have its token."""
        token = authorization.removeprefix("Bearer ").strip()
        if secrets.compare_digest(token.encode(), printer_token.encode()):
            return PRINTER_DESK if service.store.one("workspace", id=PRINTER_DESK) else None
        return token if token not in ("", PRINTER_DESK) and service.store.one("workspace", id=token) else None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        printer = None
        if printer_port is not None:
            listed = os.environ.get("GHOSTAPI_CUSTOMERS")
            names = Path(listed).read_text().splitlines() if listed else []
            service.open(PRINTER_DESK, [name.strip() for name in names if name.strip()])
            host = os.environ.get("GHOSTAPI_PRINTER_HOST", "127.0.0.1")  # a printer asks nobody for a password
            receive = program.printed if program else lambda job: service.receive(PRINTER_DESK, "printer", job)
            printer = PrinterServer(receive, host, printer_port)
            threading.Thread(target=printer.serve_forever, name="printer", daemon=True).start()
            log.info("printer is listening on port %s", printer_port)
            log.info("what it receives is at /#/open/%s", printer_token)
        delivery = None
        if url := os.environ.get("GHOSTAPI_DELIVER_TO"):
            delivery = Delivery(service.store, PRINTER_DESK, url, os.environ["GHOSTAPI_DELIVER_SECRET"])
            delivery.start()
        if program:
            program.resume()
        if bridge:
            bridge.resume()
        async with for_agents.server.session_manager.run():
            yield
        if delivery:
            delivery.stop()
        if printer:
            printer.shutdown()
            printer.server_close()

    for_agents = PrintedRecords(service.store, desk_of, program)
    mcp_app = for_agents.app()
    app = FastAPI(title="GhostAPI", version="1.0.0", lifespan=lifespan, docs_url="/docs", redoc_url=None)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=os.environ.get("GHOSTAPI_ORIGINS", "http://localhost:5173").split(","),
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["authorization", "content-type", "idempotency-key"],
    )
    store, slower = service.store, Slower(NEW_WORKSPACES, 3600)
    app.state.desk_of = desk_of

    @app.exception_handler(NotPossible)
    async def not_possible(_: Request, error: NotPossible) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(Refused)
    async def refused(_: Request, error: Refused) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(BadJob)
    async def bad_job(_: Request, error: BadJob) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 422)

    @app.exception_handler(ModelError)
    async def no_model(_: Request, error: ModelError) -> JSONResponse:
        log.warning("agent work failed: %s", error)
        return JSONResponse({"detail": "The agent is not available right now"}, 503)

    def page_row(number: int, workspace: str) -> dict[str, Any]:
        row = store.one("page", workspace=workspace, id=number)
        if not row:
            raise HTTPException(404, "There is no such page")
        return row

    @app.get("/health")
    def health() -> dict[str, Any]:
        agents, types_into = service.model.name if service.model else None, program.name if program else None
        return {"ok": True, "agents": agents, "types_into": types_into}

    @app.post("/api/workspaces", status_code=201)
    def new_workspace(request: Request, empty: bool = False) -> dict[str, str]:
        """A desk of your own. It comes with two programs that were learned before, unless you ask for an empty one."""
        slower.check(request.client.host if request.client else "")
        token = secrets.token_urlsafe(24)
        service.open(token, demo.customers())
        if not empty:
            demo.furnish(store, token)
            if program and program.demo:
                demo.teach(program, token)
                if bridge:
                    demo.connect(bridge, token)
        return {"token": token}

    @app.get("/api/samples")
    def samples(garage: bool = False) -> list[dict[str, str]]:
        return demo.samples(garage)

    @app.get("/api/samples/{name}")
    def sample(name: str) -> Response:
        data = demo.sample(name)
        if data is None:
            raise HTTPException(404, "There is no such sample")
        return Response(data, media_type="application/pdf")

    @app.post("/api/print/{program}", status_code=202)
    async def print_page(program: str, request: Request, workspace: Workspace) -> dict[str, int]:
        """Send raw printer data: line printer text, PostScript or PDF."""
        if not program.replace("-", "").isalnum() or len(program) > 40:
            raise HTTPException(422, "A program name has only letters, digits and hyphens")
        data = bytearray()
        async for part in request.stream():
            data += part
            if len(data) > LARGEST_UPLOAD:
                raise HTTPException(413, "The print job is too large")
        if store.count("page", workspace=workspace) >= MOST_PAGES:
            raise HTTPException(429, "This workspace is full")
        number, _ = await run_in_threadpool(service.receive, workspace, program, bytes(data))
        return {"page": number}

    @app.get("/api/state")
    def state(workspace: Workspace, after: int = 0) -> dict[str, Any]:
        """Everything the screen needs, small enough to ask for every second."""
        pages = store.find("page", "id DESC", workspace=workspace)
        layouts = store.find("layout", "id DESC", workspace=workspace)
        used = store.one("workspace", id=workspace) or {}
        return {
            "pages": [
                {k: p[k] for k in ("id", "program", "received", "status", "layout", "record", "problems", "decided_by")}
                for p in pages
            ],
            "layouts": [
                {
                    k: x[k]
                    for k in ("id", "program", "document", "created", "approved", "trusted", "replaces", "sources")
                }
                | {"checks": len(x["laws"]), "retired": any(y["replaces"] == x["id"] for y in layouts)}
                for x in layouts
            ],
            "rules": store.find("rule", "id DESC", workspace=workspace),
            "tests": [
                {k: t[k] for k in ("id", "page", "expected", "why", "passed")}
                for t in store.find("saved_test", "id DESC", workspace=workspace)
            ],
            "filed": store.find("entry", "id DESC", workspace=workspace),
            "requests": store.find("request", "id DESC", workspace=workspace),
            "way": way_of(workspace),
            "bridge": bridge_of(workspace),
            "carried": store.find("carried", "id DESC", workspace=workspace),
            "events": [e for e in store.find("event", "id DESC", 80, workspace=workspace) if e["id"] > after],
            "confirmations_needed": service.trust_after,
            "agent_tokens": used.get("tokens", 0),
            "learning": service.learning(workspace),
            "agents_off": service.agent(workspace).why_not(),
        }

    def way_of(workspace: str) -> dict[str, Any] | None:
        """What a person has to know before they approve how something is entered."""
        if program is None or not program.serves(workspace):
            return None
        row = store.one("way", workspace=workspace, program=program.name)
        shown = {"program": program.name, "practising": program.learning(workspace), "can_practise": bool(program.task)}
        if row is None:
            return shown
        way = Way.model_validate(row["learned"])
        return shown | {
            "document": way.document, "approved": row["approved"], "example": way.example,
            "accounts": demo.accounts() if program.demo else None, "links": way.links.model_dump(),
            "always_typed": way.always_typed(), "most_lines": way.enter.most_lines,
            "steps": len(way.enter.before) + len(way.enter.line) + len(way.enter.after) + len(way.enter.leaving),
        }  # fmt: skip

    def bridge_of(workspace: str) -> dict[str, Any] | None:
        """What a person has to know before they approve what goes from one program into the other."""
        if bridge is None or program is None or not program.serves(workspace):
            return None
        row = bridge.row(workspace)
        shown = {"source": bridge.between.source, "target": program.name, "learning": workspace in bridge.learning}
        return shown | ({"plan": row["plan"], "approved": row["approved"]} if row else {})

    def bridged(workspace: str) -> Bridge:
        if bridge is None or not connected(workspace):
            raise HTTPException(404, "No two programs are connected")
        return bridge

    def connected(workspace: str) -> Program:
        if program is None or not program.serves(workspace):
            raise HTTPException(404, "No program is connected to a terminal")
        return program

    @app.post("/api/way/practise", status_code=202)
    def practise_now(workspace: Workspace) -> None:
        """Let the agents find out how to enter something, on the practice copy."""
        connected(workspace).learn(workspace)

    @app.post("/api/way/approve", status_code=204)
    def approve_way(workspace: Workspace) -> None:
        connected(workspace).approve(workspace)

    @app.post("/api/bridge/learn", status_code=202)
    def learn_bridge(workspace: Workspace) -> None:
        """Let an agent say what goes where, from pages of the first program that were filed already."""
        bridged(workspace).learn(workspace)

    @app.post("/api/bridge/approve", status_code=204)
    def approve_bridge(workspace: Workspace) -> None:
        bridged(workspace).approve(workspace)

    @app.post("/api/carried/{entry}/again", status_code=204)
    def carry_again(entry: int, workspace: Workspace) -> None:
        bridged(workspace).again(workspace, entry)

    @app.get("/api/requests/{number}/screens")
    def screens(number: int, workspace: Workspace, after: int = 0) -> list[dict[str, Any]]:
        """What the program showed while this request was entered, or while practising if the number is 0."""
        return [
            {"at": at, "note": s} if isinstance(s, str) else {"at": at, **asdict(s)}
            for at, request, s in list(connected(workspace).typist.screens[workspace])
            if request == number and at > after
        ]

    @app.post("/api/requests/{number}/again", status_code=202)
    def look_again(number: int, workspace: Workspace) -> None:
        connected(workspace).look_again(workspace, number)

    @app.post("/api/fault", status_code=204)
    def arm_fault(body: FaultBody, workspace: Workspace) -> None:
        """Let something go wrong during the next entry, to see that nothing is lost or entered twice."""
        connected(workspace).arm(workspace, body.fault)

    @app.get("/api/pages/{number}")
    def page(number: int, workspace: Workspace) -> dict[str, Any]:
        """One page with every word on it and what explains that word."""
        row = page_row(number, workspace)
        printed = page_of(row)
        layout = store.one("layout", id=row["layout"]) if row["layout"] else None
        reading = apply(reader_of(layout), printed) if layout else None
        dates = []
        for problem in row["problems"]:
            if problem["kind"] == "ambiguous" and layout:
                text = join([w for w in printed.words if w.id in problem["words"]])
                possible = {means(n, text) for n in reader_of(layout).notations.get("date", [])} - {None}
                dates.append({"printed": text, "meanings": sorted(str(d) for d in possible)})
        return {
            **{
                k: row[k] for k in ("id", "status", "program", "received", "layout", "record", "problems", "decided_by")
            },
            "width": printed.width,
            "height": printed.height,
            "words": [{k: getattr(w, k) for k in ("id", "text", "x0", "x1", "y", "size")} for w in printed.words],
            "fixed": reading.fixed if reading else [],
            "cells": [asdict(c) for c in reading.cells] if reading else [],
            "dates": dates,
            "events": store.find("event", workspace=workspace, page=number),
        }

    @app.get("/api/pages/{number}/job")
    def job(number: int, workspace: Workspace) -> Response:
        """The print job exactly as it arrived."""
        data = page_row(number, workspace)["job"]
        kind = "application/pdf" if data.lstrip().startswith(b"%PDF-") else "application/octet-stream"
        return Response(data, media_type=kind, headers={"content-disposition": f"attachment; filename=page-{number}"})

    @app.post("/api/pages/{number}/decision", status_code=204)
    def decide_page(number: int, body: DecisionBody, workspace: Workspace) -> None:
        service.resolve(workspace, number, body.action)

    @app.post("/api/pages/{number}/date", status_code=204)
    def settle_date(number: int, body: DateBody, workspace: Workspace) -> None:
        service.settle_date(workspace, number, body.printed, body.meaning)

    @app.post("/api/pages/{number}/rule", status_code=201)
    def suggest_rule(number: int, body: DecisionBody, workspace: Workspace) -> dict[str, Any]:
        rule = store.one("rule", id=service.propose(workspace, number, body.action))
        assert rule
        return rule

    @app.post("/api/rules/{number}/approve", status_code=204)
    def approve_rule(number: int, workspace: Workspace) -> None:
        service.approve_rule(workspace, number)

    @app.delete("/api/rules/{number}", status_code=204)
    def drop_rule(number: int, workspace: Workspace) -> None:
        service.drop_rule(workspace, number)

    @app.get("/api/layouts/{number}")
    def layout(number: int, workspace: Workspace) -> dict[str, Any]:
        row = store.one("layout", workspace=workspace, id=number)
        if not row:
            raise HTTPException(404, "There is no such layout")
        return row | {"laws": [{"form": x.form, "says": str(x)} for x in laws_of(row)]}

    @app.post("/api/tests/run")
    def run_tests(workspace: Workspace) -> dict[str, int]:
        return {"failed": service.run_tests(workspace), "tests": store.count("saved_test", workspace=workspace)}

    @app.get("/v1/openapi.json", include_in_schema=False)
    def typed(workspace: Workspace, request: Request) -> dict[str, Any]:
        layouts = [reader_of(x).layout for x in store.find("layout", workspace=workspace)]
        return openapi_for(layouts, str(request.base_url), approved_ways(store, workspace))

    @app.get("/v1/{document}")
    def records(document: str, request: Request, workspace: Workspace, limit: int = 50) -> dict[str, Any]:
        """Filed records of one kind of document. Any other query parameter filters by that value.

        For a date, `invoice_date_from` and `invoice_date_to` give a range.
        """
        wanted = {k: v for k, v in request.query_params.items() if k != "limit"}
        found = search(store, workspace, document.replace("-", " "), wanted)
        return {"document": document, "count": len(found), "records": found[: max(1, min(limit, MOST))]}

    @app.post("/v1/{document}", status_code=202)
    def enter(document: str, wanted: dict[str, Any], workspace: Workspace,
              idempotency_key: Annotated[str, Header(min_length=1, max_length=200)]) -> dict[str, Any]:  # fmt: skip
        """Have a document entered into the program. Send the same key again to ask how it went."""
        way = way_of(workspace) or {}
        if way.get("document") != document.replace("-", " "):
            raise HTTPException(404, f"Nobody has learned how to enter one {document}")
        return shown_request(connected(workspace).enter(workspace, idempotency_key, wanted))

    @app.get("/v1/{document}/{key:path}")
    def record(document: str, key: str, workspace: Workspace) -> dict[str, Any]:
        entry = store.one("entry", workspace=workspace, document=document.replace("-", " "), key=key)
        if not entry:
            raise HTTPException(404, f"No {document} {key} has been printed")
        return public(entry)

    app.mount("/mcp", mcp_app)
    # In the container one server gives out both halves. During development the frontend has its own.
    folder = os.environ.get("GHOSTAPI_FRONTEND")
    if folder:
        app.mount("/", StaticFiles(directory=folder, html=True), name="frontend")
    return app


def from_env() -> FastAPI:
    """The app as it is run by a server: `uvicorn --factory ghostapi.api:from_env`."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        model: Model | None = Model.from_env()
    except ModelError as error:
        log.warning("running without agents: %s", error)
        model = None
    port = os.environ.get("GHOSTAPI_PRINTER_PORT")
    store = Store(os.environ.get("GHOSTAPI_DATA", "data/ghostapi.db"))
    service = Service(store, model, daily=int(os.environ.get("GHOSTAPI_TOKENS_PER_DAY", 5_000_000)))
    program = program_from_env(service)
    token = os.environ.get("GHOSTAPI_PRINTER_TOKEN", "")
    return create_app(service, int(port) if port else None, token, program, bridge_from_env(service, program))


def bridge_from_env(service: Service, program: Program | None) -> Bridge | None:
    """GHOSTAPI_BRIDGE is a file that says which program prints what should be entered into the one at the terminal."""
    file = os.environ.get("GHOSTAPI_BRIDGE")
    if program is None or not (file or program.demo):
        return None
    between = (
        Between.model_validate_json(Path(file).read_text())
        if file
        else Between(source=demo.GARAGE, tables=demo.tables())
    )
    return Bridge(service, program, between)


def program_from_env(service: Service) -> Program | None:
    """GHOSTAPI_TERMINAL is host:port of the program. GHOSTAPI_TASK is a file that says what to learn to enter."""
    address = os.environ.get("GHOSTAPI_TERMINAL")
    if not address:
        return None
    host, _, port = address.rpartition(":")
    file = os.environ.get("GHOSTAPI_TASK")
    shared = os.environ.get("GHOSTAPI_TERMINAL_SHARED") == "1"  # as in the demo: one company for each desk
    task = Task.model_validate_json(Path(file).read_text()) if file else demo.task() if shared else None
    name = os.environ.get("GHOSTAPI_PROGRAM", "terminal")
    return Program(service, name, (host, int(port)), task, shared, demo=shared and not file)
