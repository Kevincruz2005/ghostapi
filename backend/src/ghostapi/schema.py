"""An API description written from learned layouts: the interface the old program never had."""

from typing import Any

from .reader import Column, Layout, PrintedField
from .values import Kind

TYPES: dict[Kind, dict[str, Any]] = {
    "text": {"type": "string"},
    "code": {"type": "string"},
    "date": {"type": "string", "format": "date"},
    "number": {"type": "string", "format": "decimal"},
    "money": {"type": "string", "format": "decimal"},
    "percent": {"type": "string", "format": "decimal"},
}


def openapi_for(layouts: list[Layout], server: str) -> dict[str, Any]:
    """One pair of endpoints for each kind of document. Newer layouts add to what older ones had."""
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
