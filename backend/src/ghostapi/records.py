"""Looking up what was filed. The web API and the MCP server both answer from here."""

from typing import Any

from .reader import Layout
from .service import reader_of
from .store import Store

MOST = 200


def public(entry: dict[str, Any]) -> dict[str, Any]:
    """Paper cannot know what changed later, so every record says when it was printed."""
    return {"key": entry["key"], "as_printed_at": entry["printed"], "page": entry["page"], **entry["record"]}


def search(store: Store, workspace: str, document: str, wanted: dict[str, str]) -> list[dict[str, Any]]:
    """Filed records whose values are exactly these. `_from` and `_to` after a name give the ends of a range of days."""

    def fits(record: dict[str, Any]) -> bool:
        for name, value in wanted.items():
            if name.endswith("_from") and name not in record:
                good = str(record.get(name.removesuffix("_from")) or "") >= value
            elif name.endswith("_to") and name not in record:
                day = record.get(name.removesuffix("_to"))
                good = day is not None and str(day) <= value
            else:
                good = str(record.get(name)) == value
            if not good:
                return False
        return True

    found = store.find("entry", "id DESC", workspace=workspace, document=document)
    return [public(e) for e in found if fits(e["record"])]


def layouts(store: Store, workspace: str) -> dict[str, list[Layout]]:
    """The learned layouts for each kind of document, newest first."""
    kinds: dict[str, list[Layout]] = {}
    for row in store.find("layout", "id DESC", workspace=workspace):
        kinds.setdefault(row["document"], []).append(reader_of(row).layout)
    return kinds
