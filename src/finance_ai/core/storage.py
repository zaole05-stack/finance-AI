"""SQLite-Speicher für Signale, Orders und Positionen.

Geldbeträge und Stückzahlen werden als Text gespeichert, damit `Decimal` ohne
Rundung zurückkommt. Zeitpunkte werden in UTC als ISO-8601 gespeichert.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal
from os import PathLike
from pathlib import Path

from finance_ai.core.backup import backup
from finance_ai.core.models import Order, Position, Side, Signal

# Schema-Änderungen kommen nur als neue Migration ans Ende dieser Liste.
# Eine Migration, die schon in einer Datenbank gelaufen ist, wird nie mehr
# geändert. Die Nummer einer Migration ist ihre Position + 1 und steht nach
# dem Lauf in `PRAGMA user_version`.
#
# Migration 1 ist das Schema vor Einführung der Migrationen. Sie nutzt
# `IF NOT EXISTS`, damit ältere Datenbanken ohne Versionsnummer (Version 0,
# z. B. data/demo.sqlite) ohne Datenverlust auf Version 1 kommen.
_SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS signals (
    id          TEXT PRIMARY KEY,
    expert      TEXT NOT NULL,
    ticker      TEXT NOT NULL,
    side        TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    source_url  TEXT NOT NULL,
    summary     TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    confidence  REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1)
);
CREATE INDEX IF NOT EXISTS signals_expert_created ON signals (expert, created_at);

CREATE TABLE IF NOT EXISTS orders (
    id         TEXT PRIMARY KEY,
    portfolio  TEXT NOT NULL,
    ticker     TEXT NOT NULL,
    side       TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    quantity   TEXT NOT NULL,
    created_at TEXT NOT NULL,
    rationale  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_portfolio_created ON orders (portfolio, created_at);

CREATE TABLE IF NOT EXISTS order_signals (
    order_id  TEXT NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    signal_id TEXT NOT NULL REFERENCES signals (id),
    position  INTEGER NOT NULL,
    PRIMARY KEY (order_id, signal_id)
);

CREATE TABLE IF NOT EXISTS positions (
    portfolio TEXT NOT NULL,
    ticker    TEXT NOT NULL,
    quantity  TEXT NOT NULL,
    avg_price TEXT NOT NULL,
    PRIMARY KEY (portfolio, ticker)
);

-- Jedes Signal wird je Portfolio genau einmal entschieden: Order oder Ablehnung mit Grund.
CREATE TABLE IF NOT EXISTS decisions (
    signal_id  TEXT NOT NULL REFERENCES signals (id),
    portfolio  TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    order_id   TEXT REFERENCES orders (id),
    reason     TEXT NOT NULL,
    PRIMARY KEY (signal_id, portfolio)
);

-- Kursbalken: Eröffnungskurs gilt ab bar_start, Schlusskurs erst ab bar_end.
CREATE TABLE IF NOT EXISTS price_bars (
    ticker     TEXT NOT NULL,
    bar_start  TEXT NOT NULL,
    bar_end    TEXT NOT NULL,
    open       TEXT NOT NULL,
    close      TEXT NOT NULL,
    PRIMARY KEY (ticker, bar_start),
    CHECK (bar_end > bar_start)
);
CREATE INDEX IF NOT EXISTS price_bars_end ON price_bars (ticker, bar_end);

-- Im Dashboard änderbare Einstellungen (core/settings.py).
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# Testläufe (core/testrun.py, docs/BEREICH-A.md Beschluss 3). Was ein Testlauf
# festlegt, ist nach dem Anlegen eingefroren. Die Trigger setzen das in der
# Datenbank durch, nicht nur im Python-Code.
_TEST_RUNS_V2 = """
CREATE TABLE test_runs (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    owner      TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at   TEXT,
    settings   TEXT NOT NULL,
    CHECK (ended_at IS NULL OR ended_at > started_at)
);

-- Ein Portfolio gehört zu genau einem Testlauf. experts NULL heißt alle Experten.
CREATE TABLE run_portfolios (
    portfolio          TEXT PRIMARY KEY,
    run_id             TEXT NOT NULL REFERENCES test_runs (id),
    key                TEXT NOT NULL,
    experts            TEXT,
    counts_for_verdict INTEGER NOT NULL CHECK (counts_for_verdict IN (0, 1)),
    position           INTEGER NOT NULL,
    UNIQUE (run_id, key)
);

CREATE TRIGGER test_runs_frozen BEFORE UPDATE OF id, name, owner, started_at, settings ON test_runs
BEGIN
    SELECT RAISE(ABORT, 'Testlauf ist eingefroren');
END;

CREATE TRIGGER test_runs_end_once BEFORE UPDATE OF ended_at ON test_runs
WHEN OLD.ended_at IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'Testlauf ist schon beendet');
END;

CREATE TRIGGER test_runs_end_after_decisions BEFORE UPDATE OF ended_at ON test_runs
WHEN EXISTS (
    SELECT 1 FROM decisions d JOIN run_portfolios p ON p.portfolio = d.portfolio
    WHERE p.run_id = NEW.id AND d.decided_at >= NEW.ended_at
)
BEGIN
    SELECT RAISE(ABORT, 'Ende liegt vor einer Entscheidung des Testlaufs');
END;

CREATE TRIGGER test_runs_no_delete BEFORE DELETE ON test_runs
BEGIN
    SELECT RAISE(ABORT, 'Testläufe werden nicht gelöscht');
END;

CREATE TRIGGER run_portfolios_frozen BEFORE UPDATE ON run_portfolios
BEGIN
    SELECT RAISE(ABORT, 'Portfolios eines Testlaufs sind eingefroren');
END;

CREATE TRIGGER run_portfolios_no_delete BEFORE DELETE ON run_portfolios
BEGIN
    SELECT RAISE(ABORT, 'Portfolios eines Testlaufs werden nicht gelöscht');
END;

CREATE TRIGGER run_portfolios_no_late_insert BEFORE INSERT ON run_portfolios
WHEN EXISTS (
    SELECT 1 FROM decisions d JOIN run_portfolios p ON p.portfolio = d.portfolio
    WHERE p.run_id = NEW.run_id
)
BEGIN
    SELECT RAISE(ABORT, 'Testlauf hat schon Entscheidungen');
END;

-- Entscheidungen eines Testlaufs nur zwischen Start und Ende.
CREATE TRIGGER decisions_within_run BEFORE INSERT ON decisions
WHEN EXISTS (
    SELECT 1 FROM run_portfolios p JOIN test_runs r ON r.id = p.run_id
    WHERE p.portfolio = NEW.portfolio
      AND (NEW.decided_at < r.started_at OR (r.ended_at IS NOT NULL AND NEW.decided_at >= r.ended_at))
)
BEGIN
    SELECT RAISE(ABORT, 'Entscheidung außerhalb des Testlaufs');
END;
"""

# Tags an Signalen und Tag-Filter für Portfolios (Beschlüsse 12 und 17).
# Bestehende Signale haben keine Tags, bestehende Portfolios keinen Tag-Filter.
_TAGS_V3 = """
ALTER TABLE signals ADD COLUMN tags TEXT NOT NULL DEFAULT '[]';
ALTER TABLE run_portfolios ADD COLUMN include_tags TEXT;
ALTER TABLE run_portfolios ADD COLUMN exclude_tags TEXT NOT NULL DEFAULT '[]';
"""

# Historie aller Insider-Trades für den Routine-Filter (core/insider_history.py,
# Beschlüsse 13 bis 15). Daten in derselben Form wie die übrigen Tabellen:
# Beträge als Text (Decimal), Zeitpunkte in UTC.
_INSIDER_TRADES_V4 = """
CREATE TABLE insider_trades (
    accession  TEXT NOT NULL,
    line       INTEGER NOT NULL,
    owner_cik  TEXT NOT NULL,
    issuer_cik TEXT NOT NULL,
    ticker     TEXT,
    code       TEXT NOT NULL,
    acquired   INTEGER NOT NULL CHECK (acquired IN (0, 1)),
    shares     TEXT NOT NULL,
    price      TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    filed_at   TEXT NOT NULL,
    PRIMARY KEY (accession, owner_cik, line)
);
CREATE INDEX insider_trades_owner ON insider_trades (owner_cik, filed_at);
"""

# Testläufe frieren auch die Regeln aus dem Code ein (decision/regelwerk.py).
# Ältere Testläufe bekommen "{}" und nehmen danach keine Entscheidungen an.
_CODE_RULES_V5 = """
ALTER TABLE test_runs ADD COLUMN code_rules TEXT NOT NULL DEFAULT '{}';
DROP TRIGGER test_runs_frozen;
CREATE TRIGGER test_runs_frozen
BEFORE UPDATE OF id, name, owner, started_at, settings, code_rules ON test_runs
BEGIN
    SELECT RAISE(ABORT, 'Testlauf ist eingefroren');
END;
"""

# Protokoll der stündlichen Läufe (betrieb.py, BEREICH-A.md Offen 5). Ausfälle
# und Lücken im Scan sollen im Ergebnis sichtbar sein. scan_until NULL heißt:
# Scan fehlgeschlagen, der nächste Lauf scannt ab demselben Zeitpunkt.
_OPERATION_RUNS_V6 = """
CREATE TABLE operation_runs (
    id             INTEGER PRIMARY KEY,
    test_run       TEXT NOT NULL REFERENCES test_runs (id),
    started_at     TEXT NOT NULL,
    finished_at    TEXT NOT NULL,
    scan_since     TEXT NOT NULL,
    scan_until     TEXT,
    new_signals    INTEGER NOT NULL,
    orders         INTEGER NOT NULL,
    missing_prices TEXT NOT NULL DEFAULT '[]',
    backup         TEXT,
    error          TEXT
);
CREATE INDEX operation_runs_test_run ON operation_runs (test_run, started_at);
"""

# Protokoll der Bug-Fixes am laufenden Testlauf (core/bugfixes.py, Beschluss 2).
# Einträge kommen nur dazu, und nur solange der Testlauf läuft.
_BUG_FIXES_V7 = """
CREATE TABLE bug_fixes (
    id          INTEGER PRIMARY KEY,
    test_run    TEXT NOT NULL REFERENCES test_runs (id),
    fixed_at    TEXT NOT NULL,
    rule        TEXT NOT NULL,
    reason      TEXT NOT NULL,
    commit_hash TEXT NOT NULL
);
CREATE INDEX bug_fixes_test_run ON bug_fixes (test_run, fixed_at);

CREATE TRIGGER bug_fixes_within_run BEFORE INSERT ON bug_fixes
WHEN EXISTS (
    SELECT 1 FROM test_runs r WHERE r.id = NEW.test_run
      AND (NEW.fixed_at < r.started_at OR r.ended_at IS NOT NULL)
)
BEGIN
    SELECT RAISE(ABORT, 'Bug-Fix außerhalb des Testlaufs');
END;

CREATE TRIGGER bug_fixes_no_update BEFORE UPDATE ON bug_fixes
BEGIN
    SELECT RAISE(ABORT, 'Bug-Fix-Einträge sind unveränderlich');
END;

CREATE TRIGGER bug_fixes_no_delete BEFORE DELETE ON bug_fixes
BEGIN
    SELECT RAISE(ABORT, 'Bug-Fix-Einträge werden nicht gelöscht');
END;
"""

# Welche Quartalsdatensätze der SEC in `insider_trades` vollständig geladen sind
# (core/insider_history.py, Beschluss 14). Fehlt ein Quartal, ist die Einstufung
# als Routine oder opportunistisch nicht verlässlich.
_INSIDER_HISTORY_QUARTERS_V8 = """
CREATE TABLE insider_history_quarters (
    quarter   TEXT PRIMARY KEY CHECK (quarter GLOB '[0-9][0-9][0-9][0-9]q[1-4]'),
    loaded_at TEXT NOT NULL,
    trades    INTEGER NOT NULL CHECK (trades >= 0)
);
"""

# Welche Tage aus den Tagesindizes der SEC vollständig in `insider_trades`
# stehen (`betrieb historie-nachladen`). Sie schließen die Lücke zwischen dem
# letzten Quartalsdatensatz und dem Teststart. `filings = 0`: kein Tagesindex,
# obwohl ein späterer Tag einen hat (Feiertag).
_INSIDER_HISTORY_DAYS_V9 = """
CREATE TABLE insider_history_days (
    day       TEXT PRIMARY KEY
              CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    loaded_at TEXT NOT NULL,
    filings   INTEGER NOT NULL CHECK (filings >= 0),
    trades    INTEGER NOT NULL CHECK (trades >= 0)  -- neu gespeicherte Trades
);
"""

# Erkannte Anpassungen der Kursreihe, vor allem Splits
# (paper_trading/market_data.py, Lückenanalyse Befund 4). `factor` ist neuer
# durch alter Kurs. Ab `effective_from` sah ein Lauf Kurse in neuer Größe,
# Orders von davor rechnen in alten Stück.
_PRICE_ADJUSTMENTS_V10 = """
CREATE TABLE price_adjustments (
    ticker      TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    factor         TEXT NOT NULL CHECK (CAST(factor AS REAL) > 0),
    PRIMARY KEY (ticker, effective_from)
);
"""

# Order-Journal der Broker-Schicht (broker/journal.py). Die Absicht steht hier,
# bevor die Order zum Broker geht. So schickt ein Wiederholungslauf nichts
# doppelt. `client_order_id` ist die ID der Order und gilt über alle Konten.
# `broker_shutdown`: Abschaltung je Konto (broker/abschaltung.py). Die Zeile
# bleibt, bis der Kontoinhaber sie von Hand aufhebt.
_BROKER_ORDERS_V11 = """
CREATE TABLE broker_orders (
    client_order_id TEXT PRIMARY KEY,
    account         TEXT NOT NULL,
    ticker          TEXT NOT NULL,
    side            TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    quantity        TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN (
        'pending', 'lost', 'open', 'partially_filled', 'filled', 'rejected', 'cancelled'
    )),
    filled_quantity TEXT NOT NULL DEFAULT '0',
    avg_price       TEXT,
    reason          TEXT NOT NULL DEFAULT '',
    broker_order_id TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX broker_orders_account ON broker_orders (account, created_at);

CREATE TABLE broker_shutdown (
    account       TEXT PRIMARY KEY,
    triggered_at  TEXT NOT NULL,
    account_value TEXT NOT NULL,
    deposit       TEXT NOT NULL
);
"""

# Test auf dem Paper-Konto (finance_ai/pilot/, docs/PILOT.md).
# `pilot_konten`: Konto beim Broker und der Testlauf, dessen Hauptportfolio dort
# gehandelt wird. `hoechststand` ist der höchste gemeldete Kontowert,
# `warnstufe` die letzte gemeldete Stufe (0, 10 oder 20 %). `halted_at`: nach
# einer Abweichung im Bestand angehalten, bis jemand sie von Hand klärt.
# `pilot_laeufe`: was der Pilot je Lauf gesehen und getan hat.
# `pilot_orders`: Orders, die nie zum Broker gehen.
# `meldungen`: Postausgang für Mail und Push (meldungen.py).
_PILOT_V12 = """
CREATE TABLE pilot_konten (
    account      TEXT PRIMARY KEY,
    test_run     TEXT NOT NULL UNIQUE REFERENCES test_runs(id),
    adapter      TEXT NOT NULL,
    deposit      TEXT NOT NULL,
    max_loss     TEXT NOT NULL,
    started_at   TEXT NOT NULL,
    hoechststand TEXT NOT NULL,
    warnstufe    INTEGER NOT NULL DEFAULT 0,
    halted_at    TEXT,
    halt_reason  TEXT
);
CREATE TABLE pilot_laeufe (
    account   TEXT NOT NULL REFERENCES pilot_konten(account),
    at        TEXT NOT NULL,
    wert      TEXT,
    cash      TEXT,
    abgleich  TEXT,
    gesendet  INTEGER NOT NULL,
    hinweise  TEXT,
    fehler    TEXT,
    PRIMARY KEY (account, at)
);
CREATE TABLE pilot_orders (
    order_id TEXT PRIMARY KEY REFERENCES orders(id),
    account  TEXT NOT NULL REFERENCES pilot_konten(account),
    ergebnis TEXT NOT NULL CHECK (ergebnis IN ('verfallen', 'entfaellt')),
    grund    TEXT NOT NULL,
    at       TEXT NOT NULL
);
CREATE TABLE meldungen (
    id         INTEGER PRIMARY KEY,
    account    TEXT NOT NULL,
    key        TEXT NOT NULL,
    kanal      TEXT NOT NULL CHECK (kanal IN ('mail', 'push')),
    betreff    TEXT NOT NULL,
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    sent_at    TEXT,
    versuche   INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    UNIQUE (account, key, kanal)
);
"""

# Einordnung der Marktlage je Berechnung (regime/check.py). Rein beobachtend,
# keine Order hängt daran. `werte` hält Decimal als Text, `basisraten` nur die
# Klassennamen der Fixture, `plan` die Präregistrierung, nach der gerechnet wurde.
# `historisch` = 1: Rückblick von Hand (`check --at`), keine Beobachtung des Laufs.
_REGIME_SNAPSHOTS_V13 = """
CREATE TABLE regime_snapshots (
    id                  INTEGER PRIMARY KEY,
    at                  TEXT NOT NULL,
    regime              TEXT NOT NULL CHECK (regime IN
                        ('rezessionsrisiko', 'inflation', 'straffung', 'normal', 'unbekannt')),
    gruende             TEXT NOT NULL,
    werte               TEXT NOT NULL,
    verstaerker_aktiv   INTEGER NOT NULL,
    verstaerker_messbar INTEGER NOT NULL,
    basisraten          TEXT NOT NULL,
    quellen             TEXT NOT NULL,
    plan                TEXT NOT NULL,
    historisch          INTEGER NOT NULL DEFAULT 0 CHECK (historisch IN (0, 1))
);
CREATE INDEX regime_snapshots_at ON regime_snapshots (historisch, at);
"""

MIGRATIONS: tuple[str, ...] = (
    _SCHEMA_V1, _TEST_RUNS_V2, _TAGS_V3, _INSIDER_TRADES_V4, _CODE_RULES_V5,
    _OPERATION_RUNS_V6, _BUG_FIXES_V7, _INSIDER_HISTORY_QUARTERS_V8,
    _INSIDER_HISTORY_DAYS_V9, _PRICE_ADJUSTMENTS_V10,
    _BROKER_ORDERS_V11, _PILOT_V12, _REGIME_SNAPSHOTS_V13,
)


class SchemaTooNewError(RuntimeError):
    """Die Datenbank wurde von einer neueren Programmversion geschrieben."""


def connect(
    path: str | PathLike[str] = ":memory:",
    backup_dir: str | PathLike[str] | None = None,
    now: datetime | None = None,
) -> sqlite3.Connection:
    """Öffnet die Datenbank und bringt ihr Schema auf den neuesten Stand.

    Stehen Migrationen an und enthält die Datei schon Tabellen, wird vorher
    eine Sicherungskopie angelegt: in `backup_dir`, sonst im Ordner `backups`
    neben der Datenbank.
    """
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        if pending_migrations(conn) and _has_tables(conn) and str(path) != ":memory:":
            target = Path(backup_dir) if backup_dir is not None else Path(path).parent / "backups"
            backup(conn, target, "vor_migration", now or datetime.now(UTC))
        migrate(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def pending_migrations(conn: sqlite3.Connection) -> range:
    """Nummern der Migrationen, die in dieser Datenbank noch fehlen."""
    version = schema_version(conn)
    if version > len(MIGRATIONS):
        raise SchemaTooNewError(
            f"Datenbank hat Schema-Version {version}, dieses Programm kennt nur bis "
            f"{len(MIGRATIONS)}. Programm aktualisieren, nicht die Datenbank."
        )
    return range(version + 1, len(MIGRATIONS) + 1)


def migrate(conn: sqlite3.Connection) -> None:
    """Führt die fehlenden Migrationen aus, jede in einer eigenen Transaktion.

    Schlägt eine Migration fehl, bleibt die Datenbank auf dem Stand davor.
    """
    for number in pending_migrations(conn):
        script = f"BEGIN;\n{MIGRATIONS[number - 1]}\nPRAGMA user_version = {number};\nCOMMIT;"
        try:
            conn.executescript(script)
        except BaseException:
            if conn.in_transaction:
                conn.rollback()
            raise


def _has_tables(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' LIMIT 1").fetchone() is not None


def save_signal(conn: sqlite3.Connection, signal: Signal) -> None:
    with conn:
        conn.execute(f"INSERT INTO signals {_SIGNAL_COLUMNS}", _signal_row(signal))


def save_new_signals(conn: sqlite3.Connection, signals: Iterable[Signal]) -> int:
    """Speichert nur Signale, deren ID noch fehlt. Gibt die Anzahl neuer Signale zurück.

    So kann ein Experte denselben Tag mehrmals abrufen, ohne doppelte Signale.
    Ein schon gespeichertes Signal bleibt unverändert, auch sein `created_at`.
    """
    with conn:
        before = conn.total_changes
        conn.executemany(
            f"INSERT OR IGNORE INTO signals {_SIGNAL_COLUMNS}",
            [_signal_row(signal) for signal in signals],
        )
        return conn.total_changes - before


_SIGNAL_COLUMNS = (
    "(id, expert, ticker, side, source_url, summary, observed_at, created_at, confidence, tags) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)


def _signal_row(signal: Signal) -> tuple:
    return (
        signal.id,
        signal.expert,
        signal.ticker,
        signal.side.value,
        signal.source_url,
        signal.summary,
        to_db_time(signal.observed_at),
        to_db_time(signal.created_at),
        signal.confidence,
        json.dumps(sorted(signal.tags)),
    )


def get_signal(conn: sqlite3.Connection, signal_id: str) -> Signal | None:
    row = conn.execute("SELECT * FROM signals WHERE id = ?", (signal_id,)).fetchone()
    return _signal_from_row(row) if row else None


def list_signals(conn: sqlite3.Connection, expert: str | None = None) -> list[Signal]:
    """Alle Signale, optional nur eines Experten, nach Erzeugungszeit sortiert."""
    if expert is None:
        rows = conn.execute("SELECT * FROM signals ORDER BY created_at, rowid")
    else:
        rows = conn.execute(
            "SELECT * FROM signals WHERE expert = ? ORDER BY created_at, rowid", (expert,)
        )
    return [_signal_from_row(row) for row in rows]


def save_order(conn: sqlite3.Connection, order: Order) -> None:
    """Speichert die Order samt Verweisen. Alle Signale müssen schon gespeichert sein."""
    with conn:
        _insert_order(conn, order)


def _insert_order(conn: sqlite3.Connection, order: Order) -> None:
    conn.execute(
        "INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            order.id,
            order.portfolio,
            order.ticker,
            order.side.value,
            str(order.quantity),
            to_db_time(order.created_at),
            order.rationale,
        ),
    )
    conn.executemany(
        "INSERT INTO order_signals VALUES (?, ?, ?)",
        [(order.id, signal_id, i) for i, signal_id in enumerate(order.signal_ids)],
    )


def get_order(conn: sqlite3.Connection, order_id: str) -> Order | None:
    row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    return _order_from_row(conn, row) if row else None


def list_orders(conn: sqlite3.Connection, portfolio: str | None = None) -> list[Order]:
    """Alle Orders, optional nur eines Portfolios, nach Erzeugungszeit sortiert."""
    if portfolio is None:
        rows = conn.execute("SELECT * FROM orders ORDER BY created_at, rowid").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM orders WHERE portfolio = ? ORDER BY created_at, rowid", (portfolio,)
        ).fetchall()
    return [_order_from_row(conn, row) for row in rows]


def pending_signals(
    conn: sqlite3.Connection,
    portfolio: str,
    until: datetime,
    expert: str | None = None,
    *,
    experts: Iterable[str] | None = None,
    since: datetime | None = None,
) -> list[Signal]:
    """Signale bis `until`, über die für dieses Portfolio noch nicht entschieden wurde.

    `expert` oder `experts` beschränken auf bestimmte Experten, `since` auf
    Signale ab diesem Zeitpunkt (Beginn eines Testlaufs).
    """
    query = (
        "SELECT * FROM signals WHERE created_at <= ? AND id NOT IN "
        "(SELECT signal_id FROM decisions WHERE portfolio = ?)"
    )
    params: list = [to_db_time(until), portfolio]
    if expert is not None and experts is not None:
        raise ValueError("expert oder experts angeben, nicht beides")
    if expert is not None:
        experts = (expert,)
    if experts is not None:
        names = sorted(set(experts))
        if not names:
            return []
        query += f" AND expert IN ({', '.join('?' * len(names))})"
        params.extend(names)
    if since is not None:
        query += " AND created_at >= ?"
        params.append(to_db_time(since))
    rows = conn.execute(query + " ORDER BY created_at, rowid", params)
    return [_signal_from_row(row) for row in rows]


def save_decision(
    conn: sqlite3.Connection,
    portfolio: str,
    decided_at: datetime,
    orders: Iterable[Order],
    outcomes: Iterable[tuple[str, str | None, str]],
) -> None:
    """Speichert Orders und Entscheidungen atomar.

    `outcomes` enthält je Signal (signal_id, order_id oder None, Grund).
    """
    with conn:
        for order in orders:
            _insert_order(conn, order)
        conn.executemany(
            "INSERT INTO decisions VALUES (?, ?, ?, ?, ?)",
            [
                (signal_id, portfolio, to_db_time(decided_at), order_id, reason)
                for signal_id, order_id, reason in outcomes
            ],
        )


def list_decisions(conn: sqlite3.Connection, portfolio: str) -> list[sqlite3.Row]:
    """Alle Entscheidungen eines Portfolios mit Signal, für Briefing und Dashboard."""
    return conn.execute(
        """
        SELECT d.signal_id, d.decided_at, d.order_id, d.reason, s.expert, s.ticker, s.summary,
               s.source_url
        FROM decisions d JOIN signals s ON s.id = d.signal_id
        WHERE d.portfolio = ? ORDER BY d.decided_at, s.ticker, d.signal_id
        """,
        (portfolio,),
    ).fetchall()


def _order_from_row(conn: sqlite3.Connection, row: sqlite3.Row) -> Order:
    order_id = row["id"]
    signal_ids = tuple(
        r["signal_id"]
        for r in conn.execute(
            "SELECT signal_id FROM order_signals WHERE order_id = ? ORDER BY position",
            (order_id,),
        )
    )
    return Order(
        portfolio=row["portfolio"],
        ticker=row["ticker"],
        side=Side(row["side"]),
        quantity=Decimal(row["quantity"]),
        created_at=from_db_time(row["created_at"]),
        signal_ids=signal_ids,
        rationale=row["rationale"],
        id=row["id"],
    )


def save_position(conn: sqlite3.Connection, position: Position) -> None:
    """Legt die Position an oder überschreibt den bisherigen Bestand."""
    with conn:
        conn.execute(
            """
            INSERT INTO positions VALUES (?, ?, ?, ?)
            ON CONFLICT (portfolio, ticker)
            DO UPDATE SET quantity = excluded.quantity, avg_price = excluded.avg_price
            """,
            (position.portfolio, position.ticker, str(position.quantity), str(position.avg_price)),
        )


def delete_position(conn: sqlite3.Connection, portfolio: str, ticker: str) -> None:
    """Entfernt eine Position, z. B. nach vollständigem Verkauf."""
    with conn:
        conn.execute(
            "DELETE FROM positions WHERE portfolio = ? AND ticker = ?",
            (portfolio, ticker.strip().upper()),
        )


def get_positions(conn: sqlite3.Connection, portfolio: str) -> list[Position]:
    rows = conn.execute(
        "SELECT * FROM positions WHERE portfolio = ? ORDER BY ticker", (portfolio,)
    )
    return [
        Position(
            portfolio=row["portfolio"],
            ticker=row["ticker"],
            quantity=Decimal(row["quantity"]),
            avg_price=Decimal(row["avg_price"]),
        )
        for row in rows
    ]


def _signal_from_row(row: sqlite3.Row) -> Signal:
    return Signal(
        expert=row["expert"],
        ticker=row["ticker"],
        side=Side(row["side"]),
        source_url=row["source_url"],
        summary=row["summary"],
        observed_at=from_db_time(row["observed_at"]),
        created_at=from_db_time(row["created_at"]),
        confidence=row["confidence"],
        id=row["id"],
        tags=frozenset(json.loads(row["tags"])),
    )


def to_db_time(value: datetime) -> str:
    # Immer UTC, damit ORDER BY auf dem Text chronologisch sortiert.
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def from_db_time(value: str) -> datetime:
    return datetime.fromisoformat(value)
