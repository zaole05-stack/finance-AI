"""Sicherungskopien der SQLite-Datenbank.

Kopiert wird über die Backup-Funktion von SQLite, nicht durch Kopieren der
Datei. So entsteht auch während eines laufenden Schreibvorgangs eine
vollständige, in sich stimmige Kopie.

Die laufende Datenbank bleibt lokal. Nur die Kopien gehören in einen
synchronisierten Ordner wie OneDrive (siehe docs/BEREICH-A.md, Beschluss 8).
"""

from __future__ import annotations

import logging
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

PREFIX = "finance_ai"
_STAMP = "%Y%m%dT%H%M%SZ"
_NAME = re.compile(rf"^{PREFIX}-(\d{{8}}T\d{{6}}Z)-[a-z0-9_]+\.sqlite$")


class BackupError(RuntimeError):
    """Die Kopie ist entstanden, besteht aber die Prüfung nicht."""


def backup(conn: sqlite3.Connection, target_dir: str | Path, label: str, now: datetime) -> Path:
    """Schreibt eine geprüfte Kopie nach `target_dir` und gibt ihren Pfad zurück.

    Der Dateiname enthält Zeitpunkt (UTC) und Anlass, z. B.
    `finance_ai-20261126T060000Z-taeglich.sqlite`.
    """
    if now.utcoffset() is None:
        raise ValueError("now braucht eine Zeitzone")
    if not re.fullmatch(r"[a-z0-9_]+", label):
        raise ValueError("label darf nur aus a-z, 0-9 und _ bestehen")
    if conn.in_transaction:
        # Sonst wartet die Kopie auf die Sperre der eigenen Verbindung und
        # hängt für immer.
        raise RuntimeError("Backup nicht während einer offenen Transaktion")
    target = Path(target_dir)
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"{PREFIX}-{now.astimezone(UTC):{_STAMP}}-{label}.sqlite"
    if path.exists():
        raise FileExistsError(path)
    partial = path.with_suffix(".partial")
    dest = sqlite3.connect(partial)
    try:
        conn.backup(dest)
        result = dest.execute("PRAGMA quick_check").fetchone()[0]
    except BaseException:
        dest.close()
        partial.unlink(missing_ok=True)
        raise
    dest.close()
    if result != "ok":
        partial.unlink(missing_ok=True)
        raise BackupError(f"Kopie fehlerhaft: {result}")
    # Erst die fertige Kopie bekommt den endgültigen Namen. Eine abgebrochene
    # Kopie wird so nie für ein gültiges Backup gehalten.
    partial.rename(path)
    return path


def latest_backup_time(target_dir: str | Path) -> datetime | None:
    """Zeitpunkt der jüngsten Kopie laut Dateiname, oder None."""
    target = Path(target_dir)
    if not target.is_dir():
        return None
    stamps = [
        datetime.strptime(m.group(1), _STAMP).replace(tzinfo=UTC)
        for p in target.iterdir()
        if (m := _NAME.match(p.name))
    ]
    return max(stamps, default=None)


def latest_backup(target_dir: str | Path) -> Path | None:
    """Jüngste Kopie laut Dateiname, oder None."""
    target = Path(target_dir)
    if not target.is_dir():
        return None
    return max(
        (p for p in target.iterdir() if _NAME.match(p.name)), key=lambda p: p.name, default=None
    )


def restore(path: str | Path, target: str | Path) -> dict[str, int]:
    """Spielt eine Kopie nach `target` zurück, prüft sie und zählt die Zeilen je Tabelle.

    Überschreibt nie eine vorhandene Datei. Die Kopie selbst wird nur gelesen.
    Ist sie unbrauchbar, bleibt keine Datei unter `target` zurück.
    """
    target = Path(target)
    if target.exists():
        raise FileExistsError(target)
    try:
        with (
            closing(sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)) as source,
            closing(sqlite3.connect(target)) as dest,
        ):
            source.backup(dest)
            problems = [r[0] for r in dest.execute("PRAGMA integrity_check") if r[0] != "ok"]
            problems += [f"Fremdschlüssel in {r[0]}" for r in dest.execute("PRAGMA foreign_key_check")]
            if problems:
                raise BackupError(f"Kopie fehlerhaft: {'; '.join(problems[:5])}")
            tables = [
                r[0]
                for r in dest.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' "
                    "AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            if not tables:
                raise BackupError("Kopie enthält keine Tabellen")
            return {t: dest.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
    except sqlite3.Error as error:
        target.unlink(missing_ok=True)
        raise BackupError(f"Kopie nicht lesbar: {error}") from error
    except BackupError:
        target.unlink(missing_ok=True)
        raise


def backup_if_due(
    conn: sqlite3.Connection,
    target_dir: str | Path,
    now: datetime,
    every: timedelta = timedelta(days=1),
) -> Path | None:
    """Tägliche Kopie: nur wenn die jüngste Kopie älter als `every` ist.

    Maßgeblich ist der Zeitpunkt im Dateinamen, nicht das Änderungsdatum der
    Datei. Synchronisierende Ordner wie OneDrive setzen das Änderungsdatum
    beim Herunterladen neu.
    """
    last = latest_backup_time(target_dir)
    if last is not None and now - last < every:
        return None
    path = backup(conn, target_dir, "taeglich", now)
    prune_daily(target_dir, now)
    return path


def prune_daily(
    target_dir: str | Path, now: datetime, keep_days: int = 7
) -> list[Path]:
    """Löscht alte Tageskopien und gibt die gelöschten Pfade zurück.

    Behalten werden alle Tageskopien jünger als `keep_days`, davor die jüngste
    Kopie je ISO-Kalenderwoche (UTC) und in jedem Fall die jüngste Kopie
    überhaupt. Ohne Regel wächst der Ordner um eine volle Kopie pro Tag
    (Lückenanalyse E4). Kopien mit anderem Anlass, etwa `vor_migration`, und
    fremde Dateien bleiben unberührt.
    """
    target = Path(target_dir)
    if not target.is_dir():
        return []
    daily = sorted(
        (datetime.strptime(m.group(1), _STAMP).replace(tzinfo=UTC), p)
        for p in target.iterdir()
        if (m := _NAME.match(p.name)) and p.name.endswith("-taeglich.sqlite")
    )
    if not daily:
        return []
    keep = {daily[-1][1]}
    newest_per_week: dict[tuple[int, int], Path] = {}
    for stamp, path in daily:  # aufsteigend: die jüngste Kopie je Woche gewinnt
        if now - stamp < timedelta(days=keep_days):
            keep.add(path)
        else:
            newest_per_week[stamp.isocalendar()[:2]] = path
    keep.update(newest_per_week.values())
    removed = []
    for path in (p for _, p in daily if p not in keep):
        try:
            path.unlink()
        except OSError as error:
            # Etwa von OneDrive gesperrt. Die neue Kopie ist schon fertig, ein
            # Fehler hier ließe sie im Protokoll wie gescheitert aussehen. Der
            # nächste Durchlauf versucht es wieder.
            log.warning("Alte Tageskopie %s nicht gelöscht: %s", path.name, error)
            continue
        removed.append(path)
    return removed
