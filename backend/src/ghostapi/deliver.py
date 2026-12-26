"""Send filed records on to another system, and keep trying until it has them.

A record is written down first and sent afterwards, so nothing is lost if either side stops. Every try carries the same
key, so a receiver that saw it before can ignore it.
"""

import hashlib
import hmac
import json
import logging
import threading
from typing import Any

import httpx

from .records import public
from .store import Store, now

EVERY = 2.0  # seconds between looks for new records
LONGEST_WAIT = 300.0  # seconds between tries while the receiver is down

log = logging.getLogger(__name__)


def signature(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class Delivery:
    def __init__(self, store: Store, workspace: str, url: str, secret: str, http: httpx.Client | None = None):
        self.store, self.workspace, self.url, self.secret = store, workspace, url, secret
        self.http = http or httpx.Client(timeout=15)
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="delivery", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        wait = EVERY
        while not self._stop.wait(wait):
            wait = EVERY if self.send_waiting() else min(wait * 2, LONGEST_WAIT)

    def send_waiting(self) -> bool:
        """Send what has not arrived yet, oldest first. False if the receiver needs a rest."""
        for entry in self.store.find("entry", "id", workspace=self.workspace, delivered=None):
            answer = self._send(entry)
            if answer is None or answer.status_code in (408, 429) or answer.status_code >= 500:
                return False
            if answer.is_success:
                self.store.change("entry", {"id": entry["id"]}, delivered=now())
                self._tell("Sent on", entry)
            else:  # trying again would not change its mind, so a person has to look
                self.store.change("entry", {"id": entry["id"]}, delivered=f"refused ({answer.status_code})")
                self._tell(f"The receiving system refused this record with status {answer.status_code}:", entry)
        return True

    def _send(self, entry: dict[str, Any]) -> httpx.Response | None:
        body = json.dumps({"document": entry["document"], **public(entry)}, sort_keys=True).encode()
        key = f"{self.workspace}/{entry['document']}/{entry['key']}"
        headers = {
            "content-type": "application/json",
            "idempotency-key": hashlib.sha256(key.encode()).hexdigest(),
            "x-ghostapi-signature": signature(self.secret, body),
        }
        try:
            return self.http.post(self.url, content=body, headers=headers)
        except httpx.HTTPError as error:
            log.warning("the receiving system cannot be reached: %s", type(error).__name__)
            return None

    def _tell(self, what: str, entry: dict[str, Any]) -> None:
        text = f"{what} {entry['document']} {entry['key']}"
        self.store.add("event", workspace=self.workspace, at=now(), who="delivery", what=text, page=entry["page"])
