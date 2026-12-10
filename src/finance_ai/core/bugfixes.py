"""Protokoll der Bug-Fixes an einem laufenden Testlauf (BEREICH-A.md, Beschluss 2).

Ein Bug-Fix ist erlaubt, wenn der Code nicht tut, was die Regel sagt. Er wird
mit Zeitpunkt, betroffener Regel, Grund und Commit festgehalten. Einträge
lassen sich nur ergänzen, nicht ändern oder löschen (Trigger in Migration 7).

Ein Eintrag hebt die Sperre bei geänderten Regeln im Code nicht auf
(decision/regelwerk.py). Wer die Regel selbst ändert, braucht einen neuen
Testlauf.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from finance_ai.core.storage import from_db_time, to_db_time

_COMMIT = re.compile(r"[0-9a-f]{7,40}")


@dataclass(frozen=True, slots=True)
class BugFix:
    test_run: str
    fixed_at: datetime
    rule: str
    reason: str
    commit: str

    def __post_init__(self) -> None:
        if self.fixed_at.utcoffset() is None:
            raise ValueError("fixed_at braucht eine Zeitzone")
        if not self.rule.strip() or not self.reason.strip():
            raise ValueError("Betroffene Regel und Grund sind Pflicht")
        if not _COMMIT.fullmatch(self.commit):
            raise ValueError(f"Kein Commit-Hash: {self.commit!r} (7 bis 40 Zeichen, 0-9 und a-f)")


def save_bugfix(conn: sqlite3.Connection, fix: BugFix) -> None:
    with conn:
        conn.execute(
            "INSERT INTO bug_fixes (test_run, fixed_at, rule, reason, commit_hash) "
            "VALUES (?, ?, ?, ?, ?)",
            (fix.test_run, to_db_time(fix.fixed_at), fix.rule.strip(), fix.reason.strip(), fix.commit),
        )


def list_bugfixes(conn: sqlite3.Connection, run_id: str) -> list[BugFix]:
    """Alle Bug-Fixes eines Testlaufs, ältester zuerst."""
    rows = conn.execute(
        "SELECT * FROM bug_fixes WHERE test_run = ? ORDER BY fixed_at, id", (run_id,)
    )
    return [
        BugFix(r["test_run"], from_db_time(r["fixed_at"]), r["rule"], r["reason"], r["commit_hash"])
        for r in rows
    ]
