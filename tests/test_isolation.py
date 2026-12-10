"""DQ9: the agent-side guard really blocks truth/ (a test that tries and must fail), and agent-side packages do not
import truth-side modules."""

from __future__ import annotations

import subprocess
import sys

from estate.checks.harness_gates import AGENT_SIDE, FORBIDDEN_IMPORT, PROBE
from harness.isolation.guard import agent_dsn
from tools.config import ROOT


def test_guard_blocks_truth_in_a_fresh_process() -> None:
    targets = [
        str(ROOT / "truth" / "manifest.json"),
        str(ROOT / "truth" / "questions" / "bank.jsonl"),
        str(ROOT / "docs" / ".." / "truth" / "anything"),
    ]
    r = subprocess.run([sys.executable, "-c", PROBE, *targets], capture_output=True, text=True, cwd=ROOT)
    assert r.stdout.strip() == "3", r.stderr


def test_guard_leaves_other_files_alone() -> None:
    code = "from harness.isolation.guard import install; install(); print(len(open('pyproject.toml').read()) > 0)"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT)
    assert r.stdout.strip() == "True", r.stderr


def test_agent_side_imports() -> None:
    offenders = [
        f.relative_to(ROOT).as_posix()
        for pkg in AGENT_SIDE
        for f in (ROOT / pkg).rglob("*.py")
        if FORBIDDEN_IMPORT.search(f.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_agent_dsn_swaps_user() -> None:
    assert agent_dsn("host=h port=1 dbname=estate user=estate") == "host=h port=1 dbname=estate user=agent_ro"
