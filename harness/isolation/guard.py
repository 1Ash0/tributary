"""DQ9 truth isolation for agent-side processes (rule 6).

Three layers, each tested:
1. Process: `install()` adds a Python audit hook that refuses to open anything under truth/ (or the question bank)
   in the agent process and in the context server it launches. Agents under test act only through MCP tools,
   so this hook covers every file the agent side can reach.
2. Database: the context server connects as `agent_ro`, a non-superuser role with SELECT on the Estate schemas
   only, so SQL cannot read server files (pg_read_file, COPY ... PROGRAM) or write anything.
3. Data: the lakehouse the server reads contains no fact derived from truth/ (checked by DQ9).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import psycopg

from tools.config import ROOT

TRUTH = (ROOT / "truth").resolve()
AGENT_ROLE = "agent_ro"
SCHEMAS = ("raw", "stg", "mart", "pii", "ops")
ENV_FLAG = "TRIBUTARY_AGENT_SIDE"
ROLE_LOCK = 72_461_001  # advisory lock key for ensure_agent_role


class TruthAccess(PermissionError):
    pass


def _blocked(path: Any) -> bool:
    try:
        p = Path(os.fsdecode(path)).resolve()
    except (TypeError, ValueError, OSError):
        return False
    return p == TRUTH or TRUTH in p.parents


# Every path argument is checked: os.link/os.symlink/os.rename would otherwise expose a truth file under another name.
_EVENTS = frozenset(
    {
        "open",
        "os.listdir",
        "os.scandir",
        "os.rename",
        "os.link",
        "os.symlink",
        "os.remove",
        "os.rmdir",
        "os.chmod",
        "shutil.copyfile",
        "shutil.copytree",
        "shutil.move",
    }
)


def _hook(event: str, args: tuple[Any, ...]) -> None:
    if event in _EVENTS:
        for a in args:
            if isinstance(a, (str, bytes, os.PathLike)) and _blocked(a):
                raise TruthAccess(f"agent-side process may not access {a!r} (rule 6)")


_installed = False


def install() -> None:
    """Irreversible for the life of the process (audit hooks cannot be removed)."""
    global _installed
    if not _installed:
        sys.addaudithook(_hook)
        _installed = True
        os.environ[ENV_FLAG] = "1"


def agent_dsn(dsn: str) -> str:
    """The same warehouse, as the restricted role."""
    parts = [p for p in dsn.split() if not p.startswith("user=")]
    return " ".join([*parts, f"user={AGENT_ROLE}"])


def ensure_agent_role(admin_dsn: str) -> None:
    """Idempotent: create agent_ro (LOGIN, NOSUPERUSER) and grant SELECT on the Estate schemas only."""
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        # Parallel context servers run this at the same time; role and grant updates collide in Postgres
        # ("tuple concurrently updated"), so serialise them with a session advisory lock.
        conn.execute("select pg_advisory_lock(%s)", (ROLE_LOCK,))
        try:
            _ensure_agent_role(conn)
        finally:
            conn.execute("select pg_advisory_unlock(%s)", (ROLE_LOCK,))


def _ensure_agent_role(conn: psycopg.Connection[Any]) -> None:
    exists = conn.execute("select 1 from pg_roles where rolname = %s", (AGENT_ROLE,)).fetchone()
    if not exists:
        conn.execute(f"create role {AGENT_ROLE} login nosuperuser nocreatedb nocreaterole noinherit")
    conn.execute(f"alter role {AGENT_ROLE} set default_transaction_read_only = on")
    for s in SCHEMAS:
        conn.execute(f"grant usage on schema {s} to {AGENT_ROLE}")
        conn.execute(f"grant select on all tables in schema {s} to {AGENT_ROLE}")
        conn.execute(f"alter default privileges in schema {s} grant select on tables to {AGENT_ROLE}")
