"""Tests für Tageskurse im Backtest.

Die Kurse hier sind erfunden und nur nach dem Muster von Yahoo aufgebaut
(geprüft am 26.11.2026 mit AAPL rund um den 4:1-Split vom 31.8.2020):
`Close` ist bereits um Splits bereinigt, `Adj Close` zusätzlich um Dividenden,
`Stock Splits` ist am Split-Tag der Faktor und sonst 0. Echte Yahoo-Daten
gehören nicht ins Repo.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal as D

import pandas as pd
import pytest

from finance_ai.data.sec_company import CompanyInfo, Event
from finance_ai.data.sec_edgar import EASTERN
from finance_ai.paper_trading import daily_prices as dp
from finance_ai.paper_trading.prices import NoPriceError


def frame(rows):
    """rows: (Tag, Open, Close, Adj Close, Split)"""
    index = pd.DatetimeIndex(
        [pd.Timestamp(day).tz_localize("America/New_York") for day, *_ in rows], name="Date"
    )
    return pd.DataFrame(
        {
            "Open": [r[1] for r in rows],
            "Close": [r[2] for r in rows],
            "Adj Close": [r[3] for r in rows],
            "Stock Splits": [r[4] for r in rows],
            "Dividends": [0.0] * len(rows),
        },
        index=index,
    )


# Wie AAPL Ende August 2020: 4:1-Split am 31.8., alle Kurse schon split-bereinigt.
SPLIT = frame([
    ("2020-08-27", 127.0, 125.0, 122.5, 0.0),
    ("2020-08-28", 126.0, 124.8, 122.3, 0.0),
    ("2020-08-31", 127.5, 129.0, 126.4, 4.0),
    ("2020-09-01", 132.8, 134.2, 131.5, 0.0),
])


class FakeYahoo:
    def __init__(self, frames):
        self.frames = frames
        self.calls = []

    def __call__(self, ticker):
        self.calls.append(ticker)
        return dp.bars_from_frame(self.frames.get(ticker, frame([])))


@pytest.fixture
def store(tmp_path):
    yahoo = FakeYahoo({"AAPL": SPLIT, "NEW": SPLIT})
    with dp.DailyPriceStore(tmp_path / "prices.sqlite", fetcher=yahoo) as prices:
        yield prices, yahoo


def test_store_keeps_data_after_reopen(tmp_path):
    yahoo = FakeYahoo({"AAPL": SPLIT})
    with dp.DailyPriceStore(tmp_path / "p.sqlite", fetcher=yahoo) as prices:
        prices.ensure("AAPL")
    with dp.DailyPriceStore(tmp_path / "p.sqlite", fetcher=yahoo) as prices:
        assert prices.ensure("AAPL") is True
        assert len(prices.bars("AAPL")) == 4
    assert yahoo.calls == ["AAPL"]


def test_bars_from_frame_skips_gaps():
    gaps = frame([("2020-08-27", float("nan"), 125.0, 122.5, 0.0), ("2020-08-28", 126.0, 124.8, 122.3, 0.0)])
    bars = dp.bars_from_frame(gaps)
    assert [b.day for b in bars] == [date(2020, 8, 28)]
    assert bars[0] == dp.DailyBar(date(2020, 8, 28), D("126"), D("124.8"), D("122.3"), D("0"))


def test_download_once_also_when_empty(store):
    prices, yahoo = store
    assert prices.ensure("AAPL") is True
    assert prices.ensure("AAPL") is True
    assert prices.ensure("LEHMQ") is False  # delistet, Yahoo liefert nichts
    assert prices.ensure("LEHMQ") is False
    assert yahoo.calls == ["AAPL", "LEHMQ"]  # jeder Ticker genau einmal


def test_ensure_refresh_after(store):
    prices, yahoo = store
    prices.ensure("AAPL")
    prices.ensure("AAPL")
    prices.ensure("AAPL", refresh_after=timedelta(hours=1))
    assert yahoo.calls == ["AAPL"]

    yahoo.frames["AAPL"] = frame([
        ("2020-08-27", 127.0, 125.0, 122.0, 0.0),
        ("2020-09-02", 130.0, 131.0, 128.0, 0.0),
    ])
    assert prices.ensure("AAPL", refresh_after=timedelta(0)) is True
    assert yahoo.calls == ["AAPL", "AAPL"]
    assert [b.day for b in prices.bars("AAPL")] == [date(2020, 8, 27), date(2020, 9, 2)]

    # Eine leere Antwort beim Nachladen ersetzt nichts.
    del yahoo.frames["AAPL"]
    assert prices.ensure("AAPL", refresh_after=timedelta(0)) is True
    assert [b.day for b in prices.bars("AAPL")] == [date(2020, 8, 27), date(2020, 9, 2)]


def test_ensure_refresh_behaelt_verlauf_bei_gekuerzter_antwort(store):
    """Beginnt die neue Antwort später als der Speicher, ist sie gekürzt: nichts ersetzen, melden."""
    prices, yahoo = store
    prices.ensure("AAPL")
    vorher = prices.bars("AAPL")
    yahoo.frames["AAPL"] = frame([("2020-09-02", 130.0, 131.0, 128.0, 0.0)])

    with pytest.raises(dp.TruncatedHistory, match="2020-09-02.*2020-08-27"):
        prices.ensure("AAPL", refresh_after=timedelta(0))

    assert prices.bars("AAPL") == vorher
    assert prices.ensure("AAPL") is True  # Abrufzeit und Anzahl unverändert


class Uhr:
    """Stellt `datetime.now` im Modul auf eine feste, verschiebbare Zeit."""

    def __init__(self, monkeypatch, modul, start):
        self.jetzt = start
        uhr = self

        class _Datetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return uhr.jetzt.astimezone(tz)

        monkeypatch.setattr(modul, "datetime", _Datetime)


@pytest.mark.parametrize("antwort", ["leer", "gekuerzt", "fehler"])
def test_erfolgloser_refresh_wartet_vor_dem_naechsten_versuch(tmp_path, monkeypatch, antwort):
    """Nach einer leeren, gekürzten oder fehlgeschlagenen Antwort nicht bei jedem Aufruf neu laden."""
    uhr = Uhr(monkeypatch, dp, datetime(2026, 12, 18, 18, tzinfo=EASTERN))
    calls = []

    def fetcher(ticker):
        calls.append(uhr.jetzt)
        if len(calls) == 1:
            return dp.bars_from_frame(SPLIT)
        if antwort == "fehler":
            raise RuntimeError("Yahoo nicht erreichbar")
        if antwort == "gekuerzt":
            return dp.bars_from_frame(frame([("2020-09-01", 132.8, 134.2, 131.5, 0.0)]))
        return []

    def versuch(stunden):
        uhr.jetzt += timedelta(hours=stunden)
        try:
            prices.ensure("AAPL", refresh_after=timedelta(hours=12))
        except (RuntimeError, dp.TruncatedHistory):
            pass

    with dp.DailyPriceStore(tmp_path / "kurse.sqlite", fetcher) as prices:
        prices.ensure("AAPL")
        versuch(13)  # Frist abgelaufen: zweiter Abruf, erfolglos
        versuch(1)
        versuch(1)
        assert len(calls) == 2
        versuch(1)  # RETRY_AFTER nach dem erfolglosen Versuch
        assert len(calls) == 3
        assert dp.RETRY_AFTER == timedelta(hours=3)
        assert [b.day for b in prices.bars("AAPL")] == [b.day for b in dp.bars_from_frame(SPLIT)]


def test_kurze_frist_bleibt_kuerzer_als_retry_after(tmp_path, monkeypatch):
    uhr = Uhr(monkeypatch, dp, datetime(2026, 12, 18, 18, tzinfo=EASTERN))
    antworten = [dp.bars_from_frame(SPLIT), [], []]
    with dp.DailyPriceStore(tmp_path / "kurse.sqlite", lambda _: antworten.pop(0)) as prices:
        prices.ensure("AAPL")
        uhr.jetzt += timedelta(hours=2)
        prices.ensure("AAPL", refresh_after=timedelta(hours=1))
        uhr.jetzt += timedelta(hours=1)
        prices.ensure("AAPL", refresh_after=timedelta(hours=1))
        assert antworten == []


def test_source_quotes_open_and_close_in_new_york(store):
    prices, _ = store
    prices.ensure("AAPL")
    source = prices.source()
    # Eine Meldung nach Börsenschluss wird am nächsten Morgen zur Eröffnung gekauft.
    after_close = datetime(2020, 8, 27, 17, 30, tzinfo=EASTERN)
    when, price = source.first_at_or_after("AAPL", after_close)
    assert when == datetime(2020, 8, 28, 9, 30, tzinfo=EASTERN)
    # Eröffnung bereinigt wie der Schluss: 126 × 122,3 / 124,8
    assert price == (D("126") * D("122.3") / D("124.8")).quantize(dp.PRICE_STEP)
    when, price = source.last_at_or_before("AAPL", datetime(2020, 8, 28, 20, tzinfo=EASTERN))
    assert (when, price) == (datetime(2020, 8, 28, 16, 0, tzinfo=EASTERN), D("122.3"))


def test_source_without_data_raises(store):
    prices, _ = store
    with pytest.raises(NoPriceError):
        prices.source().first_at_or_after("LEHMQ", datetime(2020, 1, 1, tzinfo=EASTERN))


def test_raw_close_undoes_later_splits(store):
    prices, _ = store
    prices.ensure("AAPL")
    # Vor dem 4:1-Split war der echte Kurs viermal so hoch.
    assert prices.raw_close("AAPL", date(2020, 8, 28)) == D("124.8") * 4
    assert prices.raw_close("AAPL", date(2020, 8, 31)) == D("129.0")
    # Wochenende: letzter Handelstag davor
    assert prices.raw_close("AAPL", date(2020, 8, 30)) == D("124.8") * 4
    assert prices.raw_close("AAPL", date(2020, 8, 1)) is None


@pytest.mark.parametrize(("raw", "yahoo"), [("BRK.B", "BRK-B"), ("bf/b", "BF-B"), (" dbd ", "DBD")])
def test_yahoo_symbol(raw, yahoo):
    assert dp.yahoo_symbol(raw) == yahoo


@pytest.mark.parametrize(
    ("raw", "candidates"),
    [
        # Echte Schreibweisen aus den SEC-Datensätzen 2008
        ("PFLC.OB", ["PFLC"]),
        ("SOSI:OB", ["SOSI"]),
        ("ACGI.OTC", ["ACGI"]),
        ("SWWI.PK", ["SWWI"]),
        ("ISCA, ISCB", ["ISCA", "ISCB"]),
        ("LEN,LEN.B", ["LEN", "LEN-B"]),
        ("(PULB)", ["PULB"]),
        ('"CKH"', ["CKH"]),
        ("NYSE: RPT", ["RPT"]),
        ("TRY/TRYB", ["TRY", "TRYB"]),
        ("TRX/B", ["TRX-B"]),
        ("LEE ENT", ["LEE"]),
        ("BRK.B", ["BRK-B"]),
        (" dbd ", ["DBD"]),
        ("IFUE-OB", ["IFUE"]),
    ],
)
def test_ticker_candidates(raw, candidates):
    assert dp.ticker_candidates(raw) == candidates


def test_price_check_tries_all_reported_tickers(store):
    prices, yahoo = store
    check = dp.check_price(prices, "OLD, AAPL", company(()), date(2020, 8, 28), D("500"))
    assert (check.status, check.ticker, check.via_current_ticker) == (dp.PriceStatus.OK, "AAPL", False)
    assert yahoo.calls == ["OLD", "AAPL"]


def test_price_check_strips_otc_suffix(store):
    prices, yahoo = store
    assert dp.check_price(prices, "AAPL.OB", company(()), date(2020, 8, 28), D("500")).status is dp.PriceStatus.OK
    assert yahoo.calls == ["AAPL"]


def company(tickers=("NEW",), events=()):
    return CompanyInfo("0000000001", "3578", tickers, (), tuple(events))


def test_price_check_ok(store):
    prices, _ = store
    check = dp.check_price(prices, "AAPL", company(), date(2020, 8, 28), D("500"))
    assert (check.status, check.ticker, check.via_current_ticker) == (dp.PriceStatus.OK, "AAPL", False)


def test_price_check_uses_current_ticker(store):
    prices, _ = store
    check = dp.check_price(prices, "OLD", company(("NEW",)), date(2020, 8, 28), D("499"))
    assert (check.status, check.ticker, check.via_current_ticker) == (dp.PriceStatus.OK, "NEW", True)


def test_price_check_detects_reused_ticker(store):
    prices, _ = store
    # Gemeldet 30 USD, Yahoo kennt das Kürzel aber mit ~500 USD: andere Firma.
    check = dp.check_price(prices, "AAPL", company(()), date(2020, 8, 28), D("30"))
    assert check.status is dp.PriceStatus.MISMATCH


def test_price_check_tolerance_is_25_percent(store):
    prices, _ = store
    raw = D("124.8") * 4
    assert dp.check_price(prices, "AAPL", company(()), date(2020, 8, 28), raw * D("0.81")).status is dp.PriceStatus.OK
    assert dp.check_price(prices, "AAPL", company(()), date(2020, 8, 28), raw * D("0.79")).status is dp.PriceStatus.MISMATCH


def test_price_check_missing(store):
    prices, _ = store
    check = dp.check_price(prices, "LEHMQ", company(()), date(2008, 6, 2), D("30"))
    assert (check.status, check.ticker) == (dp.PriceStatus.MISSING, None)


def test_vanish_reason():
    day = date(2008, 6, 2)
    takeover = company(events=[Event(date(2009, 3, 1), "DEFM14A"), Event(date(2009, 5, 1), "25-NSE")])
    bankrupt = company(events=[Event(date(2008, 9, 15), "8-K 1.03"), Event(date(2008, 12, 1), "DEFM14A")])
    earlier = company(events=[Event(date(2007, 1, 1), "8-K 1.03")])
    assert takeover.vanish_reason(day) is dp_reason("TAKEOVER")
    # Insolvenz hat Vorrang: Wer nach der Pleite verkauft wird, ist trotzdem pleite.
    assert bankrupt.vanish_reason(day) is dp_reason("BANKRUPTCY")
    # Nur Ereignisse nach dem Signal zählen.
    assert earlier.vanish_reason(day) is dp_reason("UNKNOWN")
    assert company().vanish_reason(day) is dp_reason("UNKNOWN")


def dp_reason(name):
    from finance_ai.data.sec_company import VanishReason

    return VanishReason[name]


class _Answers:
    """Antworten von Yahoo in Reihenfolge, ohne Netz und ohne Wartezeit.

    Eine Ausnahme in der Liste wird geworfen, alles andere zurückgegeben.
    """

    def __init__(self, monkeypatch, *answers):
        self.answers = list(answers)
        self.calls = 0
        monkeypatch.setattr(dp, "_yahoo_frame", self)
        monkeypatch.setattr(dp.clock, "sleep", lambda seconds: None)

    def __call__(self, ticker):
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class _HttpError(Exception):
    """Wie die HTTP-Ausnahme von yfinance: trägt die Antwort mit Statuscode."""

    def __init__(self, status):
        super().__init__(f"HTTP Error {status}")
        self.response = type("Response", (), {"status_code": status})()


def _delisted():
    from yfinance.exceptions import YFTzMissingError

    return YFTzMissingError("LEHMQ")


def _no_period():
    from yfinance.exceptions import YFInvalidPeriodError

    return YFInvalidPeriodError("XYZ", "max", "1d, 5d")


@pytest.mark.parametrize("unknown", [_delisted, _no_period, lambda: _HttpError(404)])
def test_ticker_unknown_to_yahoo_has_no_prices(monkeypatch, unknown):
    yahoo = _Answers(monkeypatch, unknown())

    assert dp.fetch_yahoo_daily("LEHMQ") == []
    assert yahoo.calls == 1  # eindeutige Antwort, kein zweiter Versuch


def test_failed_call_is_tried_again(monkeypatch):
    yahoo = _Answers(monkeypatch, TimeoutError("timed out"), _HttpError(502), SPLIT)

    assert dp.fetch_yahoo_daily("AAPL") == dp.bars_from_frame(SPLIT)
    assert yahoo.calls == 3


def test_outage_is_an_error_not_an_empty_answer(monkeypatch):
    _Answers(monkeypatch, *[_HttpError(502)] * 4)

    with pytest.raises(_HttpError):
        dp.fetch_yahoo_daily("AAPL")


def test_outage_leaves_no_mark_in_the_store(tmp_path):
    """Sonst gilt der Ticker nach einer Störung für immer als „ohne Kurse“."""
    answers = [TimeoutError("timed out"), dp.bars_from_frame(SPLIT)]

    def yahoo(ticker):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    with dp.DailyPriceStore(tmp_path / "p.sqlite", fetcher=yahoo) as prices:
        with pytest.raises(TimeoutError):
            prices.ensure("AAPL")
        assert prices.ensure("AAPL") is True


@pytest.mark.network
def test_live_yahoo_unknown_ticker_is_empty_without_waiting():
    started = datetime.now()
    assert dp.fetch_yahoo_daily("ZZZZQQ") == []  # nie vergeben
    assert dp.fetch_yahoo_daily("AAI") == []  # delistet
    assert datetime.now() - started < timedelta(seconds=10)


@pytest.mark.network
def test_live_yahoo_daily():
    # IWM (Russell-2000-ETF) gibt es seit 2000. Nicht DBD: Nach der Insolvenz
    # 2023 führt Yahoo unter DBD nur noch die neuen Aktien ab August 2023.
    bars = dp.fetch_yahoo_daily("IWM")
    assert bars and bars[0].day < date(2006, 1, 1)
    assert all(b.open > 0 and b.close > 0 for b in bars[-20:])
    assert max(b.day for b in bars) > date.today() - timedelta(days=10)
