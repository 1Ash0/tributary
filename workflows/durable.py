"""C5 durable execution, cut option (ADR-022): plain Python steps with a SQLite journal, retries and resume.

A workflow is an ordered list of named steps. Each step must be idempotent (safe to run again after a crash
between doing its work and journalling it). The journal records, per (workflow id, step), the attempt count and
the JSON result once the step completes. Running the same workflow id again skips completed steps and passes
their recorded results on, so a crash at any point resumes where it stopped (gate G19, crash-resume test).
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tools.config import ROOT

JOURNAL = ROOT / "datasets" / "workflows" / "journal.db"
Step = Callable[[dict[str, Any]], Any]  # receives results of earlier steps by name; returns JSON-able


class StepFailed(RuntimeError):
    pass


@dataclass
class Workflow:
    name: str
    steps: list[tuple[str, Step]]
    retries: int = 3
    backoff_s: float = 1.0
    journal: Path = JOURNAL
    sleep: Callable[[float], None] = field(default=time.sleep, repr=False)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Commit on success, roll back on error, and always close (sqlite3's own context manager never closes)."""
        self.journal.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.journal)
        try:
            with con:
                con.execute(
                    "create table if not exists steps (run_id text, step text, status text, attempts int,"
                    " result text, error text, updated_at text, primary key (run_id, step))"
                )
                yield con
        finally:
            con.close()

    def run(self, run_id: str) -> dict[str, Any]:
        names = [n for n, _ in self.steps]
        if len(set(names)) != len(names):
            raise ValueError("step names must be unique")
        results: dict[str, Any] = {}
        with self.connect() as con:
            done = {
                r[0]: json.loads(r[1])
                for r in con.execute("select step, result from steps where run_id=? and status='done'", (run_id,))
            }
        for name, fn in self.steps:
            if name in done:
                results[name] = done[name]
                continue
            results[name] = self._attempt(run_id, name, fn, results)
        return results

    def _attempt(self, run_id: str, name: str, fn: Step, results: dict[str, Any]) -> Any:
        for attempt in range(1, self.retries + 1):
            self._record(run_id, name, "running", attempt, None, None)
            try:
                out = fn(dict(results))
                json.dumps(out)  # results must be journal-able before we claim success
            except Exception as exc:
                self._record(run_id, name, "failed", attempt, None, f"{type(exc).__name__}: {exc}")
                if attempt == self.retries:
                    raise StepFailed(f"{self.name}/{run_id}/{name} failed after {attempt} attempts: {exc}") from exc
                self.sleep(self.backoff_s * 2 ** (attempt - 1))
                continue
            self._record(run_id, name, "done", attempt, json.dumps(out), None)
            return out
        raise AssertionError("unreachable")

    def _record(self, run_id: str, step: str, status: str, attempts: int, result: str | None, error: str | None) -> None:
        with self.connect() as con:
            con.execute(
                "insert into steps values (?,?,?,?,?,?,?) on conflict(run_id, step) do update set status=excluded.status,"
                " attempts=excluded.attempts, result=excluded.result, error=excluded.error, updated_at=excluded.updated_at",
                (run_id, step, status, attempts, result, error, datetime.now(UTC).isoformat()),
            )

    def status(self, run_id: str) -> list[tuple[str, str, int, str | None]]:
        with self.connect() as con:
            rows = con.execute("select step, status, attempts, error from steps where run_id=?", (run_id,)).fetchall()
        order = {n: i for i, (n, _) in enumerate(self.steps)}
        return sorted(rows, key=lambda r: order.get(r[0], 99))
