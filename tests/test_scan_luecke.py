"""Tests: Der Scan merkt, wenn der Atom-Feed nicht bis zum letzten Scan reicht (Befund 6).

Kein Netz. Feed-Seiten und Tagesindizes sind ausgedacht, die Meldungen sind die
echten aus `tests/fixtures/edgar/`. Zeiten sind in New York angegeben, weil der
Tagesindex nach dem Tag in New York heißt.

Kalender dazu: Mo 23.11., Di 24.11., Mi 25.11., Do 26.11.2026 (Thanksgiving, kein
Index), Fr 27.11., Sa 28.11., So 29.11., Mo 30.11.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from test_betrieb import HOUR, START, db, once  # noqa: F401
from test_decision import T0, sig
from test_insider import ALDX, FEED, FIXTURES, NEPTUNE, PIMCO, FeedClient, constructed_feed, feed_page

from finance_ai import betrieb
from finance_ai.data.sec_edgar import parse_form4_index, read_form4_feed
from finance_ai.experts import insider

DBD = "0001368469-26-000010"
ALDX_SIGNAL = f"insider:{ALDX}"
TUESDAY = (FIXTURES / "form.20261124.idx").read_text(encoding="utf-8")


def new_york(text: str) -> datetime:
    """Zeit in New York, als UTC wie im Betrieb (`scan_start` liefert UTC)."""
    return datetime.fromisoformat(f"{text}-05:00").astimezone(UTC)


def entry(accession: str, at: str):
    return (accession, "0001341235", "Issuer", f"{at}-05:00")


def index_with(accession: str, day: str) -> str:
    return f"4   Firma   1341235   {day}   edgar/data/1341235/{accession}.txt\n"


class GapClient:
    """Feed-Seiten der Reihe nach, Tagesindizes nach Dateiname, Meldungen aus den Fixtures."""

    def __init__(self, pages=(), indexes=None):
        self.pages = list(pages)
        self.indexes = indexes or {}
        self.index_requests: list[str] = []

    def get(self, url):
        name = url.rsplit("/", 1)[-1]
        if "getcurrent" in url:
            return self.pages.pop(0) if self.pages else None
        if name.endswith(".idx"):
            self.index_requests.append(name)
            return self.indexes.get(name)
        return (FIXTURES / name).read_text(encoding="utf-8")


def ids(signals) -> list[str]:
    return [s.id for s in signals]


# --- Feed: reicht er bis `since`? (data/sec_edgar.py) -------------------------------


def test_feed_with_an_older_entry_reached_since():
    read = read_form4_feed(FeedClient(FEED.read_text(encoding="utf-8")),
                           since=new_york("2026-11-25T17:25:00"))

    assert read.reached
    assert [r.accession for r in read.refs] == [NEPTUNE, PIMCO]


def test_feed_cut_off_after_the_last_page_did_not_reach_since():
    page = FEED.read_text(encoding="utf-8")

    read = read_form4_feed(FeedClient(page, page, page), since=new_york("2026-11-24T00:00:00"),
                           max_pages=2, page_size=20)

    assert not read.reached
    assert read.oldest == feed_page().oldest


def test_feed_that_ends_before_since_did_not_reach_it():
    """Ein Ende des Feeds beweist nichts: Nur ein älterer Eintrag zeigt, dass nichts fehlt."""
    feed = constructed_feed(entry(ALDX, "2026-11-24T08:30:00"))

    read = read_form4_feed(FeedClient(feed), since=new_york("2026-11-24T08:00:00"))

    assert not read.reached
    assert read.oldest == new_york("2026-11-24T08:30:00")
    assert [r.accession for r in read.refs] == [ALDX]


def test_feed_whose_oldest_entry_is_exactly_at_since_did_not_reach_it():
    """Auf der nächsten Seite kann noch ein Eintrag mit derselben Sekunde stehen."""
    feed = constructed_feed(entry(ALDX, "2026-11-24T08:00:00"))

    read = read_form4_feed(FeedClient(feed), since=new_york("2026-11-24T08:00:00"))

    assert not read.reached and [r.accession for r in read.refs] == [ALDX]


def test_oldest_entry_is_the_oldest_of_all_pages():
    pages = [constructed_feed(entry(ALDX, "2026-11-24T08:30:00")),
             constructed_feed(entry(DBD, "2026-11-24T08:10:00"))]

    read = read_form4_feed(FeedClient(*pages), since=new_york("2026-11-24T08:00:00"),
                           max_pages=2, page_size=1)

    assert not read.reached and read.oldest == new_york("2026-11-24T08:10:00")


def test_feed_without_any_page_did_not_reach_since():
    read = read_form4_feed(FeedClient(), since=new_york("2026-11-24T08:00:00"))

    assert not read.reached and read.oldest is None and read.refs == []


# --- Experte: vorgegebene Meldungen prüfen (experts/insider.py) ---------------------


def test_scan_filings_checks_the_given_filings():
    client = FeedClient()

    signals = insider.scan_filings(client, parse_form4_index(TUESDAY))

    assert ids(signals) == ids(insider.scan_day(client, date(2026, 11, 24))) == [ALDX_SIGNAL]


def test_scan_filings_keeps_the_minimum_value_it_is_given():
    client, refs = FeedClient(), parse_form4_index(TUESDAY)

    small_too = insider.scan_filings(client, refs, min_value=Decimal("1"))

    assert len(small_too) > len(insider.scan_filings(client, refs))


# --- Lauf: Lücke aus dem Tagesindex füllen (betrieb.py) -----------------------------


def test_feed_that_reaches_the_last_scan_needs_no_daily_index():
    client = GapClient([constructed_feed(entry(ALDX, "2026-11-24T08:30:00"),
                                         entry(DBD, "2026-11-24T07:00:00"))])

    signals = betrieb.edgar_scan(client)(START, T0)  # 08:00 bis 10:00 Uhr New York

    assert ids(signals) == [ALDX_SIGNAL]
    assert client.index_requests == []


def test_gap_before_the_feed_is_filled_from_the_daily_index():
    """Laptop 21 Stunden aus, voller Tag: Der Feed reicht nur bis Dienstag 20 Uhr zurück.

    Die echte ALDX-Meldung von 06:58 Uhr liegt davor. Früher ging sie verloren,
    weil die Tagesindizes erst ab einem Tag Lücke gelesen wurden.
    """
    client = GapClient([constructed_feed(entry(DBD, "2026-11-24T20:00:00"))],
                       {"form.20261124.idx": TUESDAY})

    signals = betrieb.edgar_scan(client)(new_york("2026-11-24T05:00:00"),
                                         new_york("2026-11-25T02:00:00"))

    assert ALDX_SIGNAL in ids(signals)
    assert client.index_requests == ["form.20261124.idx"]


def test_gap_days_are_days_in_new_york():
    """Montag 20 Uhr New York ist in UTC schon Dienstag. Gebraucht wird der Index vom Montag."""
    client = GapClient(
        [constructed_feed(entry(DBD, "2026-11-24T18:00:00"))],
        {"form.20261123.idx": index_with(DBD, "20261123"), "form.20261124.idx": TUESDAY},
    )

    betrieb.edgar_scan(client)(new_york("2026-11-23T20:00:00"), new_york("2026-11-25T09:00:00"))

    assert client.index_requests == ["form.20261123.idx", "form.20261124.idx"]


def test_index_days_come_before_the_feed():
    """Die älteren Meldungen zuerst, damit die Einstufung sie schon kennt."""
    seen = []
    client = GapClient([constructed_feed(entry(DBD, "2026-11-24T20:00:00"))],
                       {"form.20261124.idx": TUESDAY})

    betrieb.edgar_scan(client, on_filing=lambda f: seen.append(f.ref.accession))(
        new_york("2026-11-24T05:00:00"), new_york("2026-11-25T02:00:00"))

    assert seen[-1] == DBD and ALDX in seen[:-1]


def test_gap_in_the_running_day_keeps_the_signals_and_names_the_gap():
    """Für den laufenden Tag gibt es noch keinen Index: Die Lücke bleibt vorerst offen."""
    client = GapClient([constructed_feed(entry(ALDX, "2026-11-24T12:00:00"))])

    with pytest.raises(betrieb.IncompleteScan) as gap:
        betrieb.edgar_scan(client)(new_york("2026-11-24T05:00:00"),
                                   new_york("2026-11-24T20:00:00"))

    assert ids(gap.value.signals) == [ALDX_SIGNAL]
    assert "24.11.2026" in str(gap.value) and "12:00" in str(gap.value)
    assert client.index_requests == []


def test_yesterdays_index_that_is_not_there_yet_keeps_the_gap_open():
    client = GapClient([constructed_feed(entry(DBD, "2026-11-24T20:00:00"))])

    with pytest.raises(betrieb.IncompleteScan) as gap:
        betrieb.edgar_scan(client)(new_york("2026-11-24T05:00:00"),
                                   new_york("2026-11-25T01:00:00"))

    assert "24.11.2026" in str(gap.value)
    assert client.index_requests == ["form.20261124.idx"]


def test_scan_names_the_first_day_it_waits_for_and_asks_for_no_later_one():
    """Gestern fehlt noch, der Feed beginnt erst heute: Genannt wird der Index von gestern."""
    client = GapClient([constructed_feed(entry(DBD, "2026-11-25T01:30:00"))])

    with pytest.raises(betrieb.IncompleteScan) as gap:
        betrieb.edgar_scan(client)(new_york("2026-11-24T05:00:00"),
                                   new_york("2026-11-25T02:00:00"))

    assert "Tagesindex vom 24.11.2026 ist noch nicht da" in str(gap.value)
    assert "25.11.2026 01:30 Uhr New York" in str(gap.value)
    assert client.index_requests == ["form.20261124.idx"]


def test_open_running_day_leaves_everything_before_it_done():
    """Sonst bliebe der Zeitraum stehen, und jeder Lauf lüde alle Tage davor neu."""
    client = GapClient([constructed_feed(entry(DBD, "2026-11-25T11:00:00"))],
                       {"form.20261124.idx": TUESDAY})

    with pytest.raises(betrieb.IncompleteScan) as gap:
        betrieb.edgar_scan(client)(new_york("2026-11-24T15:00:00"),
                                   new_york("2026-11-25T15:00:00"))

    assert gap.value.complete_until == new_york("2026-11-25T00:00:00")
    assert ALDX_SIGNAL in ids(gap.value.signals)


def test_open_yesterday_leaves_everything_before_yesterday_done():
    client = GapClient([constructed_feed(entry(DBD, "2026-11-25T01:30:00"))],
                       {"form.20261123.idx": index_with(DBD, "20261123")})

    with pytest.raises(betrieb.IncompleteScan) as gap:
        betrieb.edgar_scan(client)(new_york("2026-11-23T15:00:00"),
                                   new_york("2026-11-25T02:00:00"))

    assert gap.value.complete_until == new_york("2026-11-24T00:00:00")


def test_older_weekday_without_index_is_a_day_without_filings():
    """Thanksgiving: Am Samstag danach wartet niemand mehr auf den Index vom Donnerstag."""
    client = GapClient(
        [constructed_feed(entry(DBD, "2026-11-27T15:00:00"))],
        {"form.20261125.idx": index_with(DBD, "20261125"),
         "form.20261127.idx": index_with(DBD, "20261127")},
    )

    betrieb.edgar_scan(client)(new_york("2026-11-25T21:00:00"), new_york("2026-11-28T10:00:00"))

    assert client.index_requests == [
        "form.20261125.idx", "form.20261126.idx", "form.20261127.idx"
    ]


def test_weekend_without_index_does_not_keep_the_gap_open():
    client = GapClient([constructed_feed(entry(DBD, "2026-11-29T23:00:00"))],
                       {"form.20261127.idx": index_with(DBD, "20261127")})

    betrieb.edgar_scan(client)(new_york("2026-11-27T21:00:00"), new_york("2026-11-30T02:00:00"))

    assert client.index_requests == [
        "form.20261127.idx", "form.20261128.idx", "form.20261129.idx"
    ]


NO_FORM4 = "Form Type   Company Name\n8-K   Firma   1   20261124   x.txt\n"


@pytest.mark.parametrize("text", ["", NO_FORM4, "<html>Request Rate Threshold Exceeded</html>"])
def test_yesterdays_index_without_any_form4_keeps_the_gap_open(text):
    """An einem Werktag gibt es immer Form 4. Ein Index ohne sie ist halb fertig oder kaputt."""
    client = GapClient([constructed_feed(entry(DBD, "2026-11-24T20:00:00"))],
                       {"form.20261124.idx": text})

    with pytest.raises(betrieb.IncompleteScan) as gap:
        betrieb.edgar_scan(client)(new_york("2026-11-24T05:00:00"),
                                   new_york("2026-11-25T02:00:00"))

    assert "24.11.2026" in str(gap.value) and "Form-4" in str(gap.value)


def test_older_index_without_any_form4_is_left_out_with_a_warning(caplog):
    """Sonst bliebe der Scan-Zeitraum für immer stehen. Einen Tag lang wurde es versucht."""
    client = GapClient(
        [constructed_feed(entry(DBD, "2026-11-25T20:00:00"))],
        {"form.20261124.idx": NO_FORM4, "form.20261125.idx": index_with(DBD, "20261125")},
    )

    betrieb.edgar_scan(client)(new_york("2026-11-24T05:00:00"), new_york("2026-11-26T02:00:00"))

    assert client.index_requests == ["form.20261124.idx", "form.20261125.idx"]
    assert "24.11.2026" in caplog.text and "Form-4" in caplog.text


def test_weekend_index_without_any_form4_is_nothing_special(caplog):
    client = GapClient(
        [constructed_feed(entry(DBD, "2026-11-29T23:00:00"))],
        {"form.20261127.idx": index_with(DBD, "20261127"),
         "form.20261128.idx": NO_FORM4, "form.20261129.idx": NO_FORM4},
    )

    betrieb.edgar_scan(client)(new_york("2026-11-27T21:00:00"), new_york("2026-11-30T02:00:00"))

    assert "Form-4" not in caplog.text


def test_feed_that_gives_nothing_keeps_the_gap_open():
    """Ohne Feed weiß der Lauf über die letzten Stunden nichts."""
    with pytest.raises(betrieb.IncompleteScan) as gap:
        betrieb.edgar_scan(GapClient())(START, T0)

    assert gap.value.signals == [] and "24.11.2026" in str(gap.value)


# --- Lauf: unvollständiger Scan im Protokoll ----------------------------------------


def incomplete(since, now):
    raise betrieb.IncompleteScan([sig("AAA")], "Meldungen vor 12:00 Uhr fehlen")


def test_run_saves_the_signals_of_an_incomplete_scan_and_logs_the_gap(db):
    conn, run, backups = db

    result = once(conn, run, backups, incomplete)

    assert result.new_signals == 1 and result.orders >= 1
    assert not result.ok and result.error == "Scan: Meldungen vor 12:00 Uhr fehlen"
    assert result.scan_until == START  # nicht leer: Leer heißt, der Scan ist gescheitert


def test_next_run_scans_the_same_period_again_after_an_incomplete_scan(db):
    conn, run, backups = db
    calls = []
    once(conn, run, backups, incomplete)

    after = once(conn, run, backups, lambda since, now: calls.append(since) or [], at=T0 + HOUR)

    assert calls == [START] and after.scan_since == START and after.scan_until == T0 + HOUR


def incomplete_until(done):
    def scan(since, now):
        raise betrieb.IncompleteScan([], "heute fehlt noch", complete_until=done)

    return scan


def test_incomplete_scan_moves_the_period_as_far_as_it_is_done(db):
    conn, run, backups = db
    done = START + HOUR

    result = once(conn, run, backups, incomplete_until(done))
    after = once(conn, run, backups, lambda since, now: [], at=T0 + HOUR)

    assert result.scan_until == done and not result.ok
    assert after.scan_since == done


def test_incomplete_scan_never_moves_the_period_backwards(db):
    conn, run, backups = db

    result = once(conn, run, backups, incomplete_until(START - HOUR))

    assert result.scan_until == START


def test_filled_day_is_not_loaded_again_while_the_running_day_stays_open(db):
    """Ein Rechner, der nur nachmittags läuft, und ein Feed, der nur bis 11 Uhr zurückreicht."""
    conn, run, backups = db
    client = GapClient(
        [constructed_feed(entry(DBD, "2026-11-24T11:00:00")),
         constructed_feed(entry(DBD, "2026-11-25T11:00:00")),
         constructed_feed(entry(DBD, "2026-11-25T12:00:00"))],
        {"form.20261124.idx": TUESDAY},
    )
    scan = betrieb.edgar_scan(client)

    for at in ("2026-11-24T15:00:00", "2026-11-25T15:00:00", "2026-11-25T16:00:00"):
        last = once(conn, run, backups, scan, at=new_york(at))

    assert client.index_requests == ["form.20261124.idx"]
    assert last.scan_since == new_york("2026-11-25T00:00:00")


def test_signals_of_an_incomplete_scan_that_cannot_be_saved_are_a_scan_error(db, monkeypatch):
    conn, run, backups = db

    def locked(conn, signals):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(betrieb.storage, "save_new_signals", locked)

    result = once(conn, run, backups, incomplete)

    assert result.scan_until is None and result.new_signals == 0
    assert "Meldungen vor 12:00 Uhr fehlen" in result.error and "locked" in result.error


def test_save_error_after_a_complete_scan_does_not_move_the_period(db, monkeypatch):
    conn, run, backups = db

    def locked(conn, signals):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(betrieb.storage, "save_new_signals", locked)

    result = once(conn, run, backups, lambda since, now: [sig("AAA")])

    assert result.scan_until is None and "locked" in result.error


def test_log_line_shows_the_signals_of_an_incomplete_scan(db):
    conn, run, backups = db

    line = betrieb._line(once(conn, run, backups, incomplete), run)

    assert "Scan unvollständig, 1 neue Signale" in line and "Scan fehlgeschlagen" not in line


def test_log_line_calls_an_incomplete_scan_without_new_signals_incomplete_too(db):
    """Der zweite Lauf mit derselben Lücke findet nichts Neues. Gescheitert ist er nicht."""
    conn, run, backups = db
    once(conn, run, backups, incomplete)

    line = betrieb._line(once(conn, run, backups, incomplete, at=T0 + HOUR), run)

    assert "Scan unvollständig, 0 neue Signale" in line and "Scan fehlgeschlagen" not in line


def test_log_line_of_a_complete_scan_just_counts_the_signals(db):
    conn, run, backups = db

    line = betrieb._line(once(conn, run, backups, lambda since, now: [sig("AAA")]), run)

    assert "1 neue Signale" in line and "unvollständig" not in line


def test_log_line_still_calls_a_scan_without_signals_failed(db):
    conn, run, backups = db

    def broken(since, now):
        raise OSError("SEC nicht erreichbar")

    assert "Scan fehlgeschlagen" in betrieb._line(once(conn, run, backups, broken), run)



def test_filing_that_shows_up_in_the_feed_behind_its_timestamp_is_found():
    """Die SEC zeigt eine Meldung erst nach ihrem Zeitstempel im Feed, gesehen am 18.12.2026.

    Der letzte Scan um 08:00 Uhr konnte die Meldung von 07:59 Uhr noch nicht sehen.
    """
    late = (ALDX, "0001341235", "Issuer", "2026-11-24T07:59:00-05:00")
    before = ("0001368469-26-000010", "0001341235", "Issuer", "2026-11-24T07:00:00-05:00")
    client = FeedClient(constructed_feed(late, before))

    signals = betrieb.edgar_scan(client)(START, T0)

    assert [s.ticker for s in signals] == ["ALDX"]


def test_feed_that_ends_inside_the_overlap_is_a_gap():
    """Vor dem ältesten Eintrag kann eine Meldung fehlen, die der letzte Scan noch nicht sah."""
    client = GapClient([constructed_feed(entry(DBD, "2026-11-24T07:50:00"))],
                       {"form.20261124.idx": TUESDAY})

    signals = betrieb.edgar_scan(client)(START, new_york("2026-11-25T09:00:00"))

    assert client.index_requests == ["form.20261124.idx"]
    assert ALDX_SIGNAL in ids(signals)


def test_first_scan_does_not_overlap_into_the_time_before_the_test_run():
    """Der Testlauf entscheidet nur über Meldungen ab seinem Start, 08:00 Uhr."""
    client = FeedClient(constructed_feed(entry(ALDX, "2026-11-24T07:40:00"),
                                         entry(DBD, "2026-11-24T07:00:00")))

    assert betrieb.edgar_scan(client, test_start=START)(START, T0) == []


def test_overlap_reaches_back_to_the_start_of_a_young_test_run():
    """Zweiter Scan ab 08:10 Uhr: Die verspätete Meldung von 08:05 Uhr zählt."""
    client = FeedClient(constructed_feed(entry(ALDX, "2026-11-24T08:05:00"),
                                         entry(DBD, "2026-11-24T07:00:00")))

    signals = betrieb.edgar_scan(client, test_start=START)(new_york("2026-11-24T08:10:00"), T0)

    assert ids(signals) == [ALDX_SIGNAL]


def test_cli_run_tells_the_scan_when_the_test_run_started(db, tmp_path, monkeypatch):
    conn, run, backups = db
    conn.close()
    seen = {}

    def fake_edgar_scan(client, classify=None, on_filing=None, test_start=None):
        seen["test_start"] = test_start
        return lambda since, now: []

    def fake_run_once(conn, run, scan, prices, market_cap, backup_dir):
        return betrieb.OperationRun(
            test_run=run.id, started_at=T0, finished_at=T0, scan_since=START, scan_until=T0,
            new_signals=0, orders=0, missing_prices=(), backup=None, error=None,
        )

    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.org")
    monkeypatch.setattr(betrieb, "edgar_scan", fake_edgar_scan)
    monkeypatch.setattr(betrieb, "run_once", fake_run_once)

    betrieb.main(["--db", str(tmp_path / "finance_ai.sqlite"), "--backup-dir", str(backups),
                  "lauf", "--testlauf", run.id])

    assert seen["test_start"] == run.started_at


# --- Meldungen, die ankommen, aber nicht lesbar sind ---------------------------------


@pytest.mark.parametrize(("broken", "why"), [
    ("<html>Request Rate Threshold Exceeded</html>", "nicht lesbar"),
    (None, "nicht lesbar"),
])
def test_filing_that_cannot_be_read_makes_the_scan_incomplete(broken, why):
    """Sonst gälte der Lauf als gelungen, und niemand erführe von der verlorenen Meldung."""
    class Unreadable(GapClient):
        def get(self, url):
            text = super().get(url)
            if ALDX not in url:
                return text
            return broken or text.replace("ownershipDocument", "otherDocument")

    client = Unreadable([constructed_feed(entry(ALDX, "2026-11-24T08:30:00"),
                                          entry(DBD, "2026-11-24T07:00:00"))])

    with pytest.raises(betrieb.IncompleteScan, match=f"{ALDX}.*{why}") as gap:
        betrieb.edgar_scan(client)(START, T0)

    assert gap.value.signals == []
    assert gap.value.complete_until == T0  # wie beim gescheiterten Abruf


# --- Lange Pause: höchstens MAX_INDEX_DAYS Tage je Lauf --------------------------------


def test_long_gap_is_filled_in_parts():
    """Die Aufgabenplanung beendet einen Lauf nach 30 Minuten. Ohne Teilstand begänne jeder neu."""
    since, now = new_york("2026-11-24T08:00:00"), new_york("2026-12-15T10:00:00")
    page = constructed_feed(entry(DBD, "2026-12-15T09:00:00"))
    first = GapClient([page], {"form.20261124.idx": TUESDAY})

    with pytest.raises(betrieb.IncompleteScan, match="in einem Lauf") as gap:
        betrieb.edgar_scan(first)(since, now)

    assert ALDX_SIGNAL in ids(gap.value.signals)
    assert len(first.index_requests) == betrieb.MAX_INDEX_DAYS
    assert gap.value.complete_until == new_york("2026-12-01T00:00:00")

    second = GapClient([page])
    with pytest.raises(betrieb.IncompleteScan) as next_gap:
        betrieb.edgar_scan(second)(gap.value.complete_until, now)
    assert second.index_requests[0] == "form.20261201.idx"
    assert next_gap.value.complete_until == new_york("2026-12-08T00:00:00")
