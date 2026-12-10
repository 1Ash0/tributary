"""One LLM provider interface (ADR-015): Groq's free tier online, a deterministic stub offline.

    provider = from_env()            # GroqProvider if GROQ_API_KEY is set, else refuses (no silent fallback)
    reply = provider.complete_json(system, user, schema)   # dict valid against `schema`, plus Reply metadata

Rules: the key comes only from the GROQ_API_KEY environment variable or a gitignored .env (rule 7); it is never
logged or written into results. Only synthetic or public material may be sent (ADR-010 point 5). Every reply
carries provider, model, prompt hash and request id so results can name exactly what produced them.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
import jsonschema

from tools.config import ROOT

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-20b"


@dataclass(frozen=True)
class Reply:
    data: dict[str, Any]
    provider: str
    model: str
    prompt_sha256: str
    request_id: str | None


class Provider(Protocol):
    name: str
    model: str

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> Reply: ...


def prompt_hash(system: str, user: str, schema: dict[str, Any]) -> str:
    blob = json.dumps({"system": system, "user": user, "schema": schema}, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class ProviderError(RuntimeError):
    pass


@dataclass
class StubProvider:
    """Offline backend: `respond(system, user, schema) -> dict`. Output is still schema-validated."""

    respond: Callable[[str, str, dict[str, Any]], dict[str, Any]]
    name: str = "stub"
    model: str = "stub"

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> Reply:
        data = self.respond(system, user, schema)
        jsonschema.validate(data, schema)
        return Reply(data, self.name, self.model, prompt_hash(system, user, schema), None)


@dataclass
class GroqProvider:
    api_key: str = field(repr=False)
    model: str = DEFAULT_MODEL
    name: str = "groq"
    min_interval_s: float = 2.1  # stays under 30 requests/min
    timeout_s: float = 60.0
    _last: float = 0.0

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> Reply:
        instructions = f"{system}\n\nReply with one JSON object only, valid against this JSON Schema:\n{json.dumps(schema)}"
        body = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": user}],
        }
        last_err = ""
        for attempt in range(4):
            wait = self.min_interval_s - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            r = httpx.post(GROQ_URL, json=body, timeout=self.timeout_s, headers={"Authorization": f"Bearer {self.api_key}"})
            if r.status_code == 429 or r.status_code >= 500:
                last_err = f"HTTP {r.status_code}"
                time.sleep(float(r.headers.get("retry-after", 2 ** (attempt + 1))))
                continue
            if r.status_code != 200:
                raise ProviderError(f"groq HTTP {r.status_code}: {r.text[:200]}")
            payload = r.json()
            try:
                data = json.loads(payload["choices"][0]["message"]["content"])
                jsonschema.validate(data, schema)
            except (ValueError, KeyError, jsonschema.ValidationError) as exc:
                last_err = f"invalid JSON reply: {exc}"[:200]
                continue
            return Reply(data, self.name, self.model, prompt_hash(system, user, schema), payload.get("id"))
        raise ProviderError(f"groq gave no valid reply after retries ({last_err})")


def chat_tools(p: GroqProvider, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
    """One chat turn with OpenAI-style tool definitions; returns the assistant message (may hold tool_calls)
    plus `_request_id` and `_usage`. Same spacing and retry rules as complete_json."""
    body: dict[str, Any] = {"model": p.model, "temperature": 0, "messages": messages}
    if tools:  # an empty list means a no-context arm: the model answers from the question alone
        body |= {"tools": tools, "tool_choice": "auto"}
    last = ""
    for attempt in range(4):
        wait = p.min_interval_s - (time.monotonic() - p._last)
        if wait > 0:
            time.sleep(wait)
        p._last = time.monotonic()
        r = httpx.post(GROQ_URL, json=body, timeout=p.timeout_s, headers={"Authorization": f"Bearer {p.api_key}"})
        if r.status_code == 429 or r.status_code >= 500:
            last = f"HTTP {r.status_code}"
            time.sleep(float(r.headers.get("retry-after", 2 ** (attempt + 1))))
            continue
        if r.status_code != 200:
            raise ProviderError(f"groq HTTP {r.status_code}: {r.text[:200]}")
        payload = r.json()
        msg: dict[str, Any] = payload["choices"][0]["message"]
        return msg | {"_request_id": payload.get("id"), "_usage": payload.get("usage", {})}
    raise ProviderError(f"groq gave no reply after retries ({last})")


def read_key() -> str | None:
    if os.environ.get("GROQ_API_KEY"):
        return os.environ["GROQ_API_KEY"]
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "GROQ_API_KEY" and v.strip():
                return v.strip().strip('"').strip("'")
    return None


def from_env(model: str | None = None) -> GroqProvider:
    key = read_key()
    if not key:
        raise ProviderError("GROQ_API_KEY is not set (environment or gitignored .env); no live LLM runs without it")
    return GroqProvider(key, model or os.environ.get("TRIBUTARY_GROQ_MODEL", DEFAULT_MODEL))
