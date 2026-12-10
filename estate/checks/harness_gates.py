"""DQ9 (truth isolation) and DQ10 (question bank) gate logic; wired into estate.checks.data_audit."""

from __future__ import annotations

import json
import random
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import psycopg

from harness.isolation.guard import agent_dsn, ensure_agent_role
from harness.questions import bank as qb
from tools.config import ROOT

AGENT_SIDE = ("agents", "context_mcp", "lakehouse", "lineage", "governance", "workflows")
FORBIDDEN_IMPORT = re.compile(r"^\s*(from|import)\s+(estate\.score|harness\.questions|estate\.checks)\b", re.M)
REVIEW = ROOT / "docs" / "annotation" / "QUESTION_REVIEW.jsonl"
REVIEW_SHARE = 0.10

PROBE = """
import sys
from harness.isolation.guard import install, TruthAccess
install()
fails = 0
for target in sys.argv[1:]:
    try:
        open(target).read()
    except TruthAccess:
        fails += 1
    except OSError:
        pass
print(fails)
"""


def dq9_problems(admin_dsn: str, lakehouse_root: Path | None = None) -> tuple[list[str], dict[str, Any]]:
    probs: list[str] = []
    m: dict[str, Any] = {}
    targets = [str(ROOT / "truth" / "manifest.json"), str(qb.BANK), str(ROOT / "truth" / ".." / "truth" / "x")]
    r = subprocess.run([sys.executable, "-c", PROBE, *targets], capture_output=True, text=True, cwd=ROOT)
    m["process_blocked"] = r.stdout.strip()
    if r.stdout.strip() != str(len(targets)):
        probs.append(
            f"agent-side process opened truth/ ({r.stdout.strip()} of {len(targets)} attempts blocked; {r.stderr[-200:]})"
        )
    ensure_agent_role(admin_dsn)
    with psycopg.connect(agent_dsn(admin_dsn), autocommit=True) as conn:
        m["agent_role_can_select"] = conn.execute("select count(*) from mart.monthly_kpis").fetchone() is not None
        for label, stmt in (
            ("pg_read_file", "select pg_read_file('/etc/hostname')"),
            ("create table", "create table mart.dq9_probe(x int)"),
            ("copy program", "copy mart.monthly_kpis to program 'true'"),
        ):
            try:
                conn.execute(stmt)
                probs.append(f"agent_ro could run {label}")
            except psycopg.Error:
                pass
        su = conn.execute("select rolsuper from pg_roles where rolname = current_user").fetchone()
        if su and su[0]:
            probs.append("agent_ro is a superuser")
    from lakehouse.store import Lakehouse

    lh = Lakehouse.open(lakehouse_root)
    refs = [str(r["source_ref"]) for t in ("edges", "entities") for r in lh.arrow(t).select(["source_ref"]).to_pylist()]
    leaked = [s for s in refs if "truth" in s.lower()]
    m["lakehouse_refs_checked"] = len(refs)
    if leaked:
        probs.append(f"{len(leaked)} lakehouse facts cite truth/ (e.g. {leaked[0]})")
    for pkg in AGENT_SIDE:
        for f in sorted((ROOT / pkg).rglob("*.py")):
            if FORBIDDEN_IMPORT.search(f.read_text(encoding="utf-8")):
                probs.append(f"{f.relative_to(ROOT).as_posix()} imports a truth-side module")
    return probs, m


def review_sample(qs: list[qb.Question]) -> list[str]:
    n = max(1, round(REVIEW_SHARE * len(qs)))
    return sorted(random.Random(qb.SEED).sample([q.id for q in qs], n))


def dq10_problems(
    manifest_path: Path = qb.MANIFEST, bank_path: Path = qb.BANK, review: Path = REVIEW
) -> tuple[list[str], dict[str, Any]]:
    probs: list[str] = []
    if not bank_path.exists():
        return ["no question bank: run python -m harness.questions.bank build"], {}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    qs = qb.load(bank_path)
    m: dict[str, Any] = {"questions": len(qs), "bank_sha256": qb.bank_sha256(qs)}
    if qb.bank_sha256(qb.generate(manifest)) != m["bank_sha256"]:
        probs.append("stored bank differs from a fresh generation (stale or nondeterministic; rebuild)")
    for q in qs:
        if q.category not in qb.CHECKERS:
            probs.append(f"{q.id}: no checker for {q.category}")
            continue
        want = qb.answer(q, manifest)
        if isinstance(want, list) and not want:
            probs.append(f"{q.id}: checker gives an empty answer")
        if not qb.grade(q, {"answer": want}, manifest)["correct"]:
            probs.append(f"{q.id}: checker does not accept its own truth answer")
    for key in ("id", "prompt"):
        vals = [getattr(q, key) for q in qs]
        if len(set(vals)) != len(vals):
            probs.append(f"duplicate question {key}s")
    sample = review_sample(qs)
    rows = {}
    if review.exists():
        rows = {r["id"]: r for r in map(json.loads, review.read_text(encoding="utf-8").splitlines()) if r}
    done = [i for i in sample if rows.get(i, {}).get("reviewed_by") and rows[i].get("verdict") in ("ok", "fixed")]
    m["review_sample"], m["reviewed"] = len(sample), len(done)
    if len(done) < len(sample):
        probs.append(f"human review: {len(done)} of {len(sample)} sampled questions reviewed ({review.name}; pending human)")
    bad = [i for i in sample if rows.get(i, {}).get("verdict") == "wrong"]
    if bad:
        probs.append(f"reviewers marked {len(bad)} sampled questions wrong: {bad}")
    return probs, m


def write_review_file(review: Path = REVIEW) -> int:
    """Create the review sheet (ids and prompts only; answers via `python -m harness.questions.bank show ID`)."""
    qs = {q.id: q for q in qb.load()}
    existing = {}
    if review.exists():
        existing = {r["id"]: r for r in map(json.loads, review.read_text(encoding="utf-8").splitlines()) if r}
    rows = [
        existing.get(
            i,
            {"id": i, "category": qs[i].category, "prompt": qs[i].prompt, "reviewed_by": None, "verdict": None, "note": ""},
        )
        for i in review_sample(list(qs.values()))
    ]
    review.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return len(rows)


if __name__ == "__main__":
    print(write_review_file(), "questions in", REVIEW.relative_to(ROOT))
