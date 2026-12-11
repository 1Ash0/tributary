"""C7 policy decision point: attribute-based access control (gate G24).

    decide(subject, action, resource_tags, policy) -> Decision(allow, rule_ids, reason)

Subject = attributes of the calling agent (id, role, clearances). Resource = a column or dataset with its tags.
Rules are evaluated in order; the first matching `deny` wins over any `allow`; with no matching allow the default
is deny. Every decision is logged by the caller (context_mcp) to the access_log table.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

POLICY = Path(__file__).with_name("policies.yaml")
WHEN_KEYS = frozenset({"actions", "roles", "tag_prefix", "untagged", "missing_clearance"})


@dataclass(frozen=True)
class Subject:
    id: str
    role: str
    clearances: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class Decision:
    allow: bool
    rule_ids: tuple[str, ...]
    reason: str


def load_policy(path: Path = POLICY) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = yaml.safe_load(path.read_text(encoding="utf-8"))["rules"]
    ids = [r["id"] for r in rules]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate rule ids")
    for r in rules:
        if r["effect"] not in ("allow", "deny"):
            raise ValueError(f"rule {r['id']}: effect must be allow or deny")
        # An unknown condition key would be ignored by matches(), silently widening the rule to every request.
        unknown = set(r.get("when", {})) - WHEN_KEYS
        if unknown:
            raise ValueError(f"rule {r['id']}: unknown condition(s) {sorted(unknown)}")
        extra = set(r) - {"id", "effect", "when", "description"}
        if extra:
            raise ValueError(f"rule {r['id']}: unknown field(s) {sorted(extra)}")
    return rules


def matches(rule: dict[str, Any], s: Subject, action: str, tags: frozenset[str]) -> bool:
    w = rule.get("when", {})
    if "actions" in w and action not in w["actions"]:
        return False
    if "roles" in w and s.role not in w["roles"]:
        return False
    if "tag_prefix" in w and not any(t.startswith(w["tag_prefix"]) for t in tags):
        return False
    if "untagged" in w and w["untagged"] != (not tags):
        return False
    need = w.get("missing_clearance")
    return need is None or need not in s.clearances


def decide(s: Subject, action: str, tags: frozenset[str], rules: list[dict[str, Any]]) -> Decision:
    hits = [r for r in rules if matches(r, s, action, tags)]
    denies = [r["id"] for r in hits if r["effect"] == "deny"]
    if denies:
        return Decision(False, tuple(denies), "denied by rule")
    allows = [r["id"] for r in hits if r["effect"] == "allow"]
    if allows:
        return Decision(True, tuple(allows), "allowed by rule")
    return Decision(False, (), "no rule allows (default deny)")
