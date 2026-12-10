"""Read `tributary.toml`, the one configuration file (ARCHITECTURE.md §5). No defaults live in code."""

from __future__ import annotations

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
    w = cfg["warehouse"]
    return f"host={w['host']} port={w['port']} dbname={w['dbname']} user={w['user']}"
