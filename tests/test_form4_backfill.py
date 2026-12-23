"""Tests: Nachladen der Insider-Historie aus einem Tagesindex (data/form4_backfill.py). Kein Netz."""

import http.client
from datetime import date, datetime, timedelta, timezone

import pytest
from test_decision import T0
from test_insider import ALDX, CBK, DGICA, FIXTURES, LEE, NO_TICKER
from test_sec_insider_history import quarter_zip

from finance_ai.core import storage
from finance_ai.core.insider_history import loaded_quarters, owner_trades
from finance_ai.data import form4_backfill
from finance_ai.data.sec_insider_history import load_quarter

DAY = date(2026, 11, 24)
NOV_24 = {"form.20261124.idx": (FIXTURES / "form.20261124.idx").read_text(encoding="utf-8")}
ALDX_OWNER = "0001579179"
DBD = "0001368469-26-000010"  # steht auch im Auszug des Quartalsdatensatzes 2026q3
DBD_OWNER = "0001368469"
DBD_DAY = date(2026, 7, 31)
DBD_INDEX = {
    "form.20260731.idx": f"4   Example Owner   1368469   20260731   edgar/data/1368469/{DBD}.txt\n"
}
NEW_YORK = timezone(timedelta(hours=-5))
FROM_DISK = object()


class Edgar:
    """Tagesindizes und Meldungen aus dem Speicher. Merkt sich, was abgerufen wurde."""

    def __init__(self, indexes, replies=None):
        self.indexes = indexes
        self.replies = replies or {}  # Meldungsnummer -> Text, None (404) oder Ausnahme
        self.requested = []

    def get(self, url):
        name = url.rsplit("/", 1)[-1]
        self.requested.append(name)
        if name.endswith(".idx"):
            return self.indexes.get(name)
        reply = self.replies.get(name.removesuffix(".txt"), FROM_DISK)
        if isinstance(reply, Exception):
            raise reply
        if reply is FROM_DISK:
            return (FIXTURES / name).read_text(encoding="utf-8")
        return reply

    @property
    def filings_requested(self):
        return [name for name in self.requested if name.endswith(".txt")]


def rows(conn):
    return conn.execute("SELECT COUNT(*) FROM insider_trades").fetchone()[0]


def broken_xml(accession):
    text = (FIXTURES / f"{accession}.txt").read_text(encoding="utf-8")
    assert "</ownershipDocument>" in text
    return text.replace("</ownershipDocument>", "")


def left_out_trade():
    """Die ALDX-Meldung mit einem Handelstag, den die Historie nicht annimmt."""
    text = (FIXTURES / f"{ALDX}.txt").read_text(encoding="utf-8")
    assert "<value>2026-11-20</value>" in text
    return text.replace("<value>2026-11-20</value>", "<value>2206-11-20</value>")


def test_day_from_the_index_fills_the_history():
    conn = storage.connect()

    result = form4_backfill.load_day(conn, Edgar(NOV_24), DAY)

    assert result == form4_backfill.DayLoad(day=DAY, published=True, filings=5, new=8)
    assert rows(conn) == 8
    (trade,) = owner_trades(conn, ALDX_OWNER, T0 + timedelta(days=1))
    assert (trade.accession, trade.code, trade.trade_date) == (ALDX, "P", date(2026, 11, 20))
    # Bekannt ab der Annahme bei der SEC, nicht ab dem Nachladen.
    assert trade.filed_at == datetime(2026, 11, 24, 6, 58, 32, tzinfo=NEW_YORK)


def test_loading_a_day_twice_adds_nothing():
    conn = storage.connect()
    form4_backfill.load_day(conn, Edgar(NOV_24), DAY)

    again = form4_backfill.load_day(conn, Edgar(NOV_24), DAY)

    assert (again.filings, again.new) == (5, 0)
    assert rows(conn) == 8


def test_backfill_does_not_mark_a_quarter_as_loaded():
    """Ein nachgeladener Tag ist kein vollständiges Quartal (Korrekturen fehlen)."""
    conn = storage.connect()

    form4_backfill.load_day(conn, Edgar(NOV_24), DAY)

    assert loaded_quarters(conn) == set()


def test_day_without_index_is_not_published():
    conn = storage.connect()
    client = Edgar({})

    result = form4_backfill.load_day(conn, client, DAY)

    assert result == form4_backfill.DayLoad(day=DAY, published=False)
    assert client.requested == ["form.20261124.idx"]


@pytest.mark.parametrize(
    "reply",
    [
        OSError("Zeitüberschreitung"),
        http.client.IncompleteRead(b""),  # kein OSError
        None,  # 404
        "<SEC-DOCUMENT>ohne Annahmezeit und ohne XML",
        broken_xml(CBK),
    ],
    ids=["netzfehler", "abgebrochene Antwort", "nicht gefunden", "kein XML", "kaputtes XML"],
)
def test_filing_that_cannot_be_loaded_is_named_and_the_rest_is_loaded(reply):
    conn = storage.connect()

    result = form4_backfill.load_day(conn, Edgar(NOV_24, {CBK: reply}), DAY)

    assert (result.filings, result.new) == (5, 7)
    assert len(result.failed) == 1 and result.failed[0].startswith(f"{CBK}: ")
    assert rows(conn) == 7


def test_dead_network_stops_the_day_instead_of_trying_every_filing():
    conn = storage.connect()
    down = {a: OSError("keine Verbindung") for a in (ALDX, CBK, LEE, NO_TICKER, DGICA)}
    client = Edgar(NOV_24, down)

    with pytest.raises(OSError, match="3 Abrufe in Folge gescheitert.*keine Verbindung"):
        form4_backfill.load_day(conn, client, DAY, max_failures=3)

    assert len(client.filings_requested) == 3


def test_broken_replies_in_a_row_stop_the_day_like_a_dead_network():
    conn = storage.connect()
    down = {a: http.client.IncompleteRead(b"") for a in (ALDX, CBK, LEE, NO_TICKER, DGICA)}

    with pytest.raises(OSError, match="2 Abrufe in Folge gescheitert"):
        form4_backfill.load_day(conn, Edgar(NOV_24, down), DAY, max_failures=2)


def test_what_was_loaded_before_the_day_stopped_stays(tmp_path):
    path = tmp_path / "finance_ai.sqlite"
    conn = storage.connect(path)
    # Reihenfolge im Index: NO_TICKER, ALDX, CBK, DGICA, LEE
    down = {a: OSError("keine Verbindung") for a in (CBK, DGICA, LEE)}

    with pytest.raises(OSError):
        form4_backfill.load_day(conn, Edgar(NOV_24, down), DAY, max_failures=3)

    other = storage.connect(path)
    assert rows(other) == 2


def test_scattered_network_failures_do_not_stop_the_day():
    conn = storage.connect()
    # Reihenfolge im Index: NO_TICKER, ALDX, CBK, DGICA, LEE
    client = Edgar(NOV_24, {NO_TICKER: OSError("Abbruch"), CBK: OSError("Abbruch")})

    result = form4_backfill.load_day(conn, client, DAY, max_failures=2)

    assert len(result.failed) == 2 and len(client.filings_requested) == 5
    assert result.new == 8 - 1 - 1


def test_trades_the_history_leaves_out_are_counted():
    conn = storage.connect()

    result = form4_backfill.load_day(conn, Edgar(NOV_24, {ALDX: left_out_trade()}), DAY)

    assert (result.new, result.skipped, result.failed) == (7, 1, ())


def test_filing_already_loaded_from_the_quarterly_dataset_adds_nothing(tmp_path):
    """Beide Quellen müssen dieselbe Zeile unter demselben Schlüssel speichern."""
    conn = storage.connect()
    load_quarter(conn, "2026q3", quarter_zip(tmp_path), T0)
    before = rows(conn)

    result = form4_backfill.load_day(conn, Edgar(DBD_INDEX), DBD_DAY)

    assert (result.filings, result.new, result.failed) == (1, 0, ())
    assert rows(conn) == before


def test_quarterly_dataset_adds_nothing_to_a_filing_already_backfilled(tmp_path):
    conn = storage.connect()
    assert form4_backfill.load_day(conn, Edgar(DBD_INDEX), DBD_DAY).new == 1

    load_quarter(conn, "2026q3", quarter_zip(tmp_path), T0)

    dbd = [t for t in owner_trades(conn, DBD_OWNER, T0) if t.accession == DBD]
    assert len(dbd) == 1
    # Was zuerst kam, bleibt: die Annahmezeit aus der Meldung, nicht 17:30 Uhr.
    assert dbd[0].filed_at == datetime(2026, 7, 31, 16, 21, 2, tzinfo=timezone(timedelta(hours=-4)))


class SometimesMissing(Edgar):
    """EDGAR, bei dem einzelne Abrufe von CBK 404 geben oder scheitern."""

    def __init__(self, answers):
        super().__init__(NOV_24)
        self.answers = answers  # je Abruf von CBK: (Pfadteil, Antwort)
        self.cbk_urls = []

    def get(self, url):
        if CBK not in url:
            return super().get(url)
        self.cbk_urls.append(url)
        reply = self.answers(url, len(self.cbk_urls))
        if isinstance(reply, Exception):
            raise reply
        return super().get(url) if reply else None


def test_missing_filing_is_loaded_from_the_path_of_another_owner():
    """Der Index nennt eine Meldung je Beteiligtem mit eigenem Pfad."""
    conn = storage.connect()
    client = SometimesMissing(lambda url, n: "/2087401/" in url)

    result = form4_backfill.load_day(conn, client, DAY)

    assert (result.new, result.failed, result.not_found) == (8, (), 0)


def test_filing_missing_for_a_moment_is_loaded_at_the_end_of_the_day():
    conn = storage.connect()

    result = form4_backfill.load_day(conn, SometimesMissing(lambda url, n: n > 1), DAY)

    assert (result.new, result.failed, result.not_found) == (8, (), 0)


def test_filing_counts_as_missing_only_after_every_path_was_tried_again():
    client = SometimesMissing(lambda url, n: False)

    result = form4_backfill.load_day(storage.connect(), client, DAY)

    assert result.not_found == len(result.failed) == 1
    assert len(client.cbk_urls) == 3 and len(set(client.cbk_urls)) == 2


def test_network_error_while_trying_again_does_not_count_as_deleted():
    client = SometimesMissing(lambda url, n: OSError("Zeitüberschreitung") if n > 1 else False)

    result = form4_backfill.load_day(storage.connect(), client, DAY)

    assert result.failed == (f"{CBK}: Zeitüberschreitung",)
    assert not result.deleted(date(2026, 12, 31))


def test_three_filings_missing_for_a_moment_are_all_tried_again():
    """Genau so viele, wie noch als gelöscht gelten können."""
    class Once(Edgar):
        def get(self, url):
            name = url.rsplit("/", 1)[-1]
            first = name not in self.requested
            text = super().get(url)
            return None if first and name.startswith((ALDX, CBK, LEE)) else text

    result = form4_backfill.load_day(storage.connect(), Once(NOV_24), DAY)

    assert (result.new, result.failed, result.not_found) == (8, (), 0)
