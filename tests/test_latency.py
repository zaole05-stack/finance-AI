"""Tests für die Latenz-Messung am SEC-Atom-Feed (docs/plans/2026-12-06-latenz-messung.md)."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from finance_ai.paper_trading.market_data import Bar
from finance_ai.data.sec_edgar import (
    EASTERN,
    FeedEntry,
    FilingRef,
    parse_current_feed,
    parse_form4_index,
    parse_submission,
)
from finance_ai.core.storage import to_db_time
from finance_ai.latency.analysis import (
    Outcome,
    Verdict,
    backlog,
    bootstrap_mean_ci,
    hurdle,
    in_session,
    outcome,
    render_report,
    verdict,
    weekly_counts,
)
from finance_ai.latency.minute_prices import (
    MINUTE,
    bars_with_trades,
    download_day,
    fetch_yahoo_minutes,
    load_bars,
    save_bars,
)
from finance_ai.latency.poll import FeedResult, Recorder, poll_once, run
from finance_ai.latency.sightings import (
    Sighting,
    classify,
    connect,
    known_accessions,
    list_sightings,
    new_entries,
    save_sighting,
)

FIXTURES = Path(__file__).parent / "fixtures" / "edgar"
ALDX = "0001193125-26-473131"  # CEO kauft ~243.000 USD, erfüllt die Regeln
CBK = "0000898432-26-000808"  # Kauf unter 25.000 USD
SEEN = datetime(2026, 11, 24, 12, 0, 5, tzinfo=UTC)
ATOM = (FIXTURES / "current_form4_20261126.atom").read_text(encoding="iso-8859-1")
N_ATOM = len(parse_current_feed(ATOM).entries)


def index_refs() -> dict[str, FilingRef]:
    text = (FIXTURES / "form.20261124.idx").read_text(encoding="utf-8")
    return {ref.accession: ref for ref in parse_form4_index(text)}


def ref_for(accession: str) -> FilingRef:
    return index_refs()[accession]


def filing(accession: str):
    text = (FIXTURES / f"{accession}.txt").read_text(encoding="utf-8")
    return parse_submission(ref_for(accession), text)


# --- Aufgabe 1: Sichtungen ----------------------------------------------------------


def test_new_entries_skips_known():
    page = parse_current_feed(ATOM)
    first = page.entries[0].ref.accession
    assert first not in {e.ref.accession for e in new_entries(page, {first})}
    assert len(new_entries(page, set())) == len(page.entries)


def test_classify_signal_filing():
    s = classify(FeedEntry(ref_for(ALDX), SEEN), SEEN, filing(ALDX))
    assert s.passes_rules and s.is_p_buy and s.ticker == "ALDX"
    assert s.accepted_at == datetime(2026, 11, 24, 6, 58, 32, tzinfo=EASTERN)


def test_classify_small_buy_is_p_buy_but_no_signal():
    s = classify(FeedEntry(ref_for(CBK), SEEN), SEEN, filing(CBK))
    assert s.is_p_buy and not s.passes_rules


def test_classify_failed_fetch_keeps_error():
    s = classify(FeedEntry(ref_for(ALDX), SEEN), SEEN, None, error="404")
    assert s.error == "404" and s.accepted_at is None and not s.passes_rules


def test_classify_broken_xml_keeps_acceptance_and_error():
    broken = replace(filing(ALDX), xml="<ownershipDocument><kaputt")
    s = classify(FeedEntry(ref_for(ALDX), SEEN), SEEN, broken)
    assert s.error.startswith("XML nicht lesbar") and s.accepted_at is not None
    assert not s.passes_rules and not s.is_p_buy


def test_save_and_list_roundtrip_is_idempotent():
    conn = connect()
    s = classify(FeedEntry(ref_for(ALDX), SEEN), SEEN, filing(ALDX))
    save_sighting(conn, s)
    save_sighting(conn, s)
    assert list_sightings(conn) == [s]
    assert known_accessions(conn) == {ALDX}


# --- Aufgabe 2: Poller --------------------------------------------------------------


class FakeClient:
    """Liefert den Feed für getcurrent-URLs und `.txt`-Meldungen nach Accession."""

    def __init__(self, feed: str, filings: dict[str, str]):
        self.feed = feed
        self.filings = filings
        self.calls = 0

    def get(self, url: str) -> str | None:
        self.calls += 1
        if "getcurrent" in url:
            return self.feed
        return next((text for acc, text in self.filings.items() if url.endswith(f"{acc}.txt")), None)


class FixedClock:
    def __init__(self, now: datetime):
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class StepClock:
    """Jeder Aufruf liefert einen um `step` späteren Zeitpunkt."""

    def __init__(self, start: datetime, step: timedelta):
        self.next, self.step = start, step

    def __call__(self) -> datetime:
        now, self.next = self.next, self.next + self.step
        return now


def old_sighting(accession: str) -> Sighting:
    return Sighting(accession, "1", SEEN, SEEN, None, None, False, False, "alt")


def test_poll_once_records_new_form4_with_seen_time():
    conn = connect()
    clock = StepClock(SEEN, step=timedelta(seconds=1))  # jeder Aufruf 1 s später
    n = poll_once(FakeClient(feed=ATOM, filings={}), conn, clock)
    assert n == len(parse_current_feed(ATOM).entries)
    # seen_at ist der Zeitpunkt direkt nach dem Feed-Abruf, für alle Einträge gleich
    assert {s.seen_at for s in list_sightings(conn)} == {SEEN}


def test_poll_once_second_call_fetches_nothing_new():
    conn, client = connect(), FakeClient(feed=ATOM, filings={})
    poll_once(client, conn, FixedClock(SEEN))
    before = client.calls
    assert poll_once(client, conn, FixedClock(SEEN)) == 0
    assert client.calls == before + 1  # nur der Feed


def test_poll_once_failed_filing_is_stored_once_and_not_retried():
    conn, client = connect(), FakeClient(feed=ATOM, filings={})  # .txt → None (404)
    poll_once(client, conn, FixedClock(SEEN))
    assert all(s.error for s in list_sightings(conn))
    assert poll_once(client, conn, FixedClock(SEEN)) == 0


def test_poll_once_fetch_exception_is_stored_as_error():
    class Broken(FakeClient):
        def get(self, url):
            if "getcurrent" in url:
                return self.feed
            raise OSError("Verbindung abgebrochen")

    conn = connect()
    poll_once(Broken(feed=ATOM, filings={}), conn, FixedClock(SEEN))
    assert all("Verbindung abgebrochen" in s.error for s in list_sightings(conn))


def test_poll_once_incomplete_read_is_stored_as_error():
    import http.client

    class Cut(FakeClient):
        def get(self, url):
            if "getcurrent" in url:
                return self.feed
            raise http.client.IncompleteRead(b"abc")

    conn = connect()
    poll_once(Cut(feed=ATOM, filings={}), conn, FixedClock(SEEN))
    assert all(s.error for s in list_sightings(conn))


def test_run_survives_truncated_feed_response():
    class Truncated(FakeClient):
        def get(self, url):
            if "getcurrent" in url and self.calls == 0:
                self.calls += 1
                return "<feed><entry>"  # abgeschnittene Antwort
            return super().get(url)

    conn, client = connect(), Truncated(feed=ATOM, filings={})
    run_until(conn, [client], client, lambda: len(list_sightings(conn)) == N_ATOM)
    assert len(list_sightings(conn)) == N_ATOM
    assert polls(conn)[0][2].startswith("ValueError")


def polls(conn):
    return conn.execute("SELECT started_at, duration_s, status, new_entries FROM polls").fetchall()


def test_poll_once_records_poll_with_status_and_new_entries():
    conn = connect()
    n = poll_once(FakeClient(feed=ATOM, filings={}), conn, FixedClock(SEEN))
    [(started, duration, status, new)] = polls(conn)
    assert (status, new) == ("ok", n)
    assert duration >= 0 and started <= to_db_time(SEEN)


def test_truncated_feed_is_recorded_as_failed_poll():
    conn = connect()
    assert poll_once(FakeClient(feed="<feed><entry>", filings={}), conn, FixedClock(SEEN)) == 0
    assert polls(conn)[0][2].startswith("ValueError")


def test_recorder_records_fetch_error_of_feed():
    conn = connect()
    fresh = Recorder(conn).feed(FeedResult(SEEN, 2.0, None, "TimeoutError: timed out"))
    assert fresh == []
    assert polls(conn)[0][1:] == (2.0, "TimeoutError: timed out", 0)


def test_recorder_hands_out_each_entry_once_while_in_flight():
    conn = connect()
    recorder = Recorder(conn)
    first = recorder.feed(FeedResult(SEEN, 0.1, ATOM, None))
    assert len(first) == len(parse_current_feed(ATOM).entries)
    assert {seen for _, seen in first} == {SEEN}
    assert recorder.feed(FeedResult(SEEN, 0.1, ATOM, None)) == []  # .txt noch nicht geladen


def test_recorder_checks_gaps_only_after_first_successful_page():
    conn = connect()
    save_sighting(conn, old_sighting("0000000000-26-000001"))
    recorder = Recorder(conn)
    recorder.feed(FeedResult(SEEN, 0.1, None, "TimeoutError"))
    recorder.feed(FeedResult(SEEN, 0.1, ATOM, None))  # erste gelesene Seite: Rückstand, keine Lücke
    assert conn.execute("SELECT COUNT(*) FROM gaps").fetchone()[0] == 0


def test_gap_is_recorded_when_no_known_entry_on_page():
    conn = connect()
    save_sighting(conn, old_sighting("0000000000-26-000001"))
    poll_once(FakeClient(feed=ATOM, filings={}), conn, FixedClock(SEEN))
    assert conn.execute("SELECT COUNT(*) FROM gaps").fetchone()[0] == 1


def test_no_gap_when_page_overlaps_known():
    conn, client = connect(), FakeClient(feed=ATOM, filings={})
    poll_once(client, conn, FixedClock(SEEN))
    poll_once(client, conn, FixedClock(SEEN))
    assert conn.execute("SELECT COUNT(*) FROM gaps").fetchone()[0] == 0


def run_until(conn, feed_clients, filing_client, done, interval=0.01, limit=5.0, offset=0.0):
    """Startet `run`, bis `done()` zutrifft oder `limit` Sekunden um sind."""
    import time as _time

    deadline = _time.monotonic() + limit
    run(conn, feed_clients, filing_client, interval, FixedClock(SEEN),
        stop=lambda: done() or _time.monotonic() > deadline,
        measure_offset=lambda: timedelta(seconds=offset))


class SlowClient(FakeClient):
    """Feed sofort, jede `.txt` (oder jeder Feed-Abruf) mit Verzögerung."""

    def __init__(self, feed, delay, slow_feed=False):
        super().__init__(feed=feed, filings={})
        self.delay, self.slow_feed = delay, slow_feed

    def get(self, url):
        import time as _time

        if self.slow_feed or "getcurrent" not in url:
            _time.sleep(self.delay)
        return super().get(url)


def test_run_refuses_to_start_with_clock_off_by_more_than_two_seconds():
    client = FakeClient(feed=ATOM, filings={})
    with pytest.raises(RuntimeError, match="Uhr"):
        run(connect(), [client], client, 1.0, FixedClock(SEEN),
            stop=lambda: True, measure_offset=lambda: timedelta(seconds=3))


def test_run_records_clock_offset_and_collects_all_sightings():
    conn, client = connect(), FakeClient(feed=ATOM, filings={})
    run_until(conn, [client], client, lambda: len(list_sightings(conn)) == N_ATOM, offset=-0.4)
    assert conn.execute("SELECT clock_offset_s FROM runs").fetchone()[0] == -0.4
    assert len(list_sightings(conn)) == N_ATOM


def test_run_first_poll_does_not_count_gap_from_previous_session():
    conn = connect()
    save_sighting(conn, old_sighting("0000000000-26-000001"))  # Meldung vom Vortag
    client = FakeClient(feed=ATOM, filings={})
    run_until(conn, [client], client, lambda: len(list_sightings(conn)) == N_ATOM + 1)
    assert conn.execute("SELECT COUNT(*) FROM gaps").fetchone()[0] == 0


def test_run_slow_filing_downloads_do_not_hold_up_feed_polls():
    conn = connect()
    feed, filings = FakeClient(feed=ATOM, filings={}), SlowClient(ATOM, delay=0.2)
    run_until(conn, [feed], filings, lambda: False, interval=0.05, limit=0.6)
    assert len(polls(conn)) >= 5  # nacheinander wäre es ein einziger Abruf


def test_run_keeps_polling_while_other_feed_request_hangs():
    conn = connect()
    hanging, fast = SlowClient(ATOM, delay=1.0, slow_feed=True), FakeClient(feed=ATOM, filings={})
    run_until(conn, [hanging, fast], fast, lambda: False, interval=0.05, limit=0.6)
    assert len(polls(conn)) >= 4


# --- Aufgabe 3: Minutenkurse --------------------------------------------------------


NOV24 = {"start": date(2026, 11, 24), "end": date(2026, 11, 24)}
DEC7_11 = {"start": date(2026, 12, 7), "end": date(2026, 12, 11)}


def et(*args) -> datetime:
    return datetime(*args, tzinfo=EASTERN)


def sighting(ticker: str, accepted: datetime, seen: datetime | None = None,
             passes_rules: bool = True, is_p_buy: bool = True, error: str | None = None,
             accession: str | None = None) -> Sighting:
    seen = seen or accepted + timedelta(seconds=5)
    return Sighting(accession or f"{ticker}-{accepted.isoformat()}", "1", accepted, seen,
                    accepted, ticker, is_p_buy, passes_rules, error)


def bar(ticker: str, start: datetime, open_: str, close: str) -> Bar:
    return Bar(ticker, start, start + MINUTE, Decimal(open_), Decimal(close))


def test_download_day_stores_bars_only_for_tickers_seen_that_day():
    conn = connect()
    save_sighting(conn, sighting("ALDX", accepted=et(2026, 11, 24, 10, 0)))
    save_sighting(conn, sighting("OTHER", accepted=et(2026, 11, 25, 10, 0)))
    calls = []

    def fetch(t, s, e):
        calls.append((t, s, e))
        return [bar("ALDX", et(2026, 11, 24, 10, 0), "1.00", "1.01")]

    assert download_day(conn, date(2026, 11, 24), fetch) == {"ALDX": 1}
    assert calls == [("ALDX", et(2026, 11, 24, 9, 30), et(2026, 11, 24, 16, 0))]
    assert load_bars(conn, "ALDX", date(2026, 11, 24))[0].close == Decimal("1.01")


def test_download_day_records_fetch_error_and_continues():
    conn = connect()
    for t in ("AAA", "BBB"):
        save_sighting(conn, sighting(t, accepted=et(2026, 11, 24, 10, 0)))

    def fetch(t, s, e):
        if t == "AAA":
            raise OSError("timeout")
        return [bar(t, et(2026, 11, 24, 10, 0), "1", "1")]

    result = download_day(conn, date(2026, 11, 24), fetch)
    assert "timeout" in result["AAA"] and result["BBB"] == 1


def test_download_day_skips_sightings_without_ticker():
    conn = connect()
    save_sighting(conn, replace(sighting("X", accepted=et(2026, 11, 24, 10, 0)), ticker=None))
    assert download_day(conn, date(2026, 11, 24), lambda t, s, e: []) == {}


def test_bars_with_trades_drops_minutes_without_volume():
    import pandas as pd

    index = pd.DatetimeIndex([et(2026, 11, 24, 10, 0), et(2026, 11, 24, 10, 1)])
    frame = pd.DataFrame({"Open": [1.0, 1.0], "Close": [1.0, 1.0], "Volume": [100, 0]}, index=index)
    assert [b.start for b in bars_with_trades("X", frame)] == [et(2026, 11, 24, 10, 0)]


def test_save_bars_overwrites_same_minute():
    conn = connect()
    save_bars(conn, [bar("X", et(2026, 11, 24, 10, 0), "1", "1")])
    save_bars(conn, [bar("X", et(2026, 11, 24, 10, 0), "1", "2")])
    assert [b.close for b in load_bars(conn, "X", date(2026, 11, 24))] == [Decimal("2")]


def test_load_bars_only_returns_that_day_sorted():
    conn = connect()
    save_bars(conn, [bar("X", et(2026, 11, 24, 10, 1), "1", "2"),
                     bar("X", et(2026, 11, 24, 10, 0), "1", "1"),
                     bar("X", et(2026, 11, 25, 10, 0), "1", "3")])
    assert [b.close for b in load_bars(conn, "X", date(2026, 11, 24))] == [Decimal("1"), Decimal("2")]


@pytest.mark.network
def test_yahoo_returns_minute_bars_for_spy_last_trading_day():
    today = datetime.now(EASTERN).date()
    day = today - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    start = datetime.combine(day, datetime.min.time(), EASTERN).replace(hour=9, minute=30)
    bars = fetch_yahoo_minutes("SPY", start, start.replace(hour=16, minute=0))
    assert len(bars) > 300 and all(b.end - b.start == MINUTE for b in bars)


# --- Aufgabe 4: Auswertung und Urteil -----------------------------------------------


def test_outcome_uses_last_close_before_accept_and_first_open_after_seen():
    s = sighting("X", accepted=et(2026, 11, 24, 10, 0, 30), seen=et(2026, 11, 24, 10, 0, 50))
    bars = [bar("X", et(2026, 11, 24, 9, 59), "1.00", "1.00"),    # endet 10:00 → Kurs vorher 1.00
            bar("X", et(2026, 11, 24, 10, 1), "1.02", "1.02"),    # erster Beginn ≥ seen → Einstieg
            bar("X", et(2026, 11, 24, 10, 30), "1.05", "1.0302")]  # endet 10:31 = Einstieg + 30 min
    o = outcome(s, bars)
    assert o.before == Decimal("0.02") and o.after == Decimal("0.01")


def test_outcome_exit_ignores_bars_after_horizon():
    s = sighting("X", accepted=et(2026, 11, 24, 10, 0), seen=et(2026, 11, 24, 10, 0, 5))
    bars = [bar("X", et(2026, 11, 24, 9, 59), "1", "1"), bar("X", et(2026, 11, 24, 10, 1), "1", "1"),
            bar("X", et(2026, 11, 24, 10, 28), "1", "1.1"), bar("X", et(2026, 11, 24, 10, 31), "1", "9")]
    assert outcome(s, bars).after == Decimal("0.1")


def test_outcome_none_when_nearest_bar_is_stale():
    s = sighting("X", accepted=et(2026, 11, 24, 10, 0), seen=et(2026, 11, 24, 10, 0, 5))
    bars = [bar("X", et(2026, 11, 24, 9, 40), "1", "1"), bar("X", et(2026, 11, 24, 10, 1), "1", "1"),
            bar("X", et(2026, 11, 24, 10, 30), "1", "1")]
    assert outcome(s, bars) is None  # Kurs vorher 19 min alt


def test_outcome_none_when_entry_bar_is_stale():
    s = sighting("X", accepted=et(2026, 11, 24, 10, 0), seen=et(2026, 11, 24, 10, 0, 5))
    bars = [bar("X", et(2026, 11, 24, 9, 59), "1", "1"), bar("X", et(2026, 11, 24, 10, 20), "1", "1"),
            bar("X", et(2026, 11, 24, 10, 49), "1", "1")]
    assert outcome(s, bars) is None  # erster Handel erst 15 min nach unserer Sichtung


def test_in_session_excludes_after_close_and_late_afternoon():
    assert not in_session(sighting("X", accepted=et(2026, 11, 24, 16, 5), seen=et(2026, 11, 24, 16, 5, 3)))
    assert not in_session(sighting("X", accepted=et(2026, 11, 24, 15, 40), seen=et(2026, 11, 24, 15, 40, 3)))
    assert not in_session(sighting("X", accepted=et(2026, 11, 24, 9, 20), seen=et(2026, 11, 24, 9, 31)))
    assert not in_session(replace(sighting("X", accepted=et(2026, 11, 24, 10, 0)), accepted_at=None))
    assert in_session(sighting("X", accepted=et(2026, 11, 24, 10, 0), seen=et(2026, 11, 24, 10, 0, 3)))


def test_in_session_respects_nyse_holidays_and_early_close():
    # 24.12.2026 Schluss 13:00 ET, 25.12.2026 geschlossen (NYSE-Kalender)
    assert not in_session(sighting("X", accepted=et(2026, 12, 24, 12, 40), seen=et(2026, 12, 24, 12, 40, 3)))
    assert in_session(sighting("X", accepted=et(2026, 12, 24, 12, 0), seen=et(2026, 12, 24, 12, 0, 3)))
    assert not in_session(sighting("X", accepted=et(2026, 12, 25, 10, 0), seen=et(2026, 12, 25, 10, 0, 3)))
    assert not in_session(sighting("X", accepted=et(2027, 1, 18, 10, 0), seen=et(2027, 1, 18, 10, 0, 3)))


def outcomes_with_after(values: list[float], days: int) -> list[Outcome]:
    return [
        Outcome(sighting("X", accepted=et(2026, 11, 2 + i % days, 10, 0), accession=f"A{i}"),
                Decimal(0), Decimal(str(v)))
        for i, v in enumerate(values)
    ]


def test_verdict_rules():
    h = Decimal("0.01")
    assert verdict(outcomes_with_after([0.03] * 29, days=10), h) == (Verdict.OFFEN, None)  # n < 30
    assert verdict(outcomes_with_after([0.03] * 40, days=10), h)[0] is Verdict.WEITER
    assert verdict(outcomes_with_after([0.0] * 40, days=10), h)[0] is Verdict.VERWORFEN
    assert verdict(outcomes_with_after([0.0, 0.03] * 20, days=10), h)[0] is Verdict.OFFEN


def test_hurdle_is_twice_the_slippage():
    assert hurdle() == Decimal("0.010")


def test_bootstrap_is_reproducible_and_draws_whole_days():
    by_day = {date(2026, 11, d): [float(d)] * 3 for d in range(2, 12)}
    assert bootstrap_mean_ci(by_day) == bootstrap_mean_ci(by_day)
    lo, hi = bootstrap_mean_ci(by_day)
    assert 2 <= lo < hi <= 11


def conn_with_mixed_sightings():
    conn = connect()
    conn.execute("INSERT INTO runs VALUES (?, ?)", (to_db_time(et(2026, 11, 24, 9, 25)), 0.2))
    conn.execute("INSERT INTO gaps VALUES (?, ?)", (to_db_time(et(2026, 11, 24, 12, 0)), 40))
    backlog = sighting("OLD", accepted=et(2026, 11, 23, 18, 0), seen=et(2026, 11, 24, 9, 25, 2))
    for s in (backlog,
              sighting("GOOD", accepted=et(2026, 11, 24, 10, 0), seen=et(2026, 11, 24, 10, 0, 5)),
              sighting("NOBARS", accepted=et(2026, 11, 24, 11, 0), seen=et(2026, 11, 24, 11, 0, 5)),
              sighting("LATE", accepted=et(2026, 11, 24, 17, 0), seen=et(2026, 11, 24, 17, 0, 5)),
              sighting("SMALL", accepted=et(2026, 11, 24, 10, 0), passes_rules=False),
              replace(sighting("ERR", accepted=et(2026, 11, 24, 10, 0)), accepted_at=None,
                      ticker=None, is_p_buy=False, passes_rules=False, error="404")):
        save_sighting(conn, s)
    save_bars(conn, [bar("GOOD", et(2026, 11, 24, 9, 59), "1.00", "1.00"),
                     bar("GOOD", et(2026, 11, 24, 10, 1), "1.02", "1.02"),
                     bar("GOOD", et(2026, 11, 24, 10, 30), "1.0302", "1.0302")])
    return conn


def test_backlog_is_the_first_poll_of_each_run():
    assert {s.ticker for s in backlog(conn_with_mixed_sightings())} == {"OLD"}


def test_report_counts_every_group():
    text = render_report(conn_with_mixed_sightings(), **NOV24)
    for label in ("Messgruppe", "ohne Kurs", "außerhalb der Handelszeit", "Rückstand beim Start",
                  "Lücken im Feed", "Abruffehler", "seen_at − accepted_at", "Uhr", "Urteil"):
        assert label in text, label
    assert "| Messgruppe mit Kurs | 1 |" in text
    assert "| Messgruppe ohne Kurs | 1 |" in text
    assert "| außerhalb der Handelszeit | 1 |" in text  # LATE
    assert "| Rückstand beim Start | 1 |" in text  # OLD, erster Abruf des Laufs
    assert "OFFEN" in text  # n = 1 < 30


def test_report_counts_polls_only_in_the_measuring_window():
    conn = connect()
    day1, day2 = datetime(2026, 12, 7, 15, 0, tzinfo=UTC), datetime(2026, 12, 8, 15, 0, tzinfo=UTC)  # 10:00 ET
    before, after = datetime(2026, 12, 4, 15, 0, tzinfo=UTC), datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
    with conn:
        conn.executemany("INSERT INTO polls VALUES (?, ?, ?, ?)", [
            (to_db_time(day1 + timedelta(seconds=1)), 0.1, "ok", 0),
            (to_db_time(day1 + timedelta(seconds=2)), 0.1, "ok", 0),
            (to_db_time(day1 + timedelta(seconds=3)), 2.0, "TimeoutError: timed out", 0),
            (to_db_time(day1 + timedelta(seconds=6)), 0.1, "ok", 0),
            (to_db_time(day2 + timedelta(seconds=1)), 0.3, "ok", 0),
            (to_db_time(before), 9.0, "HTTPError: 503", 0),  # vor dem Messzeitraum
            (to_db_time(after), 9.0, "HTTPError: 503", 0),  # nach dem Messzeitraum
        ])
    text = render_report(conn, start=date(2026, 12, 7), end=date(2026, 12, 8))
    assert "| Abrufe | 5 |" in text
    assert "| fehlgeschlagen | 1 (TimeoutError 1) |" in text
    assert "| Dauer | 0.1 s | 0.3 s | 2.0 s |" in text


def insert_polls(conn, run_start: datetime, offsets_status: list[tuple[float, str]]) -> None:
    """Ein Lauf ab `run_start`, Abrufe `offsets_status` = (Sekunden nach Start, Status), Dauer 0,1 s."""
    with conn:
        conn.execute("INSERT INTO runs VALUES (?, ?)", (to_db_time(run_start), 0.1))
        conn.executemany("INSERT INTO polls VALUES (?, ?, ?, ?)", [
            (to_db_time(run_start + timedelta(seconds=t)), 0.1, status, 0) for t, status in offsets_status
        ])


def session_polls(conn, day: date, every: float = 5, first: float = 0, last: float = 23400,
                  holes: tuple[tuple[float, float], ...] = (), run_start: datetime | None = None) -> None:
    """Ein Lauf am Handelstag `day`: Abrufe alle `every` s von 09:30 + `first` bis 09:30 + `last`.

    In `holes` (Sekunden nach 09:30, von, bis) scheitern die Abrufe.
    """
    open_ = et(day.year, day.month, day.day, 9, 30)
    offsets, t = [], first
    while t <= last:
        failed = any(lo <= t < hi for lo, hi in holes)
        offsets.append((t, "TimeoutError: timed out" if failed else "ok"))
        t += every
    start = run_start or open_ + timedelta(seconds=first)
    insert_polls(conn, start, [(o - (start - open_).total_seconds(), st) for o, st in offsets])


def test_poll_days_flag_only_blind_time():
    """Gestört: mehr als 5 min blind (Pausen über 10 s). Die Fehlerquote zählt nicht (Nachtrag 10.12.)."""
    from finance_ai.latency.analysis import poll_days

    conn = connect()
    # 07.12.: eine Lücke von 305 s (Ende zu Ende) -> gestört
    session_polls(conn, date(2026, 12, 7), holes=((1000, 1300),))
    # 08.12.: jeder zweite Abruf scheitert (50 %), keine Pause über 10 s -> ungestört
    session_polls(conn, date(2026, 12, 8), every=2.5, holes=tuple((t + 2.5, t + 5) for t in range(0, 23400, 5)))
    # 09.12.: Pausen von 9,9 s zählen noch nicht als blind -> ungestört
    session_polls(conn, date(2026, 12, 9), every=9.9)

    days = {d.day: d for d in poll_days(conn)}
    d7, d8, d9 = days[date(2026, 12, 7)], days[date(2026, 12, 8)], days[date(2026, 12, 9)]
    assert (d7.failed, d7.blind_s, d7.disturbed) == (60, pytest.approx(305), True)
    assert d8.failed / d8.polls == pytest.approx(0.5, abs=0.01)
    assert (d8.blind_s, d8.disturbed) == (0, False)
    assert (d9.failed, d9.blind_s, d9.disturbed) == (0, 0, False)
    assert d9.longest_pause_s == pytest.approx(9.9)


def test_poll_days_count_only_trading_hours():
    """Blind ist nur Zeit von 09:30 bis Börsenschluss ohne erfolgreichen Abruf (Nachtrag 13.12.)."""
    from finance_ai.latency.analysis import poll_days

    conn = connect()
    # 07.12.: Lauf ab 09:25, bis 09:31 nur Fehler -> blind nur 09:30 bis 09:31:00,1, nicht ab 09:25
    session_polls(conn, date(2026, 12, 7), first=-300, holes=((-300, 60),))
    # 08.12.: später Start um 12:13 -> der Vormittag ist blind
    session_polls(conn, date(2026, 12, 8), first=9780)
    # 09.12.: Absturz um 10:00, kein neuer Lauf -> Rest bis 16:00 blind
    session_polls(conn, date(2026, 12, 9), last=1800)
    # 10.12.: Absturz um 10:00, neuer Lauf ab 10:01:30 -> die Lücke zwischen den Läufen ist blind
    session_polls(conn, date(2026, 12, 10), last=1800)
    session_polls(conn, date(2026, 12, 10), first=1890)
    # 11.12.: Abrufe nach Börsenschluss bis 16:05 ändern nichts
    session_polls(conn, date(2026, 12, 11), last=23700)

    days = {d.day: d for d in poll_days(conn)}
    assert days[date(2026, 12, 7)].blind_s == pytest.approx(60.1)
    assert days[date(2026, 12, 8)].blind_s == pytest.approx(9780.1)
    assert days[date(2026, 12, 9)].blind_s == pytest.approx(23400 - 1800.1)
    assert days[date(2026, 12, 10)].blind_s == pytest.approx(90)
    assert days[date(2026, 12, 11)].blind_s == 0
    assert days[date(2026, 12, 11)].longest_pause_s == pytest.approx(5)


def test_poll_days_end_the_session_early_on_short_days():
    """24.12.2026: Schluss um 13:00, danach ist nichts blind."""
    from finance_ai.latency.analysis import poll_days

    conn = connect()
    session_polls(conn, date(2026, 12, 24), last=3.5 * 3600)
    (day,) = poll_days(conn)
    assert (day.blind_s, day.longest_pause_s) == (0, pytest.approx(5))


def test_poll_days_measure_pauses_from_the_end_of_overlapping_polls():
    """Ein langsamer Abruf zählt ab seinem Ende, nicht ab seinem Start."""
    from finance_ai.latency.analysis import poll_days

    conn = connect()
    session_polls(conn, date(2026, 12, 7), holes=((1000, 1015),))  # Erfolge enden 995,1 und 1015,1
    slow = et(2026, 12, 7, 9, 30) + timedelta(seconds=999)
    with conn:
        conn.execute("INSERT INTO polls VALUES (?, ?, ?, ?)", (to_db_time(slow), 9.0, "ok", 1))  # endet 1008
    (day,) = poll_days(conn)
    assert day.blind_s == pytest.approx(12.9)  # 995,1 bis 1008; ab Start wären es 16,1 s (999 bis 1015,1)


def test_poll_days_ignore_polls_on_days_without_trading():
    from finance_ai.latency.analysis import poll_days

    conn = connect()
    insert_polls(conn, et(2026, 12, 12, 10, 0), [(0, "ok"), (100, "ok")])  # Samstag
    insert_polls(conn, et(2026, 12, 25, 10, 0), [(0, "ok"), (100, "ok")])  # Weihnachten
    assert [(d.polls, d.blind_s, d.longest_pause_s) for d in poll_days(conn)] == [(2, 0, 0), (2, 0, 0)]


def test_session_pauses_measure_from_last_completion_with_overlapping_threads():
    """Zwei Threads: Ein früh gestarteter, langsamer Abruf endet nach einem späteren."""
    from finance_ai.latency.analysis import session_pauses

    open_ = et(2026, 12, 7, 9, 30)
    ends = [open_ + timedelta(seconds=s) for s in (1.9, 0.6, 11.8)]
    before = open_ - timedelta(seconds=30)  # vor der Öffnung, zählt nicht
    assert session_pauses([before, *ends], open_, open_ + timedelta(seconds=11.8)) == pytest.approx(
        [0.6, 1.3, 9.9])  # 11,8 − 1,9, nicht 11,8 − 0,6; das Ende bei 11,8 ist der Schluss


def test_report_lists_poll_days_and_side_verdict_without_disturbed_days():
    """Das Haupturteil zählt alle Tage; ohne gestörte Tage nur als Nebenangabe."""
    conn = conn_with_mixed_sightings()  # GOOD am 24.11. in der Messgruppe, Lauf ab 09:25
    start = et(2026, 11, 24, 9, 25)
    with conn:
        conn.executemany("INSERT INTO polls VALUES (?, ?, ?, ?)", [
            (to_db_time(start + timedelta(seconds=t)), 0.1, status, 0)
            for t, status in [(1, "ok"), (2, "TimeoutError: x"), (3, "ok"), (403, "ok")]  # Pause 400 s
        ])
    text = render_report(conn, **NOV24)
    # Erfolge vor 09:30 zählen nicht: blind 09:30 bis 09:31:43,1 und von dort bis 16:00
    assert "| 2026-11-24 | 4 | 1 (25.0 %) | 23400 s | 23296.9 s | ja |" in text
    assert "| längste Pause ohne erfolgreichen Abruf (Handelszeit) | 23296.9 s |" in text
    assert "**OFFEN**: n = 1" in text  # Haupturteil unverändert
    assert "Ohne gestörte Tage (1 von 1 Tagen gestört, ändert das Urteil nicht): **OFFEN**, n = 0" in text


def test_cli_refuses_poll_rate_above_sec_limit():
    from finance_ai.latency.__main__ import main

    with pytest.raises(SystemExit):
        main(["poll", "--workers", "4", "--interval", "1"])


def test_cli_poll_leaves_room_for_owners():
    """Poller höchstens 7/s: mit owners (2/s) bleibt 1/s Reserve unter den 10/s der SEC.

    Startet nie einen echten Poller: nur die Ablehnung wird über main() geprüft.
    """
    import finance_ai.latency.__main__ as cli

    # Zuerst die Grenze: Fehlt sie, darf main() gar nicht erst laufen (es würde echt pollen).
    assert cli.MAX_POLL_RATE == 7.0
    assert cli.poll_rate(2, 1.0) <= cli.MAX_POLL_RATE  # Vorgabe
    assert cli.poll_rate(3, 1.0) > cli.MAX_POLL_RATE
    assert cli.MAX_POLL_RATE + 1 / cli.OWNER_INTERVAL < cli.SEC_MAX_RATE
    with pytest.raises(SystemExit):
        cli.main(["poll", "--workers", "3", "--interval", "1"])  # 3 + 5 = 8/s


# --- Insider-Typ (docs/plans/2026-12-06-insider-typ.md, Aufgabe 4) ------------------


def conn_with_typed_sightings(counts: dict[str, int], after: dict[str, str | list[str]]):
    """Messgruppe vom 07. bis 11.12.2026 (reihum je Handelstag), je Sichtung eigener Ticker und Insider.

    `counts`: Anzahl je Typ ("routine", "opp", "none" = ohne Abfrage).
    `after`: Ausstiegskurs je Typ bei Einstieg 1.00, als Liste reihum je Handelstag.
    """
    from finance_ai.latency.insider_history import HistoryTrade, quarters, save_quarter

    conn = connect()
    for q in quarters("2023q1", "2025q4"):
        save_quarter(conn, q, [])
    n = 0
    for kind, count in counts.items():
        prices = after[kind] if isinstance(after[kind], list) else [after[kind]]
        for _ in range(count):
            n += 1
            ticker, owner, day = f"T{n}", str(1000 + n), 7 + (n - 1) % 5
            s = sighting(ticker, accepted=et(2026, 12, day, 10, 0))
            save_sighting(conn, s)
            price = prices[(day - 7) % len(prices)]  # Tagesmittel unterscheiden sich
            save_bars(conn, [bar(ticker, et(2026, 12, day, 9, 59), "1.00", "1.00"),
                             bar(ticker, et(2026, 12, day, 10, 1), "1.00", "1.00"),
                             bar(ticker, et(2026, 12, day, 10, 30), price, price)])
            if kind == "none":
                continue
            months = (3, 3, 3) if kind == "routine" else (3, 6, 9)
            save_quarter(conn, "2023q1", [
                HistoryTrade(owner, "111", date(y, m, 10), date(y, m, 12), "P")
                for y, m in zip((2023, 2024, 2025), months)])
            conn.execute("INSERT INTO sighting_owners VALUES (?, ?, ?)", (s.accession, owner, "111"))
            conn.execute("INSERT INTO owner_lookups VALUES (?, NULL)", (s.accession,))
    return conn


def test_report_insider_type_section():
    text = render_report(conn_with_typed_sightings({"routine": 1, "opp": 1, "none": 1},
                                                   {"routine": "1.01", "opp": "1.05", "none": "1.00"}), **DEC7_11)
    assert "## Insider-Typ (Nebenauswertung)" in text
    assert "| Routine | 1 |" in text
    assert "| opportunistisch | 1 | +0.00 % | +0.00 % | +5.00 % | +5.00 % |" in text
    assert "| ohne Eigentümer-Abfrage | 1 |" in text
    assert "| ohne Historie | 0 |" in text
    assert "**OFFEN** für opportunistische Käufe: n = 1" in text
    assert "Cohen, Malloy & Pomorski" in text


def _intervals(text: str) -> list[tuple[float, float]]:
    import re

    return [(float(a), float(b)) for a, b in re.findall(r"([+-]\d+\.\d+) % bis ([+-]\d+\.\d+) %", text)]


def test_side_verdict_uses_only_opportunistic():
    """Über fünf Handelstage gestreut, damit der Tages-Bootstrap ein echtes Intervall liefert."""
    text = render_report(conn_with_typed_sightings(
        {"routine": 30, "opp": 30},
        {"routine": ["0.96", "0.97", "0.98"], "opp": ["1.02", "1.03", "1.05"]}), **DEC7_11)
    assert "**WEITER** für opportunistische Käufe: n = 30" in text
    assert "**VERWORFEN**: n = 60" in text
    side = _intervals(text.split("## Insider-Typ")[1])[0]
    assert side[0] < side[1] and side[0] > 1.0  # kein Punkt, ganz über der Hürde


def test_main_verdict_unchanged_by_types():
    """Haupturteil über alle 45 Käufe (VERWORFEN), obwohl die opportunistischen allein WEITER wären."""
    conn = conn_with_typed_sightings(
        {"opp": 30, "routine": 15},
        {"opp": ["1.02", "1.03", "1.04"], "routine": ["0.90", "0.92", "0.94"]})
    with_types = render_report(conn, **DEC7_11)
    with conn:
        conn.execute("DELETE FROM sighting_owners")
        conn.execute("DELETE FROM owner_lookups")
    without = render_report(conn, **DEC7_11)
    head = lambda t: t.split("## Zählungen")[0]
    assert "**VERWORFEN**: n = 45" in head(with_types)
    assert "**WEITER** für opportunistische Käufe: n = 30" in with_types
    assert head(with_types) == head(without)


def test_poll_stops_at_until_time_et():
    """`poll --until 16:05` endet selbst um 16:05 ET, für den Betrieb als geplante Aufgabe."""
    from datetime import time as dtime

    from finance_ai.latency.__main__ import stop_at

    now = [et(2026, 12, 7, 16, 4, 59)]
    stop = stop_at(dtime(16, 5), lambda: now[0].astimezone(UTC))
    assert not stop()
    now[0] = et(2026, 12, 7, 16, 5)
    assert stop()
    assert stop_at(None, lambda: now[0])() is False  # ohne --until: läuft bis Strg+C


def test_weekly_counts_group_measured_outcomes_by_week_and_day():
    def o(day: int, hour: int) -> Outcome:
        return Outcome(sighting(f"T{day}{hour}", accepted=et(2026, 12, day, hour, 0)),
                       Decimal("0"), Decimal("0"))

    # 07.12. (Mo) und 11.12. (Fr) liegen in einer Woche, 14.12. (Mo) in der nächsten.
    outcomes = [o(7, 10), o(11, 10), o(11, 11), o(14, 10)]
    assert weekly_counts(outcomes) == [(date(2026, 12, 7), 2, 3), (date(2026, 12, 14), 1, 1)]
    assert weekly_counts([]) == []


def test_report_shows_measured_group_per_week():
    text = render_report(conn_with_mixed_sightings(), **NOV24)
    assert "Messgruppe je Woche" in text
    assert "| Woche ab | Handelstage mit Messfällen | Messfälle mit Kurs |" in text


def test_report_counts_only_sightings_in_the_measuring_window():
    """Nachtrag 13.12.: Messgruppe nur aus dem festgelegten Zeitraum, späteres Pollen zählt nicht."""
    conn = conn_with_mixed_sightings()
    save_sighting(conn, sighting("NEXT", accepted=et(2026, 11, 25, 10, 0)))
    save_bars(conn, [bar("NEXT", et(2026, 11, 25, 9, 59), "1.00", "1.00"),
                     bar("NEXT", et(2026, 11, 25, 10, 1), "1.00", "1.00"),
                     bar("NEXT", et(2026, 11, 25, 10, 30), "1.00", "1.00")])
    inside = render_report(conn, **NOV24)
    assert "Messzeitraum 2026-11-24 bis 2026-11-24" in inside
    assert "| Messgruppe mit Kurs | 1 |" in inside
    longer = render_report(conn, start=date(2026, 11, 24), end=date(2026, 11, 25))
    assert "| Messgruppe mit Kurs | 2 |" in longer


def test_report_lists_trading_days_without_any_run_as_blind():
    """Ein Handelstag im Zeitraum ohne Lauf ist ganz blind (6,5 h) und gestört."""
    conn = conn_with_mixed_sightings()  # Lauf nur am 24.11.
    text = render_report(conn, start=date(2026, 11, 24), end=date(2026, 11, 25))
    assert "| 2026-11-25 | 0 | – | 23400 s | 23400.0 s | ja |" in text


def test_report_cli_refuses_before_the_measurement_ends(tmp_path, monkeypatch):
    """Kein früher Blick: report erst nach dem letzten Messtag (05.01.2027, verlängert 03.02.2027)."""
    from finance_ai.latency import __main__ as cli

    db, out = tmp_path / "l.sqlite", tmp_path / "bericht.md"
    connect(db).close()
    monkeypatch.setattr(cli, "today_et", lambda: date(2027, 1, 5))
    with pytest.raises(SystemExit, match="2027-01-05"):
        cli.main(["report", "--db", str(db), "--out", str(out)])
    assert not out.exists()

    monkeypatch.setattr(cli, "today_et", lambda: date(2027, 1, 6))
    cli.main(["report", "--db", str(db), "--out", str(out)])
    assert "Messzeitraum 2026-12-07 bis 2027-01-05" in out.read_text(encoding="utf-8")

    with pytest.raises(SystemExit, match="2027-02-03"):
        cli.main(["report", "--verlaengert", "--db", str(db), "--out", str(out)])
    monkeypatch.setattr(cli, "today_et", lambda: date(2027, 2, 4))
    cli.main(["report", "--verlaengert", "--db", str(db), "--out", str(out)])
    assert "Messzeitraum 2026-12-07 bis 2027-02-03" in out.read_text(encoding="utf-8")
