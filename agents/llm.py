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
import threading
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
    # Agent turns (chat_tools) only. gpt-oss defaults to ~2k hidden reasoning tokens per turn, which with the
    # free tier's 8k tokens/minute allows ~3 turns a minute per key; "low" uses ~100 and still answers in JSON.
    reasoning_effort: str = "low"
    max_completion_tokens: int = 2048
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
        for attempt in range(RETRIES):
            r, err = _post(self, body, attempt)
            if r is None:
                last_err = err
                continue
            payload = r.json()
            try:
                data = json.loads(payload["choices"][0]["message"]["content"])
                jsonschema.validate(data, schema)
            except (ValueError, KeyError, jsonschema.ValidationError) as exc:
                last_err = f"invalid JSON reply: {exc}"[:200]
                continue
            return Reply(data, self.name, self.model, prompt_hash(system, user, schema), payload.get("id"))
        raise ProviderError(f"groq gave no valid reply after retries ({last_err})")


RETRIES = 4
RATE_WAIT_MAX_S = 900.0  # per-minute limits: keep waiting this long before giving up on one request
NET_WAIT_MAX_S = 900.0
HARD_LIMIT_SLACK_S = (
    30.0  # wall-clock limit per request = timeout_s + this  # total wait for connection drops in one attempt
)


def _http_post(p: GroqProvider, body: dict[str, Any]) -> httpx.Response:
    """httpx.post under a hard wall-clock limit. httpx's own timeout does not cover the DNS lookup, which can
    hang indefinitely on a flaky network; a stuck call is abandoned (daemon thread) and raised as a timeout."""
    box: dict[str, Any] = {}

    def go() -> None:
        try:
            box["r"] = httpx.post(GROQ_URL, json=body, timeout=p.timeout_s, headers={"Authorization": f"Bearer {p.api_key}"})
        except BaseException as exc:  # handed to the caller's thread
            box["e"] = exc

    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(p.timeout_s + HARD_LIMIT_SLACK_S)
    if t.is_alive():
        raise httpx.ConnectTimeout(f"no response within {p.timeout_s + HARD_LIMIT_SLACK_S:.0f}s (hung request abandoned)")
    if "e" in box:
        raise box["e"]
    r: httpx.Response = box["r"]
    return r


def _retry_wait(r: httpx.Response | None, attempt: int) -> float:
    """Seconds to wait: the server's numeric retry-after if given (capped at 60), else exponential backoff."""
    try:
        return min(60.0, float(r.headers["retry-after"])) if r is not None else float(2 ** (attempt + 1))
    except (KeyError, ValueError):
        return float(2 ** (attempt + 1))


def _post(p: GroqProvider, body: dict[str, Any], attempt: int) -> tuple[httpx.Response | None, str]:
    """One spaced request. Returns (response, "") on HTTP 200, (None, reason) on a retryable failure (network,
    429, 5xx; the wait is already done). Raises ProviderError on any other status."""
    wait = p.min_interval_s - (time.monotonic() - p._last)
    if wait > 0:
        time.sleep(wait)
    p._last = time.monotonic()
    # Connection drops (flaky network) are waited out without spending an attempt, up to NET_WAIT_MAX_S,
    # so a short outage slows an arm down instead of pausing the whole run.
    waited_net = 0.0
    while True:
        try:
            r = _http_post(p, body)
            break
        except httpx.TransportError as exc:
            if waited_net >= NET_WAIT_MAX_S:
                return None, f"network: {type(exc).__name__} for {waited_net:.0f}s"
            pause = min(30.0, float(2 ** min(attempt + 1 + int(waited_net // 30), 5)))
            time.sleep(pause)
            waited_net += pause
            p._last = time.monotonic()
    if r.status_code == 429:
        if r.headers.get("x-ratelimit-remaining-requests") == "0":
            raise ProviderError("groq daily request quota exhausted for this key")
        # A per-minute token or request cap resets within seconds: wait it out without spending an attempt,
        # up to RATE_WAIT_MAX_S in total, so parallel arms sharing a key slow down instead of failing.
        waited = 0.0
        while r.status_code == 429 and waited < RATE_WAIT_MAX_S:
            if r.headers.get("x-ratelimit-remaining-requests") == "0":
                raise ProviderError("groq daily request quota exhausted for this key")
            pause = _retry_wait(r, attempt)
            time.sleep(pause)
            waited += pause
            p._last = time.monotonic()
            try:
                r = _http_post(p, body)
            except httpx.TransportError as exc:
                return None, f"network: {type(exc).__name__}"
        if r.status_code == 429:
            return None, f"HTTP 429 after {waited:.0f}s of rate-limit waits"
    if r.status_code >= 500:
        time.sleep(_retry_wait(r, attempt))
        return None, f"HTTP {r.status_code}"
    if r.status_code != 200:
        if r.status_code == 400 and '"tool_use_failed"' in r.text:
            return r, ""  # the model produced an invalid tool call: the caller records it as a failed answer
        raise ProviderError(f"groq HTTP {r.status_code}: {r.text[:200]}")
    return r, ""


def chat_tools(p: GroqProvider, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
    """One chat turn with OpenAI-style tool definitions; returns the assistant message (may hold tool_calls)
    plus `_request_id` and `_usage`. Same spacing and retry rules as complete_json."""
    body: dict[str, Any] = {
        "model": p.model,
        "temperature": 0,
        "messages": messages,
        "max_completion_tokens": p.max_completion_tokens,
    }
    if p.model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = p.reasoning_effort
    if tools:  # an empty list means a no-context arm: the model answers from the question alone
        body |= {"tools": tools, "tool_choice": "auto"}
    last = ""
    for attempt in range(RETRIES):
        r, err = _post(p, body, attempt)
        if r is None:
            last = err
            continue
        payload = r.json()
        if r.status_code == 400:
            return {"_model_error": "tool_use_failed: " + str(payload.get("error", {}).get("message", ""))[:200]}
        msg: dict[str, Any] = payload["choices"][0]["message"]
        return msg | {"_request_id": payload.get("id"), "_usage": payload.get("usage", {})}
    raise ProviderError(f"groq gave no reply after retries ({last})")


# Default key names, in order. GROQ_KEY_NAME selects one named key instead (e.g. GROQ_API_KEY_2), so a runner
# can give each process its own free-tier account; every such key must be free tier (rule 7, owner-confirmed).
KEY_NAMES = ("GROQ_API_KEY", "GROQ_API_KEY_1")


def read_key() -> str | None:
    names = (os.environ["GROQ_KEY_NAME"],) if os.environ.get("GROQ_KEY_NAME") else KEY_NAMES
    for name in names:
        if os.environ.get(name):
            return os.environ[name]
    env = ROOT / ".env"
    if env.exists():
        found = {}
        for line in env.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() in names and v.strip():
                found[k.strip()] = v.strip().strip('"').strip("'")
        for name in names:
            if name in found:
                return found[name]
    return None


def from_env(model: str | None = None) -> GroqProvider:
    key = read_key()
    if not key:
        raise ProviderError("GROQ_API_KEY is not set (environment or gitignored .env); no live LLM runs without it")
    return GroqProvider(key, model or os.environ.get("TRIBUTARY_GROQ_MODEL", DEFAULT_MODEL))
