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
from finance_ai.latency.minute_prices import (
    MINUTE,
    download_day,
    fetch_yahoo_minutes,
    load_bars,
    save_bars,
)
from finance_ai.latency.poll import poll_once, run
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


def test_run_refuses_to_start_with_clock_off_by_more_than_two_seconds():
    with pytest.raises(RuntimeError, match="Uhr"):
        run(FakeClient(feed=ATOM, filings={}), connect(), 1.0, FixedClock(SEEN),
            stop=lambda: True, measure_offset=lambda: timedelta(seconds=3))


def test_run_records_clock_offset_and_polls_until_stop():
    conn, client = connect(), FakeClient(feed=ATOM, filings={})
    stops = iter([False, True])
    run(client, conn, 0.0, FixedClock(SEEN), stop=lambda: next(stops),
        measure_offset=lambda: timedelta(seconds=-0.4))
    assert conn.execute("SELECT clock_offset_s FROM runs").fetchone()[0] == -0.4
    assert len(list_sightings(conn)) == len(parse_current_feed(ATOM).entries)


def test_run_first_poll_does_not_count_gap_from_previous_session():
    conn = connect()
    save_sighting(conn, old_sighting("0000000000-26-000001"))  # Meldung vom Vortag
    stops = iter([False, True])
    run(FakeClient(feed=ATOM, filings={}), conn, 0.0, FixedClock(SEEN),
        stop=lambda: next(stops), measure_offset=lambda: timedelta(0))
    assert conn.execute("SELECT COUNT(*) FROM gaps").fetchone()[0] == 0


# --- Aufgabe 3: Minutenkurse --------------------------------------------------------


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
