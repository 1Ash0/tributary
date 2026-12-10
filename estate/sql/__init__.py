"""SQL run by the Estate's Airflow SQL tasks, kept as files so `make estate`, the Dags and DQ8 run the same text."""

from __future__ import annotations

from pathlib import Path

SQL_DIR = Path(__file__).resolve().parent


def statements(name: str) -> list[str]:
    """The statements of `<name>.sql`, split on a semicolon at the end of a line. Comment-only lines are dropped.
    A semicolon anywhere else is refused, so the split can never cut a statement in half."""
    text = (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("--")]
    out, current = [], []
    for ln in lines:
        if ";" in ln.rstrip()[:-1]:
            raise ValueError(f"{name}.sql: semicolon inside a line: {ln!r}")
        current.append(ln)
        if ln.rstrip().endswith(";"):
            out.append("\n".join(current).strip().rstrip(";"))
            current = []
    if "\n".join(current).strip():
        raise ValueError(f"{name}.sql: text after the last statement")
    return out
