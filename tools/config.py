"""Read `tributary.toml`, the one configuration file (ARCHITECTURE.md §5). No defaults live in code."""

from __future__ import annotations

import os
import subprocess
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
Config = dict[str, Any]


def load_config(path: Path | None = None) -> Config:
    return tomllib.loads((path or ROOT / "tributary.toml").read_text(encoding="utf-8"))


def path_of(cfg: Config, key: str) -> Path:
    """Absolute path for a `[paths]` entry."""
    return ROOT / str(cfg["paths"][key])


def warehouse_dsn(cfg: Config) -> str:
    """Connection string for the warehouse. Inside the Airflow container ESTATE_PG_HOST / ESTATE_PG_PORT point at
    the compose service instead of the host port (the same variables dbt's profiles.yml reads)."""
    w = cfg["warehouse"]
    host = os.environ.get("ESTATE_PG_HOST", w["host"])
    port = os.environ.get("ESTATE_PG_PORT", w["port"])
    return f"host={host} port={port} dbname={w['dbname']} user={w['user']}"


def git_state(*, require: bool = False) -> dict[str, Any]:
    """Commit and dirty flag for result provenance (rule 3). `require` raises when no commit can be read."""
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT, check=False)
    status = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, cwd=ROOT, check=False)
    commit = head.stdout.strip() or None
    if require and (commit is None or status.returncode):
        raise RuntimeError(f"cannot record the producing commit (rule 3): {(head.stderr or status.stderr).strip()}")
    return {"commit": commit, "dirty": bool(status.stdout.strip())}
