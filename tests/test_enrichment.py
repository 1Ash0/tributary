from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import jsonschema
import pytest

from agents import review
from agents.enrichment import agents as ag
from agents.llm import ProviderError, StubProvider, from_env
from lakehouse.store import Lakehouse

T = datetime(2026, 12, 11, tzinfo=UTC)
COLS = [ag.Column("pii.c.email", "text", ("a@example.org",)), ag.Column("mart.f.gmv", "numeric", ("1.5",))]


def test_rule_baseline() -> None:
    rows = ag.run_pii(ag.RULE_BASELINE, COLS, T)
    vals = {r["entity_id"]: json.loads(r["body_json"])["value"] for r in rows}
    assert vals["pii.c.email"]["kind"] == "email" and not vals["mart.f.gmv"]["is_pii"]
    assert {r["provenance"] for r in rows} == {"agent-suggested"}
    assert json.loads(rows[0]["body_json"])["model"] == "name-regex-v1"


def test_stub_output_is_schema_checked() -> None:
    bad = StubProvider(lambda *_: {"is_pii": "yes"})
    with pytest.raises(jsonschema.ValidationError):
        ag.classify_pii(bad, COLS[0])


def test_link_schema_restricts_to_candidates() -> None:
    p = StubProvider(lambda *_: {"links": [{"column": "x.y.z", "confidence": 0.5}]})
    with pytest.raises(jsonschema.ValidationError):
        ag.link_term(p, "GMV", "d", ["mart.f.gmv"])
    ok = StubProvider(lambda *_: {"links": [{"column": "mart.f.gmv", "confidence": 0.7}]})
    rows = ag.run_links(ok, [("GMV", "d")], ["mart.f.gmv"], T)
    assert rows[0]["entity_id"] == "mart.f.gmv" and json.loads(rows[0]["body_json"])["value"]["term"] == "GMV"


def test_withheld_tables_send_no_samples() -> None:
    c = ag.Column("raw.order_reviews.review_comment_message", "text", ())
    assert "(withheld or empty)" in ag.describe(c)


def test_no_key_refuses(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr("agents.llm.ROOT", tmp_path)
    with pytest.raises(ProviderError):
        from_env()


def test_review_appends_human_decision(tmp_path: Path) -> None:
    lh = Lakehouse.open(tmp_path / "lh")
    lh.append("observations", ag.run_pii(ag.RULE_BASELINE, COLS, T))
    first = review.pending(lh)[0]["obs_id"]
    with pytest.raises(ValueError):
        review.decide(lh, first, "approve", " ")
    row = review.decide(lh, first, "reject", "asmit", "not pii")
    assert row["provenance"] == "human-approved" and json.loads(row["body_json"])["status"] == "rejected"
    assert len(review.pending(lh)) == 1 and len(lh.arrow("observations")) == 3


def test_groq_retries_network_errors_and_odd_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from agents import llm

    calls = {"n": 0}

    def fake_post(*a: object, **k: object) -> httpx.Response:
        calls["n"] += 1
        req = httpx.Request("POST", llm.GROQ_URL)
        if calls["n"] == 1:
            raise httpx.ConnectTimeout("slow", request=req)
        if calls["n"] == 2:
            return httpx.Response(429, headers={"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}, request=req)
        return httpx.Response(200, json={"id": "r1", "choices": [{"message": {"content": "{}"}}]}, request=req)

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr("agents.llm.time.sleep", lambda s: None)
    p = llm.GroqProvider(api_key="test", model="m")
    msg = llm.chat_tools(p, [{"role": "user", "content": "hi"}], [])
    assert calls["n"] == 3 and msg["_request_id"] == "r1"


def test_groq_daily_quota_stops_at_once_but_minute_cap_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from agents import llm

    req = httpx.Request("POST", llm.GROQ_URL)
    calls = {"n": 0}

    def minute_cap_then_ok(*a: object, **k: object) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] <= 6:  # more 429s than RETRIES: must not be spent as attempts
            return httpx.Response(429, headers={"retry-after": "3", "x-ratelimit-remaining-requests": "500"}, request=req)
        return httpx.Response(200, json={"id": "r", "choices": [{"message": {"content": "{}"}}]}, request=req)

    monkeypatch.setattr(httpx, "post", minute_cap_then_ok)
    monkeypatch.setattr("agents.llm.time.sleep", lambda s: None)
    p = llm.GroqProvider(api_key="test", model="m")
    assert llm.chat_tools(p, [{"role": "user", "content": "hi"}], [])["_request_id"] == "r"

    def daily_out(*a: object, **k: object) -> httpx.Response:
        return httpx.Response(429, headers={"x-ratelimit-remaining-requests": "0"}, request=req)

    monkeypatch.setattr(httpx, "post", daily_out)
    with pytest.raises(llm.ProviderError, match="daily"):
        llm.chat_tools(p, [{"role": "user", "content": "hi"}], [])


def test_invalid_tool_call_is_a_model_failure_not_an_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from agents import llm

    req = httpx.Request("POST", llm.GROQ_URL)
    body = {"error": {"message": "Tool choice is none, but model called a tool", "code": "tool_use_failed"}}
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(400, json=body, request=req))
    msg = llm.chat_tools(llm.GroqProvider(api_key="t", model="m"), [{"role": "user", "content": "q"}], [])
    assert msg["_model_error"].startswith("tool_use_failed")


def test_connection_drops_are_waited_out(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from agents import llm

    req = httpx.Request("POST", llm.GROQ_URL)
    calls = {"n": 0}

    def post(*a: object, **k: object) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 4:
            raise httpx.ConnectError("down", request=req)
        return httpx.Response(200, json={"id": "r", "choices": [{"message": {"content": "{}"}}]}, request=req)

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr("agents.llm.time.sleep", lambda s: None)
    msg = llm.chat_tools(llm.GroqProvider(api_key="t", model="m"), [{"role": "user", "content": "q"}], [])
    assert msg["content"] == "{}" and calls["n"] == 4


def test_a_hung_request_is_abandoned_and_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    import httpx

    from agents import llm

    req = httpx.Request("POST", llm.GROQ_URL)
    calls = {"n": 0}
    never = threading.Event()

    def post(*a: object, **k: object) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            never.wait(5)  # hangs past the hard limit, like a stuck DNS lookup
        return httpx.Response(200, json={"id": "r", "choices": [{"message": {"content": "{}"}}]}, request=req)

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr("agents.llm.time.sleep", lambda s: None)
    monkeypatch.setattr(llm, "HARD_LIMIT_SLACK_S", 0.0)
    p = llm.GroqProvider(api_key="t", model="m", timeout_s=0.2)
    msg = llm.chat_tools(p, [{"role": "user", "content": "q"}], [])
    never.set()
    assert msg["content"] == "{}" and calls["n"] == 2


def test_agent_turns_use_low_reasoning_effort(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from agents import llm

    req = httpx.Request("POST", llm.GROQ_URL)
    seen: dict[str, object] = {}

    def post(*a: object, **k: object) -> httpx.Response:
        seen.update(dict(k["json"]))  # type: ignore[call-overload]
        return httpx.Response(200, json={"id": "r", "choices": [{"message": {"content": "{}"}}]}, request=req)

    monkeypatch.setattr(httpx, "post", post)
    llm.chat_tools(llm.GroqProvider(api_key="t", model="openai/gpt-oss-20b"), [{"role": "user", "content": "q"}], [])
    assert seen["reasoning_effort"] == "low" and seen["max_completion_tokens"] == 2048
