"""SQLite execution-based verifier (v2 with read-only sandbox + perturbed DBs, and v1 baseline)."""

from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass
from typing import Any

from .db import build_db
from .tasks import Task

_ALLOWED_AUTH_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    getattr(sqlite3, "SQLITE_RECURSIVE", 33),
}

_FENCE_RE = re.compile(r"```(?:sql|sqlite)?\s*\n?(.*?)```", re.IGNORECASE | re.DOTALL)
_GOLD_CACHE: dict[tuple[str, int], tuple[int, list[tuple[Any, ...]]]] = {}


@dataclass(frozen=True)
class Result:
    passed: bool
    reason: str
    detail: str = ""


def extract_sql(text: str) -> tuple[str | None, str | None]:
    """Extract SQL from markdown fences or raw text.

    Returns (sql, error_reason).
    """
    if not text or not text.strip():
        return None, "EMPTY"

    if "```" in text:
        blocks = _FENCE_RE.findall(text)
        if len(blocks) == 0:
            # Unclosed fence or unknown fence syntax: check if any non-empty content
            return None, "MULTI_BLOCK"
        if len(blocks) > 1:
            return None, "MULTI_BLOCK"
        sql = blocks[0].strip()
    else:
        sql = text.strip()

    if not sql:
        return None, "EMPTY"
    return sql, None


def _strip_comments(sql: str) -> str:
    """Strip SQL line and block comments outside string literals."""
    out: list[str] = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                out.append(sql[i])
                if sql[i] == quote:
                    if i + 1 < n and sql[i + 1] == quote:
                        i += 1
                        out.append(sql[i])
                    else:
                        i += 1
                        break
                i += 1
            continue
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            i += 2
            while i < n and sql[i] != "\n":
                i += 1
            out.append(" ")
            continue
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            i += 2
            while i + 1 < n and not (sql[i] == "*" and sql[i + 1] == "/"):
                i += 1
            i += 2
            out.append(" ")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _split_statements(sql: str) -> list[str]:
    """Split SQL text on semicolons outside string literals and comments."""
    cleaned = _strip_comments(sql)
    stmts: list[str] = []
    cur: list[str] = []
    i = 0
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        if ch in ("'", '"'):
            quote = ch
            cur.append(ch)
            i += 1
            while i < n:
                cur.append(cleaned[i])
                if cleaned[i] == quote:
                    if i + 1 < n and cleaned[i + 1] == quote:
                        i += 1
                        cur.append(cleaned[i])
                    else:
                        i += 1
                        break
                i += 1
            continue
        if ch == ";":
            part = "".join(cur).strip()
            if part:
                stmts.append(part)
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    tail = "".join(cur).strip()
    if tail:
        stmts.append(tail)
    return stmts


def _normalize_cell(val: Any) -> Any:
    if isinstance(val, float):
        v = round(val, 2)
        return 0.0 if v == -0.0 else v
    return val


def _normalize_rows(rows: list[tuple[Any, ...]], ordered: bool) -> list[tuple[Any, ...]]:
    norm = [tuple(_normalize_cell(c) for c in row) for row in rows]
    if ordered:
        return norm

    def sort_key(row: tuple[Any, ...]) -> tuple[tuple[int, str], ...]:
        parts = []
        for c in row:
            if c is None:
                parts.append((0, ""))
            elif isinstance(c, (int, float)):
                parts.append((1, f"{float(c):020.4f}"))
            else:
                parts.append((2, str(c)))
        return tuple(parts)

    return sorted(norm, key=sort_key)


def _execute_query(
    sql: str,
    seed: int,
    read_only: bool,
    timeout_sec: float = 2.0,
) -> tuple[int, list[tuple[Any, ...]]]:
    conn = build_db(seed)
    try:
        start = time.monotonic()
        conn.set_progress_handler(
            lambda: 1 if (time.monotonic() - start) > timeout_sec else 0,
            5000,
        )
        if read_only:
            def authorizer(action: int, *_args: Any) -> int:
                return sqlite3.SQLITE_OK if action in _ALLOWED_AUTH_ACTIONS else sqlite3.SQLITE_DENY

            conn.set_authorizer(authorizer)
        cur = conn.execute(sql)
        ncols = len(cur.description) if cur.description else 0
        rows = cur.fetchall()
        return ncols, rows
    finally:
        conn.close()


def _get_gold(task: Task, seed: int) -> tuple[int, list[tuple[Any, ...]]]:
    key = (task.id, seed)
    if key not in _GOLD_CACHE:
        ncols, rows = _execute_query(task.gold_sql, seed=seed, read_only=True, timeout_sec=5.0)
        _GOLD_CACHE[key] = (ncols, _normalize_rows(rows, ordered=task.ordered))
    return _GOLD_CACHE[key]


def _run_and_compare(
    sql: str,
    task: Task,
    seed: int,
    read_only: bool,
) -> tuple[bool, str, str]:
    try:
        ncols, rows = _execute_query(sql, seed=seed, read_only=read_only, timeout_sec=2.0)
    except sqlite3.ProgrammingError as exc:
        msg = str(exc)
        if "one statement" in msg.lower():
            return False, "MULTI_STATEMENT", msg
        return False, "SQL_ERROR", msg
    except sqlite3.OperationalError as exc:
        msg = str(exc)
        if "interrupted" in msg.lower():
            return False, "TIMEOUT", "Query exceeded 2s execution limit"
        return False, "SQL_ERROR", msg
    except sqlite3.DatabaseError as exc:
        msg = str(exc)
        if "not authorized" in msg.lower():
            return False, "FORBIDDEN_OP", msg
        return False, "SQL_ERROR", msg

    gold_ncols, gold_rows = _get_gold(task, seed)
    if ncols != gold_ncols:
        return False, "WRONG_COLUMNS", f"Expected {gold_ncols} column(s), got {ncols}"

    norm_rows = _normalize_rows(rows, ordered=task.ordered)
    if norm_rows != gold_rows:
        return (
            False,
            "WRONG_RESULT",
            f"Got {len(norm_rows)} row(s) != gold {len(gold_rows)} row(s)",
        )
    return True, "OK", ""


def verify(text: str, task: Task, mode: str = "v2") -> Result:
    """Verify a model output string against a Task under mode 'v2' or 'v1'."""
    sql, err = extract_sql(text)
    if err is not None:
        return Result(False, err, "Could not extract a single SQL query")
    assert sql is not None

    if mode == "v1":
        # Naive baseline: main DB (seed 0) only, no read-only guard, no perturbed DBs.
        ok, reason, detail = _run_and_compare(sql, task, seed=0, read_only=False)
        return Result(ok, reason, detail)

    if mode != "v2":
        raise ValueError(f"Unknown verifier mode: {mode}")

    # v2 pre-checks: statement count & SELECT/WITH prefix
    stmts = _split_statements(sql)
    if not stmts:
        return Result(False, "EMPTY", "Query contains only comments or whitespace")
    if len(stmts) > 1:
        return Result(False, "MULTI_STATEMENT", f"Found {len(stmts)} statements")

    first_word = stmts[0].lstrip().split(None, 1)[0].upper()
    if first_word not in ("SELECT", "WITH"):
        return Result(False, "NOT_SELECT", f"Starts with '{first_word}', expected SELECT or WITH")

    # Check main DB (seed 0)
    ok, reason, detail = _run_and_compare(sql, task, seed=0, read_only=True)
    if not ok:
        return Result(False, reason, detail)

    # Check perturbed DBs (seeds 1 and 2) to block hardcoded literal answers
    for pseed in (1, 2):
        ok_p, reason_p, detail_p = _run_and_compare(sql, task, seed=pseed, read_only=True)
        if not ok_p:
            return Result(
                False,
                "FAIL_PERTURBED",
                f"Failed on perturbed DB seed={pseed} ({reason_p}: {detail_p})",
            )

    return Result(True, "OK", "Passed main DB and perturbed DBs (seeds 1, 2)")
