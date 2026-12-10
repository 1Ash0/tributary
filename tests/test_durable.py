"""C5 crash-resume: a process killed mid-workflow resumes without re-running completed steps."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from workflows.durable import StepFailed, Workflow

SCRIPT = textwrap.dedent(
    """
    import os, sys
    from pathlib import Path
    from workflows.durable import Workflow
    log = Path(sys.argv[1]); journal = Path(sys.argv[2]); crash = sys.argv[3] == "crash"
    def step(name, die=False):
        def fn(prev):
            with log.open("a") as f: f.write(name + "\\n")
            if die and crash: os._exit(9)   # hard kill: no cleanup, no journal write
            return {"name": name, "seen": sorted(prev)}
        return fn
    wf = Workflow("t", [("a", step("a")), ("b", step("b", die=True)), ("c", step("c"))], journal=journal)
    print(wf.run("run1"))
    """
)


def run(tmp: Path, mode: str) -> subprocess.CompletedProcess[str]:
    script = tmp / "wf.py"
    script.write_text(SCRIPT, encoding="utf-8")
    root = Path(__file__).resolve().parents[1]
    return subprocess.run(
        [sys.executable, str(script), str(tmp / "log"), str(tmp / "j.db"), mode],
        capture_output=True,
        text=True,
        cwd=root,
        env={"PYTHONPATH": str(root), "SYSTEMROOT": "C:\\Windows"},
    )


def test_crash_then_resume(tmp_path: Path) -> None:
    first = run(tmp_path, "crash")
    assert first.returncode == 9
    assert (tmp_path / "log").read_text().split() == ["a", "b"]
    second = run(tmp_path, "ok")
    assert second.returncode == 0, second.stderr
    # a is not re-run; b (crashed before journalling) is re-run, so steps must be idempotent; c runs once
    assert (tmp_path / "log").read_text().split() == ["a", "b", "b", "c"]
    assert "'seen': ['a', 'b']" in second.stdout


def test_retries_then_surfaces(tmp_path: Path) -> None:
    calls: list[int] = []

    def flaky(_: dict[str, object]) -> int:
        calls.append(1)
        if len(calls) < 3:
            raise OSError("transient")
        return len(calls)

    wf = Workflow("r", [("f", flaky)], retries=3, journal=tmp_path / "j.db", sleep=lambda _: None)
    assert wf.run("x") == {"f": 3}
    assert wf.status("x") == [("f", "done", 3, None)]
    wf2 = Workflow("r", [("g", lambda _: 1 / 0)], retries=2, journal=tmp_path / "j.db", sleep=lambda _: None)
    with pytest.raises(StepFailed):
        wf2.run("y")
    assert wf2.status("y")[0][1] == "failed"


def test_result_must_be_json(tmp_path: Path) -> None:
    wf = Workflow("j", [("s", lambda _: object())], retries=1, journal=tmp_path / "j.db")
    with pytest.raises(StepFailed):
        wf.run("z")
