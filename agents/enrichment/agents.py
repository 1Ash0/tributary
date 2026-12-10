"""C6 enrichment agents: PII classifier, description writer, glossary linker.

Inputs come only from the lakehouse (crawled columns) and the warehouse (a few sample values); never truth/
(rule 6). Each suggestion is an `observations` row with provenance `agent-suggested` and a body that records
provider, model, prompt hash and request id. Human review (agents/review.py) is the only path to
`human-approved`.

Sample values: at most 5 distinct non-null values per column, cut to 60 characters. Withheld entirely for the
Olist review tables (real customer text; ADR-010 point 5), so those columns are judged on name and type alone.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg import sql

from agents.llm import Provider, Reply, StubProvider
from lakehouse.store import Lakehouse, stable_id

PII_KINDS = ["none", "person_name", "email", "phone", "postal_address", "free_text", "national_id", "other"]
WITHHELD_TABLES = ("raw.order_reviews", "stg.reviews")
SAMPLES, CUT = 5, 60

PII_SCHEMA = {
    "type": "object",
    "required": ["is_pii", "kind", "confidence"],
    "additionalProperties": False,
    "properties": {
        "is_pii": {"type": "boolean"},
        "kind": {"enum": PII_KINDS},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    },
}
DESC_SCHEMA = {
    "type": "object",
    "required": ["description", "confidence"],
    "additionalProperties": False,
    "properties": {
        "description": {"type": "string", "minLength": 1, "maxLength": 300},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    },
}


def link_schema(candidates: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "required": ["links"],
        "additionalProperties": False,
        "properties": {
            "links": {
                "type": "array",
                "maxItems": 25,
                "items": {
                    "type": "object",
                    "required": ["column", "confidence"],
                    "additionalProperties": False,
                    "properties": {
                        "column": {"enum": candidates},
                        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                    },
                },
            }
        },
    }


@dataclass(frozen=True)
class Column:
    id: str  # schema.table.column
    type: str
    samples: tuple[str, ...]

    @property
    def table(self) -> str:
        return self.id.rsplit(".", 1)[0]

    @property
    def name(self) -> str:
        return self.id.rsplit(".", 1)[1]


def columns_from_lakehouse(lh: Lakehouse, as_of: datetime | None = None) -> list[tuple[str, str]]:
    out = []
    for e in lh.current_entities(as_of):
        if e["kind"] == "column" and e["provenance"] == "crawled":
            out.append((e["qualified_name"], json.loads(e["attrs_json"]).get("type", "")))
    return sorted(out)


def with_samples(dsn: str, cols: Iterable[tuple[str, str]]) -> list[Column]:
    out = []
    with psycopg.connect(dsn) as conn:
        for cid, ctype in cols:
            schema, table, col = cid.split(".")
            if f"{schema}.{table}" in WITHHELD_TABLES:
                out.append(Column(cid, ctype, ()))
                continue
            q = sql.SQL("select distinct {c}::text from {s}.{t} where {c} is not null order by 1 limit %s").format(
                c=sql.Identifier(col), s=sql.Identifier(schema), t=sql.Identifier(table)
            )
            vals = tuple(str(v[0])[:CUT] for v in conn.execute(q, (SAMPLES,)).fetchall())
            out.append(Column(cid, ctype, vals))
    return out


def describe(c: Column) -> str:
    s = ", ".join(repr(v) for v in c.samples) if c.samples else "(withheld or empty)"
    return f"Column: {c.id}\nTable: {c.table}\nType: {c.type}\nSample values: {s}"


# --------------------------------------------------------------------------- agents


PII_SYSTEM = (
    "You classify database columns for personal data (PII) in an e-commerce warehouse. A column is PII if its "
    "values identify or contact a natural person, or are free text written by a person that may contain such "
    "details. Opaque surrogate ids, hashes, dates, amounts, cities and states alone are not PII. Give your "
    "confidence as the probability that is_pii is correct."
)
DESC_SYSTEM = (
    "You write one-sentence descriptions of database columns for a data catalog, from the column name, table, "
    "type and sample values. Say what a value means, not how it is stored. Do not invent business rules."
)
LINK_SYSTEM = (
    "You link business glossary terms to the warehouse columns that carry that concept. Only link a column if "
    "its values are that concept or are directly computed to measure it. Return an empty list if none fit."
)


def classify_pii(p: Provider, c: Column) -> Reply:
    return p.complete_json(PII_SYSTEM, describe(c), PII_SCHEMA)


def write_description(p: Provider, c: Column) -> Reply:
    return p.complete_json(DESC_SYSTEM, describe(c), DESC_SCHEMA)


def link_term(p: Provider, term: str, definition: str, candidates: list[str]) -> Reply:
    user = f"Term: {term}\nDefinition: {definition}\nCandidate columns:\n" + "\n".join(candidates)
    return p.complete_json(LINK_SYSTEM, user, link_schema(candidates))


# --------------------------------------------------------------------------- rule baseline (non-LLM arm)

RULES = [
    (re.compile(r"e-?mail"), "email"),
    (re.compile(r"phone|mobile"), "phone"),
    (re.compile(r"(^|_)(full_?name|first_name|last_name|contact_name)($|_)"), "person_name"),
    (re.compile(r"street|address"), "postal_address"),
    (re.compile(r"comment|message|free_?text"), "free_text"),
    (re.compile(r"cpf|ssn|passport"), "national_id"),
]


def rule_pii(_: str, user: str, __: dict[str, Any]) -> dict[str, Any]:
    name = user.split("\n", 1)[0].removeprefix("Column: ").rsplit(".", 1)[-1].lower()
    for rx, kind in RULES:
        if rx.search(name):
            return {"is_pii": True, "kind": kind, "confidence": 0.9}
    return {"is_pii": False, "kind": "none", "confidence": 0.8}


RULE_BASELINE = StubProvider(rule_pii, name="rules", model="name-regex-v1")


# --------------------------------------------------------------------------- persistence


def observation(agent: str, entity: str, kind: str, reply: Reply, value: dict[str, Any], ts: datetime) -> dict[str, Any]:
    body = {
        "value": value,
        "provider": reply.provider,
        "model": reply.model,
        "prompt_sha256": reply.prompt_sha256,
        "request_id": reply.request_id,
        "status": "suggested",
    }
    return {
        "obs_id": stable_id(agent, entity, kind, reply.prompt_sha256, ts.isoformat()),
        "agent_id": agent,
        "entity_id": entity,
        "kind": kind,
        "body_json": json.dumps(body, sort_keys=True),
        "confidence": float(value.get("confidence", 0.0)),
        "recorded_at": ts,
        "provenance": "agent-suggested",
    }


def run_pii(p: Provider, cols: list[Column], ts: datetime | None = None) -> list[dict[str, Any]]:
    ts = ts or datetime.now(UTC)
    return [
        observation(f"pii-classifier/{p.name}", c.id, "pii_classification", r, r.data, ts)
        for c in cols
        for r in [classify_pii(p, c)]
    ]


def run_descriptions(p: Provider, cols: list[Column], ts: datetime | None = None) -> list[dict[str, Any]]:
    ts = ts or datetime.now(UTC)
    return [
        observation(f"description-writer/{p.name}", c.id, "description", r, r.data, ts)
        for c in cols
        for r in [write_description(p, c)]
    ]


def run_links(
    p: Provider, terms: list[tuple[str, str]], candidates: list[str], ts: datetime | None = None
) -> list[dict[str, Any]]:
    ts = ts or datetime.now(UTC)
    out = []
    for term, definition in terms:
        r = link_term(p, term, definition, candidates)
        for link in r.data["links"]:
            out.append(
                observation(f"glossary-linker/{p.name}", link["column"], "glossary_link", r, {"term": term} | link, ts)
            )
    return out
