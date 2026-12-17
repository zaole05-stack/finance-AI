from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from finance_ai.core import storage
from finance_ai.core.backup import backup, backup_if_due, latest_backup_time, prune_daily
from test_storage import make_signal

NOW = datetime(2026, 11, 26, 6, 0, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path):
    connection = storage.connect(tmp_path / "live.sqlite", now=NOW)
    yield connection
    connection.close()


def test_backup_can_be_restored(conn, tmp_path):
    signal = make_signal()
    storage.save_signal(conn, signal)

    path = backup(conn, tmp_path / "onedrive", "taeglich", NOW)

    assert path.name == "finance_ai-20261126T060000Z-taeglich.sqlite"
    assert not list((tmp_path / "onedrive").glob("*.partial"))
    restored = storage.connect(path, now=NOW)
    assert storage.list_signals(restored) == [signal]
    assert storage.schema_version(restored) == storage.schema_version(conn)
    restored.close()


def test_backup_refuses_open_transaction_instead_of_hanging(conn, tmp_path):
    conn.execute("INSERT INTO settings VALUES ('offen', 'x')")  # Transaktion offen
    with pytest.raises(RuntimeError):
        backup(conn, tmp_path, "test", NOW)
    conn.rollback()
    assert not list(tmp_path.glob("finance_ai-*"))


def test_backup_never_overwrites(conn, tmp_path):
    backup(conn, tmp_path, "test", NOW)
    with pytest.raises(FileExistsError):
        backup(conn, tmp_path, "test", NOW)


def test_backup_time_is_stored_in_utc(conn, tmp_path):
    berlin = NOW.astimezone(datetime.now().astimezone().tzinfo)
    backup(conn, tmp_path, "test", berlin)
    assert latest_backup_time(tmp_path) == NOW


@pytest.mark.parametrize("label", ["", "Täglich", "a b", "../x"])
def test_backup_rejects_bad_labels(conn, tmp_path, label):
    with pytest.raises(ValueError):
        backup(conn, tmp_path, label, NOW)


def test_backup_needs_timezone(conn, tmp_path):
    with pytest.raises(ValueError):
        backup(conn, tmp_path, "test", datetime(2026, 11, 26))


def test_daily_backup_only_when_due(conn, tmp_path):
    target = tmp_path / "onedrive"
    assert latest_backup_time(target) is None

    first = backup_if_due(conn, target, NOW)
    assert first is not None
    assert backup_if_due(conn, target, NOW + timedelta(hours=23)) is None
    second = backup_if_due(conn, target, NOW + timedelta(days=1))
    assert second is not None and second != first
    assert latest_backup_time(target) == NOW + timedelta(days=1)


def test_daily_backup_ignores_foreign_files(conn, tmp_path):
    (tmp_path / "finance_ai-kaputt.sqlite").write_text("x")
    (tmp_path / "notizen.txt").write_text("x")
    assert latest_backup_time(tmp_path) is None
    assert backup_if_due(conn, tmp_path, NOW) is not None


def _stamps(target):
    return sorted(p.name.split("-")[1] for p in target.glob("finance_ai-*-taeglich.sqlite"))


def test_prune_keeps_last_week_daily_and_one_per_week_before(conn, tmp_path):
    # 30 Tageskopien vom 2026-11-01 bis 2026-11-30, jeweils 06:00 UTC.
    start = datetime(2026, 11, 1, 6, 0, tzinfo=UTC)
    for day in range(30):
        backup(conn, tmp_path, "taeglich", start + timedelta(days=day))
    now = start + timedelta(days=29)

    removed = prune_daily(tmp_path, now)

    kept = _stamps(tmp_path)
    # Die letzten 7 Tage bleiben alle: 24. bis 30. November.
    assert [s for s in kept if s >= "20261124"] == [f"202611{d}T060000Z" for d in range(24, 31)]
    # Davor je ISO-Woche die jüngste Kopie: So 1.11. (KW 44), So 8.11. (KW 45),
    # So 15.11. (KW 46), Mo 23.11. (KW 48, Rest der Woche ist jünger als 7 Tage).
    # KW 47 endet am So 22.11.
    assert [s for s in kept if s < "20261124"] == [
        "20261101T060000Z", "20261108T060000Z", "20261115T060000Z",
        "20261122T060000Z", "20261123T060000Z",
    ]
    assert len(removed) == 30 - len(kept)
    assert all(not p.exists() for p in removed)


def test_prune_never_touches_other_labels_or_foreign_files(conn, tmp_path):
    tmp_path = tmp_path / "onedrive"
    old = datetime(2026, 1, 5, 6, 0, tzinfo=UTC)
    backup(conn, tmp_path, "vor_migration", old)
    backup(conn, tmp_path, "vor_migration", old + timedelta(days=1))
    (tmp_path / "notizen.txt").write_text("x")
    (tmp_path / "finance_ai-20260101T000000Z-taeglich.sqlite.partial").write_text("x")

    assert prune_daily(tmp_path, NOW) == []
    assert len(list(tmp_path.iterdir())) == 4


def test_prune_keeps_newest_copy_of_each_old_week(conn, tmp_path):
    # Mo 28.09. bis Mi 30.09.2026: eine ISO-Woche, alle älter als 7 Tage.
    for days in (59, 58, 57):
        backup(conn, tmp_path, "taeglich", NOW - timedelta(days=days))
    prune_daily(tmp_path, NOW)
    assert _stamps(tmp_path) == [f"{NOW - timedelta(days=57):%Y%m%dT%H%M%SZ}"]


def test_prune_on_missing_dir_does_nothing(tmp_path):
    assert prune_daily(tmp_path / "fehlt", NOW) == []


def test_daily_backup_prunes_old_copies(conn, tmp_path):
    for day in range(20):
        backup(conn, tmp_path, "taeglich", NOW - timedelta(days=20 - day))
    backup_if_due(conn, tmp_path, NOW)
    kept = _stamps(tmp_path)
    assert len(kept) < 21
    assert kept[-1] == f"{NOW:%Y%m%dT%H%M%SZ}"


def test_locked_old_copy_does_not_fail_the_new_backup(conn, tmp_path, monkeypatch, caplog):
    """Unter Windows kann OneDrive eine Kopie sperren. Die neue Kopie gilt trotzdem."""
    for day in range(20):
        backup(conn, tmp_path, "taeglich", NOW - timedelta(days=20 - day))
    unlink = Path.unlink
    locked = sorted(tmp_path.glob("*-taeglich.sqlite"))[0]

    def unlink_unless_locked(self, *args, **kwargs):
        if self == locked:
            raise PermissionError(32, "Datei wird verwendet", str(self))
        return unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink_unless_locked)

    path = backup_if_due(conn, tmp_path, NOW)

    assert path is not None and path.exists()
    assert locked.exists()
    assert locked.name in caplog.text
    assert len(_stamps(tmp_path)) < 20  # die übrigen alten Kopien sind weg
