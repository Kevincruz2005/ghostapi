"""An API description written from learned layouts: the interface the old program never had."""

import contextlib
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from typing import Any

from .enter import REFERENCE
from .practice import Way
from .reader import Column, Layout, PrintedField
from .values import Kind, candidates

TYPES: dict[Kind, dict[str, Any]] = {
    "text": {"type": "string"},
    "code": {"type": "string"},
    "date": {"type": "string", "format": "date"},
    "number": {"type": "string", "format": "decimal"},
    "money": {"type": "string", "format": "decimal"},
    "percent": {"type": "string", "format": "decimal"},
}


def wanted_schema(way: Way) -> dict[str, Any]:
    """What has to be sent to have a document entered. The types come from the example it was learned with."""
    top = {name: _like(value) for name, value in way.example.items() if name not in (REFERENCE, "lines")}
    if lines := way.example.get("lines"):
        line = {name: _like(value) for name, value in lines[0].items()}
        items = {"type": "object", "properties": line, "required": [*line], "additionalProperties": False}
        top["lines"] = {"type": "array", "items": items, "minItems": 1, "maxItems": way.enter.most_lines}
    return {"type": "object", "properties": top, "required": [*top], "additionalProperties": False}


def _like(value: Any) -> dict[str, Any]:
    kind = "date" if candidates("date", str(value)) else "number" if isinstance(value, int | float) else "text"
    with contextlib.suppress(InvalidOperation):
        kind = "money" if kind == "text" and "." in str(value) and Decimal(str(value)) >= 0 else kind
    return TYPES[kind] | {"examples": [str(value)]}


def openapi_for(layouts: list[Layout], server: str, ways: Iterable[Way] = ()) -> dict[str, Any]:
    """One pair of endpoints for each kind of document. Newer layouts add to what older ones had.

    What GhostAPI has also learned to enter gets a third one.
    """
    paths: dict[str, Any] = {}
    schemas: dict[str, Any] = {}
    for layout in layouts:
        name = layout.document.lower().replace(" ", "-")
        schema = schemas.setdefault(name, {"type": "object", "properties": _common(name), "required": []})
        schema["properties"].update({f.name: _typed(f) for f in layout.fields})
        if layout.table:
            row = {"type": "object", "properties": {c.name: _typed(c) for c in layout.table.columns}}
            schema["properties"]["lines"] = {"type": "array", "items": row}
        always = {f.name for f in layout.fields if not f.optional}
        schema["required"] = sorted(always & set(schema["required"]) if schema["required"] else always)
        filters = [f for f in layout.fields if not f.free_text and f.kind != "text"]
        paths[f"/v1/{name}"] = {"get": _operation(f"List every {layout.document} that was printed and checked", {
            "type": "object", "properties": {"count": {"type": "integer"}, "records": {
                "type": "array", "items": {"$ref": f"#/components/schemas/{name}"}}}},
            [{"name": n, "in": "query", "schema": TYPES[f.kind]} for f in filters for n in _filters(f)])}  # fmt: skip
        paths[f"/v1/{name}/{{key}}"] = {"get": _operation(
            f"One {layout.document} by its number", {"$ref": f"#/components/schemas/{name}"},
            [{"name": "key", "in": "path", "required": True, "schema": {"type": "string"}}])}  # fmt: skip
    for way in ways:
        name = way.document.replace(" ", "-")
        key = {"name": "idempotency-key", "in": "header", "required": True, "schema": {"type": "string"},
               "description": "The same key is the same request, however often it is sent"}  # fmt: skip
        answer = {"type": "object", "properties": {"state": {"type": "string"}, "done": {"type": "boolean"}}}
        operation = _operation(f"Have one {way.document} entered into the program", answer, [key])
        operation["responses"] = {"202": operation["responses"]["200"]}
        body = {"required": True, "content": {"application/json": {"schema": wanted_schema(way)}}}
        paths.setdefault(f"/v1/{name}", {})["post"] = operation | {"requestBody": body}
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Printed records",
            "version": "1.0.0",
            "description": "Read from printouts of a program that has no API. Each record is as it was printed, "
            "not as it may be now.",
        },
        "servers": [{"url": server}],
        "paths": paths,
        "components": {"schemas": schemas, "securitySchemes": {"token": {"type": "http", "scheme": "bearer"}}},
        "security": [{"token": []}],
    }


def _filters(item: PrintedField) -> list[str]:
    return [item.name, f"{item.name}_from", f"{item.name}_to"] if item.kind == "date" else [item.name]


def _common(name: str) -> dict[str, Any]:
    return {
        "key": {"type": "string", "description": f"What identifies this {name}"},
        "as_printed_at": {"type": "string", "format": "date-time"},
        "page": {"type": "integer", "description": "The printed page this was read from"},
    }


def _typed(item: PrintedField | Column) -> dict[str, Any]:
    typed = dict(TYPES[item.kind])
    label = item.heading if isinstance(item, Column) else item.label
    return typed | ({"description": f"Printed as '{label}'"} if label else {})


def _operation(summary: str, answer: dict[str, Any], parameters: list[dict[str, Any]]) -> dict[str, Any]:
    content = {"application/json": {"schema": answer}}
    return {
        "summary": summary,
        "parameters": parameters,
        "responses": {"200": {"description": "OK", "content": content}},
    }
