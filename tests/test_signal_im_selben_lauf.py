"""Tests: Der Lauf entscheidet über die Signale, die sein eigener Scan gerade gefunden hat.

Der Lauf nimmt seine Zeit einmal am Anfang. Ein Experte stempelt `created_at`
mit der Uhr, wenn er die Meldung liest, also Sekundenbruchteile später. Ohne
Korrektur sähe die Entscheidung („Signale bis zum Beginn des Laufs“) das Signal
erst im nächsten Lauf, eine Stunde später.
"""

from dataclasses import replace
from datetime import timedelta

from test_betrieb import HOUR, db, once  # noqa: F401
from test_decision import T0, sig

from finance_ai.core import storage

MOMENT = timedelta(milliseconds=400)


def found_at(created, observed=T0 - HOUR, ticker="AAA"):
    """Ein Signal, wie es der Scan im Betrieb liefert: gestempelt mit der Uhr des Experten."""
    return replace(sig(ticker), observed_at=observed, created_at=created)


def decided(conn):
    return {row[0] for row in conn.execute("SELECT signal_id FROM decisions")}


def test_run_decides_on_a_signal_its_scan_stamped_a_moment_later(db):
    conn, run, backups = db
    signal = found_at(T0 + MOMENT)

    result = once(conn, run, backups, lambda since, now: [signal])

    assert result.new_signals == 1
    assert decided(conn) == {signal.id}
    assert result.orders >= 1


def test_signal_found_in_a_run_counts_as_created_when_the_run_began(db):
    conn, run, backups = db
    signal = found_at(T0 + MOMENT)

    once(conn, run, backups, lambda since, now: [signal])

    assert storage.get_signal(conn, signal.id).created_at == T0


def test_signal_stamped_before_the_run_keeps_its_time(db):
    conn, run, backups = db
    signal = found_at(T0 - timedelta(minutes=20))

    once(conn, run, backups, lambda since, now: [signal])

    assert storage.get_signal(conn, signal.id).created_at == T0 - timedelta(minutes=20)


def test_filing_published_after_the_run_began_waits_for_the_next_run(db):
    """Zum Beginn des Laufs gab es die Meldung noch nicht. Über sie entscheidet der nächste."""
    conn, run, backups = db
    late = found_at(T0 + 2 * MOMENT, observed=T0 + MOMENT)

    first = once(conn, run, backups, lambda since, now: [late])

    assert first.ok and first.new_signals == 1
    assert storage.get_signal(conn, late.id) == late
    assert decided(conn) == set()

    once(conn, run, backups, lambda since, now: [], at=T0 + HOUR)

    assert decided(conn) == {late.id}


def test_late_filing_does_not_hold_back_the_others(db):
    conn, run, backups = db
    late = found_at(T0 + 2 * MOMENT, observed=T0 + MOMENT, ticker="BBB")
    signal = found_at(T0 + MOMENT)

    once(conn, run, backups, lambda since, now: [late, signal])

    assert decided(conn) == {signal.id}
