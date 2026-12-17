"""Tests: Der Lauf entscheidet zur Zeit nach seinem Scan.

Ein Experte stempelt `created_at` mit der Uhr, wenn er die Meldung liest. Nähme
die Entscheidung die Zeit vom Beginn des Laufs, sähe sie diese Signale erst im
nächsten Lauf. Stempelte man die Signale auf den Beginn zurück, kaufte die
Simulation womöglich zu einem Kurs, bevor das System die Meldung gelesen hatte:
Ein Scan, der Lücken aus den Tagesindizes füllt, dauert mehr als eine
halbe Stunde.
"""

from dataclasses import replace
from datetime import timedelta

from test_betrieb import HOUR, db, fetcher  # noqa: F401
from test_decision import T0, sig

from finance_ai import betrieb
from finance_ai.core import storage
from finance_ai.paper_trading.market_data import CachedPriceSource

MOMENT = timedelta(milliseconds=400)


class Clock:
    """Uhr, die der Scan vorstellt, so wie ein echter Scan Zeit braucht."""

    def __init__(self, at):
        self.at = at

    def __call__(self):
        return self.at


def run(conn, test_run, backups, signals, takes=MOMENT, at=T0):
    clock = Clock(at)

    def scan(since, now):
        clock.at = now + takes
        return [replace(s, created_at=min(s.created_at, clock.at)) for s in signals]

    prices = CachedPriceSource(conn, fetcher, clock=clock)
    return betrieb.run_once(conn, test_run, scan, prices, lambda _: None, backups, clock=clock)


def read_at(created, observed=T0 - HOUR, ticker="AAA"):
    """Ein Signal, wie es der Scan im Betrieb liefert: gestempelt mit der Uhr des Experten."""
    return replace(sig(ticker), observed_at=observed, created_at=created)


def decided(conn):
    return {row[0] for row in conn.execute("SELECT signal_id FROM decisions")}


def orders(conn, test_run):
    return storage.list_orders(conn, test_run.portfolio(test_run.portfolios[0]))


def test_run_decides_on_a_signal_its_scan_just_read(db):
    conn, test_run, backups = db
    signal = read_at(T0 + MOMENT / 2)

    result = run(conn, test_run, backups, [signal])

    assert result.new_signals == 1
    assert decided(conn) == {signal.id}
    assert result.orders >= 1


def test_signal_keeps_the_time_it_was_read(db):
    conn, test_run, backups = db
    signal = read_at(T0 + MOMENT / 2)

    run(conn, test_run, backups, [signal])

    assert storage.get_signal(conn, signal.id).created_at == T0 + MOMENT / 2


def test_order_is_not_older_than_the_end_of_a_long_scan(db):
    """Sonst führte die Simulation den Kauf aus, bevor die Meldung gelesen war."""
    conn, test_run, backups = db
    signal = read_at(T0 + timedelta(minutes=39))

    run(conn, test_run, backups, [signal], takes=timedelta(minutes=40))

    bought = orders(conn, test_run)
    assert bought and all(o.created_at == T0 + timedelta(minutes=40) for o in bought)


def test_filing_published_during_the_scan_is_decided_in_the_same_run(db):
    """Gelesen vor der Entscheidung, also kein Blick in die Zukunft."""
    conn, test_run, backups = db
    late = read_at(T0 + 2 * MOMENT, observed=T0 + MOMENT)

    run(conn, test_run, backups, [late], takes=3 * MOMENT)

    assert decided(conn) == {late.id}


def test_log_keeps_the_start_of_the_run_and_the_scan_window(db):
    conn, test_run, backups = db

    result = run(conn, test_run, backups, [], takes=timedelta(minutes=40))

    assert result.started_at == T0
    assert result.scan_until == T0
