"""DQ9: the agent-side guard really blocks truth/ (a test that tries and must fail), and agent-side packages do not
import truth-side modules."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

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


def test_guard_blocks_link_and_rename_out_of_truth(tmp_path: Path) -> None:
    code = (
        "import os, sys; from harness.isolation.guard import install, TruthAccess; install()\n"
        "src = os.path.join('truth', 'manifest.json')\n"
        "for fn in (os.link, os.symlink, os.rename):\n"
        "    try:\n"
        "        fn(src, sys.argv[1]); print('LEAK', fn.__name__)\n"
        "    except TruthAccess:\n"
        "        pass\n"
    )
    r = subprocess.run([sys.executable, "-c", code, str(tmp_path / "x")], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    assert "LEAK" not in r.stdout


@pytest.mark.docker
def test_agent_role_setup_survives_parallel_servers() -> None:
    """Parallel context servers set up agent_ro at once; Postgres must not reject them (tuple concurrently updated)."""
    from concurrent.futures import ThreadPoolExecutor

    from harness.isolation.guard import ensure_agent_role
    from tools.config import load_config, warehouse_dsn

    dsn = warehouse_dsn(load_config())
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: ensure_agent_role(dsn), range(8)))
