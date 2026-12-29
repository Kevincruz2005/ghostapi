"""The one place that talks to a language model."""

import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

LONGEST = 8000  # tokens in one answer, including the reasoning before it
SHORT = 2000  # the same for questions that need little thought; an agent that goes on longer has lost its way
TEMPERATURE = 0.2  # at the default of 1 some answers never end
log = logging.getLogger(__name__)
Answer = TypeVar("Answer", bound=BaseModel)


class ModelError(RuntimeError):
    """The model could not be reached or did not give a usable answer."""


class Refused(ModelError):
    """The service will not read this text or will not show its answer to it."""


class Silent(ModelError):
    """The service does not answer or no longer takes the key. The log says more than a visitor needs to know."""

    def __init__(self) -> None:
        super().__init__("The language model does not answer at the moment")


class Asks(Protocol):
    """Anything that answers like a language model."""

    def answers(self, shape: type[Answer], messages: list[dict[str, str]], effort: str, temperature: float,
                count: int) -> list[Answer]:  # fmt: skip
        """Up to `count` separate answers to one question, and at least one."""
        ...

    def ask(self, shape: type[Answer], messages: list[dict[str, str]], effort: str = "medium",
            temperature: float = TEMPERATURE) -> Answer:  # fmt: skip
        return self.answers(shape, messages, effort, temperature, 1)[0]


@dataclass
class Usage:
    calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    seconds: float = 0.0

    @property
    def tokens(self) -> int:
        return self.tokens_in + self.tokens_out


def strict(schema: dict[str, Any]) -> dict[str, Any]:
    """Structured output needs every property listed as required and no others allowed."""
    if schema.get("type") == "object" and "properties" in schema:
        schema["required"] = list(schema["properties"])
        schema["additionalProperties"] = False
    schema.pop("default", None)
    for value in list(schema.values()):
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, dict):
                strict(item)
    return schema


def only_object(text: str) -> Any:
    """The one JSON object in an answer. Some services let a few words or a doubled brace slip in before it."""
    start = text.index("{")
    while text[start + 1 :].lstrip(' \t\r\n"').startswith("{"):  # no object begins with another one
        start = text.index("{", start + 1)
    found, end = json.JSONDecoder().raw_decode(text, start)
    if "{" in text[end:]:
        raise ValueError("more than one object")
    return found


class Model(Asks):
    def __init__(self, base_url: str, api_key: str, name: str):
        self.name = name
        self.usage = Usage()
        self._lock = threading.Lock()
        self._http = httpx.Client(base_url=base_url, headers={"api-key": api_key, "Authorization": f"Bearer {api_key}"},
                                  timeout=60)  # fmt: skip

    @classmethod
    def from_env(cls) -> "Model":
        try:
            return cls(os.environ["GHOSTAPI_LLM_BASE_URL"].rstrip("/") + "/", os.environ["GHOSTAPI_LLM_API_KEY"],
                       os.environ["GHOSTAPI_LLM_MODEL"])  # fmt: skip
        except KeyError as missing:
            raise ModelError(f"{missing.args[0]} is not set") from missing

    def copy(self) -> "Model":
        """The same connection with its own count of tokens."""
        other = object.__new__(Model)
        other.name, other._http, other.usage, other._lock = self.name, self._http, Usage(), threading.Lock()
        return other

    def answers(self, shape: type[Answer], messages: list[dict[str, str]], effort: str, temperature: float,
                count: int) -> list[Answer]:  # fmt: skip
        """Ask for answers of a given shape. Retries when the service is busy or no answer fits.

        Several answers to one question cost the question only once. A service that cannot do that is asked again.
        """
        body = {
            "model": self.name, "messages": messages, "reasoning_effort": effort,
            "max_completion_tokens": SHORT if effort == "low" else LONGEST,
            "temperature": temperature, "n": count,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": shape.__name__, "strict": True, "schema": strict(shape.model_json_schema())}},
        }  # fmt: skip
        reason, refusals, silent = "", 0, False
        for attempt in range(5):
            if reason:
                log.warning("asking for %s again: %s", shape.__name__, reason)
            started = time.monotonic()
            try:
                response = self._http.post("chat/completions", json=body)
            except httpx.HTTPError as error:
                reason, silent = f"no connection ({type(error).__name__})", True
                time.sleep(2**attempt)
                continue
            if response.status_code == 429 or response.status_code >= 500:
                reason, silent = f"service answered {response.status_code}", True
                time.sleep(min(30.0, float(response.headers.get("retry-after", 2**attempt))))
                continue
            if response.status_code == 400 and "content_filter" in response.text:
                if refusals:
                    raise Refused("The service refused this text twice")
                refusals += 1
                reason = "the service refused"
                continue
            if response.status_code == 400 and count > 1 and "'n'" in response.text:  # one answer at a time
                with ThreadPoolExecutor(count) as pool:
                    asked = [pool.submit(self.ask, shape, messages, effort, temperature) for _ in range(count)]
                return [one.result() for one in asked]
            if response.status_code in (401, 403):
                log.error("the service no longer takes the key: %s", response.text[:300])
                raise Silent
            if response.is_error:
                raise ModelError(f"service answered {response.status_code}: {response.text[:300]}")
            data = response.json()
            used = data.get("usage") or {}  # the service sometimes leaves parts of an answer out
            with self._lock:
                self.usage.calls += 1
                self.usage.tokens_in += used.get("prompt_tokens", 0)
                self.usage.tokens_out += used.get("completion_tokens", 0)
                self.usage.seconds += time.monotonic() - started
            fitting, reason, silent = [], "no answer", False
            for choice in data.get("choices") or []:
                try:
                    fitting.append(shape.model_validate(only_object(choice["message"]["content"])))
                except (ValidationError, ValueError, KeyError, TypeError, AttributeError) as error:
                    reason = f"answer did not fit: {str(error)[:200]}"
            if fitting:
                return fitting
        if silent:
            log.error("the service does not answer: %s", reason)
            raise Silent
        raise ModelError(reason)
