"""Bug-Fix-Protokoll, Testlauf beenden und Backup-Probelauf (betrieb.py)."""

import sqlite3
from datetime import datetime, timedelta

import pytest
from test_decision import RULES, T0

from finance_ai import betrieb
from finance_ai.core import storage
from finance_ai.core.backup import BackupError, backup, latest_backup, restore
from finance_ai.core.bugfixes import BugFix, list_bugfixes, save_bugfix
from finance_ai.core.settings import Settings
from finance_ai.core.testrun import create_test_run, default_portfolios, end_test_run, get_test_run
from finance_ai.decision.regelwerk import code_rules

COMMIT = "1a2b3c4"


def fix(at=T0, run="t1", **kw):
    values = {"rule": "Insider.Mindestbetrag", "reason": "falsche Währung", "commit": COMMIT} | kw
    return BugFix(run, at, **values)


def new_run(conn, id="t1"):
    return create_test_run(
        conn, id, "Test", "a", T0, Settings(rules=RULES),
        default_portfolios(["insider"]), code_rules=code_rules(),
    )


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "finance_ai.sqlite"
    conn = storage.connect(path)
    new_run(conn)
    yield conn, path
    conn.close()


def cli(path, *args, at=T0):
    return betrieb.main(
        ["--db", str(path), "--backup-dir", str(path.parent / "b"), *args], clock=lambda: at
    )


def test_bugfixes_are_listed_per_run_oldest_first(db):
    conn, _ = db
    new_run(conn, "t2")
    late, early = fix(T0 + timedelta(days=2)), fix(T0 + timedelta(days=1), rule="Routine.Codes")
    for f in (late, early, fix(run="t2")):
        save_bugfix(conn, f)
    assert list_bugfixes(conn, "t1") == [early, late]


@pytest.mark.parametrize(
    "bad",
    [{"rule": " "}, {"reason": ""}, {"commit": "abc"}, {"commit": "HEAD"}, {"at": datetime(2026, 1, 1)}],
)
def test_incomplete_bugfix_is_rejected(bad):
    with pytest.raises(ValueError):
        fix(**bad)


def test_bugfix_needs_a_running_test_run(db):
    conn, _ = db
    with pytest.raises(sqlite3.IntegrityError):
        save_bugfix(conn, fix(run="fehlt"))
    with pytest.raises(sqlite3.IntegrityError, match="außerhalb"):
        save_bugfix(conn, fix(T0 - timedelta(seconds=1)))
    end_test_run(conn, "t1", T0 + timedelta(days=1))
    with pytest.raises(sqlite3.IntegrityError, match="außerhalb"):
        save_bugfix(conn, fix(T0 + timedelta(hours=1)))
    assert list_bugfixes(conn, "t1") == []


@pytest.mark.parametrize("sql", ["UPDATE bug_fixes SET reason = 'x'", "DELETE FROM bug_fixes"])
def test_bugfixes_cannot_be_changed(db, sql):
    conn, _ = db
    save_bugfix(conn, fix())
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql)
    conn.rollback()
    assert list_bugfixes(conn, "t1") == [fix()]


def test_cli_logs_bugfix_and_shows_it(db, capsys):
    _, path = db
    args = ["bugfix", "--testlauf", "t1", "--regel", "Insider.Mindestbetrag", "--grund", "falsch"]
    assert cli(path, *args, "--commit", COMMIT) == 0
    with pytest.raises(SystemExit, match="Commit"):
        cli(path, *args, "--commit", "HEAD")
    capsys.readouterr()
    cli(path, "protokoll", "--testlauf", "t1")
    out = capsys.readouterr().out
    assert "Insider.Mindestbetrag" in out and COMMIT in out


def test_cli_ends_run_only_once_and_only_when_confirmed(db):
    conn, path = db
    end = ["testlauf-beenden", "--testlauf", "t1"]
    at = T0 + timedelta(days=1)
    with pytest.raises(SystemExit, match="--bestaetigen"):
        cli(path, *end, at=at)
    assert not get_test_run(conn, "t1").is_ended
    assert cli(path, *end, "--bestaetigen", at=at) == 0
    assert get_test_run(conn, "t1").ended_at == at
    with pytest.raises(SystemExit, match="schon beendet"):
        cli(path, *end, "--bestaetigen", at=at + timedelta(days=1))


def test_restore_gives_the_same_content(db, tmp_path):
    conn, _ = db
    save_bugfix(conn, fix())
    copy = backup(conn, tmp_path / "b", "taeglich", T0)
    counts = restore(copy, tmp_path / "neu.sqlite")
    assert counts["test_runs"] == 1 and counts["bug_fixes"] == 1
    restored = storage.connect(tmp_path / "neu.sqlite")
    assert list(restored.iterdump()) == list(conn.iterdump())
    restored.close()
    with pytest.raises(FileExistsError):
        restore(copy, tmp_path / "neu.sqlite")


@pytest.mark.parametrize("content", [b"kein sqlite" * 1000, b""])
def test_unusable_copy_is_an_error_and_leaves_nothing(tmp_path, content):
    copy = tmp_path / "finance_ai-20261126T060000Z-taeglich.sqlite"
    copy.write_bytes(content)
    with pytest.raises(BackupError):
        restore(copy, tmp_path / "neu.sqlite")
    assert not (tmp_path / "neu.sqlite").exists()


def test_damaged_page_in_copy_is_found(db, tmp_path):
    conn, _ = db
    for n in range(300):
        save_bugfix(conn, fix(reason=f"Grund {n} " * 20))
    copy = backup(conn, tmp_path / "b", "taeglich", T0)
    data = bytearray(copy.read_bytes())
    middle = len(data) // 2
    data[middle : middle + 8192] = b"\xff" * 8192
    copy.write_bytes(data)
    with pytest.raises(BackupError):
        restore(copy, tmp_path / "neu.sqlite")


def test_readable_copy_with_broken_reference_is_found(db, tmp_path):
    # Die Seiten sind heil, aber ein Eintrag zeigt auf einen Testlauf, den es nicht gibt.
    conn, _ = db
    copy = backup(conn, tmp_path / "b", "taeglich", T0)
    raw = sqlite3.connect(copy)
    raw.execute(
        "INSERT INTO bug_fixes (test_run, fixed_at, rule, reason, commit_hash) "
        "VALUES ('fehlt', 'x', 'x', 'x', 'x')"
    )
    raw.commit()
    raw.close()
    with pytest.raises(BackupError, match="Fremdschlüssel in bug_fixes"):
        restore(copy, tmp_path / "neu.sqlite")
    assert not (tmp_path / "neu.sqlite").exists()


def test_cli_checks_the_latest_copy_without_the_live_database(db, capsys):
    conn, path = db
    target = path.parent / "b"
    with pytest.raises(SystemExit, match="Keine Kopie"):
        cli(path, "backup-pruefen")
    old = backup(conn, target, "taeglich", T0)
    new = backup(conn, target, "vor_migration", T0 + timedelta(days=1))
    (target / "fremd.sqlite").write_text("x")
    assert latest_backup(target) == new
    missing = path.parent / "weg.sqlite"
    assert cli(missing, "backup-pruefen") == 0
    out = capsys.readouterr().out
    assert new.name in out and old.name not in out and "test_runs: 1" in out
    assert not missing.exists()
    new.write_bytes(b"kaputt" * 2000)
    assert cli(missing, "backup-pruefen") == 1


def test_cli_reports_a_copy_this_program_cannot_open(db, capsys):
    """Die Kopie ist heil, stammt aber von einer neueren Version des Programms."""
    conn, path = db
    copy = backup(conn, path.parent / "b", "taeglich", T0)
    raw = sqlite3.connect(copy)
    raw.execute("PRAGMA user_version = 9999")
    raw.commit()
    raw.close()
    assert cli(path, "backup-pruefen") == 1
    out = capsys.readouterr().out
    assert f"FEHLER {copy.name}" in out and "lässt sich zurückspielen" not in out
