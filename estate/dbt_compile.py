"""Compile the Estate's dbt project and return dbt's manifest. Neutral module: reads no truth, so both the
truth side (DQ8) and the agent side (C3 over the Estate) may import it."""

from __future__ import annotations

import json
import subprocess
from typing import Any

from tools.config import ROOT

DBT_DIR = ROOT / "estate" / "dbt"


def dbt_executable() -> str:
    exe = ROOT / ".venvs" / "dbt" / "Scripts" / "dbt.exe"
    return str(exe if exe.exists() else ROOT / ".venvs" / "dbt" / "bin" / "dbt")


def compile_dbt() -> dict[str, Any]:
    r = subprocess.run(
        [dbt_executable(), "compile", "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR), "--quiet"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    if r.returncode:
        raise RuntimeError(f"dbt compile failed: {(r.stdout + r.stderr)[-1500:]}")
    manifest: dict[str, Any] = json.loads((DBT_DIR / "target" / "manifest.json").read_text(encoding="utf-8"))
    return manifest
