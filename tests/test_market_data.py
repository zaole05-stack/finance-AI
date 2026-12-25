import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pandas as pd
import pytest

from finance_ai.core import storage
from finance_ai.core.models import MAIN_PORTFOLIO, Order, Side
from finance_ai.paper_trading.costs import CostModel
from finance_ai.paper_trading.engine import simulate
from finance_ai.paper_trading.market_data import (
    HOUR,
    AdjustmentPendingError,
    Bar,
    CachedPriceSource,
    UnclearAdjustmentError,
    bars_from_frame,
    fetch_yahoo_hourly,
)
from finance_ai.paper_trading.prices import NoPriceError


def t(hour: int, minute: int = 0, day: int = 24) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=UTC)


# Drei Stundenbalken: 14:30–15:30, 15:30–16:30, 16:30–17:30 (UTC)
BARS = [
    Bar("IWM", t(14, 30), t(15, 30), D("100"), D("101")),
    Bar("IWM", t(15, 30), t(16, 30), D("102"), D("103")),
    Bar("IWM", t(16, 30), t(17, 30), D("104"), D("105")),
]


def fake_fetcher(bars):
    calls = []

    def fetch(ticker, start, end):
        calls.append((ticker, start, end))
        return [b for b in bars if b.ticker == ticker.upper()]

    fetch.calls = calls
    return fetch


@pytest.fixture
def source():
    conn = storage.connect()
    src = CachedPriceSource(conn, fake_fetcher(BARS), clock=lambda: t(18))
    src.download("iwm", t(0), t(23))
    yield src
    conn.close()


def test_download_skips_unfinished_bars():
    conn = storage.connect()
    src = CachedPriceSource(conn, fake_fetcher(BARS), clock=lambda: t(17))
    # Der dritte Balken endet erst 17:30 und ist um 17:00 noch offen.
    assert src.download("IWM", t(0), t(23)) == 2
    with pytest.raises(NoPriceError):
        src.first_at_or_after("IWM", t(16, 0))


def test_download_without_data_raises():
    src = CachedPriceSource(storage.connect(), fake_fetcher([]), clock=lambda: t(18))
    with pytest.raises(NoPriceError, match="730 Tage"):
        src.download("IWM", t(0), t(23))


def test_order_fills_at_next_bar_open(source):
    assert source.first_at_or_after("IWM", t(14, 30)) == (t(14, 30), D("100"))
    assert source.first_at_or_after("IWM", t(14, 45)) == (t(15, 30), D("102"))
    with pytest.raises(NoPriceError):
        source.first_at_or_after("IWM", t(16, 31))


def test_close_is_not_visible_before_bar_end(source):
    # 15:29: Der erste Balken läuft noch, bekannt ist nur sein Eröffnungskurs.
    assert source.last_at_or_before("IWM", t(15, 29)) == (t(14, 30), D("100"))
    # 15:30: Schluss Balken 1 und Eröffnung Balken 2 fallen zusammen → Eröffnung gilt.
    assert source.last_at_or_before("IWM", t(15, 30)) == (t(15, 30), D("102"))
    # Nach dem letzten Balken gilt sein Schlusskurs.
    assert source.last_at_or_before("IWM", t(20)) == (t(17, 30), D("105"))
    with pytest.raises(NoPriceError):
        source.last_at_or_before("IWM", t(14, 29))


def test_redownload_overwrites_adjusted_prices(source):
    adjusted = [Bar("IWM", t(14, 30), t(15, 30), D("99"), D("100"))]
    source._fetcher = fake_fetcher(adjusted)
    source.download("IWM", t(0), t(23))
    assert source.first_at_or_after("IWM", t(14, 30)) == (t(14, 30), D("99"))
    assert source.last_at_or_before("IWM", t(20)) == (t(17, 30), D("105"))


def test_unknown_ticker(source):
    with pytest.raises(NoPriceError):
        source.first_at_or_after("XYZ", t(14))


def test_bars_from_frame_converts_timezone_and_skips_gaps():
    index = pd.DatetimeIndex(
        ["2026-11-24 09:30", "2026-11-24 10:30", "2026-11-24 11:30"], tz="America/New_York"
    )
    frame = pd.DataFrame(
        {"Open": [265.029999, float("nan"), 262.899994], "Close": [265.420013, 1.0, 262.51001]},
        index=index,
    )
    bars = bars_from_frame("iwm", frame, HOUR)
    assert [b.start for b in bars] == [t(14, 30), t(16, 30)]
    assert bars[0].end == t(15, 30)
    assert bars[0].open == D("265.029999")
    assert bars[0].ticker == "IWM"


def test_bar_validation():
    with pytest.raises(ValueError):
        Bar("X", t(15), t(14), D("1"), D("1"))
    with pytest.raises(ValueError):
        Bar("X", datetime(2026, 1, 1), datetime(2026, 1, 1, 1), D("1"), D("1"))
    with pytest.raises(ValueError):
        Bar("X", t(14), t(15), D("0"), D("1"))


def test_simulate_on_cached_prices(source):
    order = Order(MAIN_PORTFOLIO, "IWM", Side.BUY, D("1"), t(14, 30), ("s1",), "Test")
    costs = CostModel(fee_fixed=D("0"), slippage_rate=D("0"), tax_rate=D("0"))
    accounts = simulate([order], source, D("1000"), costs)[MAIN_PORTFOLIO]
    assert accounts.immediate.fills[0].quote == D("100")
    assert accounts.delayed.fills[0].quote == D("102")
    assert accounts.immediate.market_value(t(20), source) == D("1005")


def test_prices_survive_reopening(tmp_path):
    path = tmp_path / "kurse.sqlite"
    conn = storage.connect(path)
    CachedPriceSource(conn, fake_fetcher(BARS), clock=lambda: t(18)).download("IWM", t(0), t(23))
    conn.close()
    reopened = CachedPriceSource(storage.connect(path), fake_fetcher([]))
    assert reopened.first_at_or_after("IWM", t(14))[1] == D("100")


@pytest.mark.network
def test_live_yahoo_hourly():
    end = datetime.now(UTC)
    bars = fetch_yahoo_hourly("IWM", end - timedelta(days=10), end)
    assert bars, "Yahoo hat keine Stundenkurse geliefert"
    assert all(b.end - b.start == HOUR for b in bars)
    assert all(b.start.utcoffset() is not None for b in bars)


# --- Splits und andere Anpassungen der Kursreihe (Lückenanalyse, Befund 4) ---

COSTS0 = CostModel(fee_fixed=D("0"), slippage_rate=D("0"), tax_rate=D("0"))


def hourly(ticker, day, prices, first_hour=14):
    """Ein Balken je Stunde ab 14:30 UTC, Eröffnung = Schluss = Preis."""
    return [
        Bar(ticker, t(first_hour + i, 30, day), t(first_hour + i + 1, 30, day), D(p), D(p))
        for i, p in enumerate(prices)
    ]


def split_source(old_bars, now):
    conn = storage.connect()
    src = CachedPriceSource(conn, fake_fetcher(old_bars), clock=lambda: now, adjust=True)
    src.download("ABC", t(0, day=1), now)
    return src


def test_split_rescales_older_bars_and_is_recorded():
    old = hourly("ABC", 20, ["90"] * 4) + hourly("ABC", 23, ["100"] * 4)
    src = split_source(old, t(20, day=23))
    # Am 24. liefert Yahoo die letzten Tage halbiert (Split 2:1) plus neue Balken.
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["50"] * 4) + hourly("ABC", 24, ["51"] * 2))
    src._clock = lambda: t(20, day=24)
    src.download("ABC", t(0, day=23), t(20, day=24))

    # Auch der Balken vom 20., den der neue Abruf nicht enthält, ist jetzt halbiert.
    assert src.first_at_or_after("ABC", t(0, day=20)) == (t(14, 30, day=20), D("45"))
    assert src.adjustments("ABC") == [(t(20, day=24), D("0.5"))]
    assert src.split_factor_since("ABC", t(12, day=24)) == D("0.5")
    assert src.split_factor_since("ABC", t(20, day=24)) == D("1")
    assert src.split_factor_since("XYZ", t(0, day=1)) == D("1")


def test_split_only_before_the_first_unchanged_bar():
    # Yahoo hatte die Balken nach dem Split schon in neuer Größe geliefert,
    # die davor noch unbereinigt. Erst der neue Abruf bereinigt die alten.
    old = hourly("ABC", 20, ["90"] * 2) + hourly("ABC", 23, ["100", "100", "100", "50", "50"])
    src = split_source(old, t(20, day=23))
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["50", "50", "50", "50", "50"]))
    src._clock = lambda: t(21, day=23)
    src.download("ABC", t(0, day=23), t(21, day=23))

    assert src.first_at_or_after("ABC", t(0, day=20))[1] == D("45")
    # Ab dem Ende des ersten Balkens in neuer Größe (18:30) sah der Agent neue Kurse.
    assert src.adjustments("ABC") == [(t(18, 30, day=23), D("0.5"))]


def test_order_before_the_first_new_size_bar_closed_is_converted():
    """Um 17:45 läuft der erste Balken in neuer Größe noch. Der Lauf kennt nur den alten Kurs."""
    old = hourly("ABC", 23, ["100", "100", "100"])
    src = split_source(old, t(17, 45, day=23))
    buy = Order(MAIN_PORTFOLIO, "ABC", Side.BUY, D("10"), t(17, 45, day=23), ("s1",), "Kauf zu 100")
    src._fetcher = fake_fetcher(old + hourly("ABC", 23, ["50", "50"], first_hour=17))
    src._clock = lambda: t(20, day=23)
    src.download("ABC", t(0, day=23), t(20, day=23))
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["50"] * 5))  # erst jetzt rechnet Yahoo um
    src._clock = lambda: t(21, day=23)
    src.download("ABC", t(0, day=23), t(21, day=23))

    account = simulate([buy], src, D("2000"), COSTS0)[MAIN_PORTFOLIO].immediate
    assert account.fills[0].quantity == D("20")
    assert account.cash == D("1000")


def test_reverse_split_factor_is_snapped_to_simple_ratio():
    old = hourly("ABC", 23, ["0.333333"] * 4)
    src = split_source(old, t(20, day=23))
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["3.333333"] * 4))
    src._clock = lambda: t(21, day=23)
    src.download("ABC", t(0, day=23), t(21, day=23))
    assert src.adjustments("ABC") == [(t(21, day=23), D("10"))]


@pytest.mark.parametrize(
    "new_prices",
    [
        ["100", "100", "100", "97"],  # nur der letzte Balken korrigiert
        ["50", "100", "100", "100"],  # ein einzelner früher Ausreißer
        ["50", "60", "100", "100"],  # kein einheitlicher Faktor
        ["100.05", "100.05", "100.05", "100.05"],  # unter der Schwelle
    ],
)
def test_no_adjustment_without_clear_uniform_factor(new_prices):
    old = hourly("ABC", 20, ["90"] * 2) + hourly("ABC", 23, ["100"] * 4)
    src = split_source(old, t(20, day=23))
    src._fetcher = fake_fetcher(hourly("ABC", 23, new_prices))
    src._clock = lambda: t(21, day=23)
    src.download("ABC", t(0, day=23), t(21, day=23))
    assert src.adjustments("ABC") == []
    assert src.first_at_or_after("ABC", t(0, day=20))[1] == D("90")


def test_simulate_keeps_money_and_value_through_split():
    old = hourly("ABC", 23, ["100"] * 4)
    src = split_source(old, t(20, day=23))
    buy = Order(MAIN_PORTFOLIO, "ABC", Side.BUY, D("10"), t(14, 30, day=23), ("s1",), "Kauf")
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["50"] * 4) + hourly("ABC", 24, ["55"] * 2))
    src._clock = lambda: t(20, day=24)
    src.download("ABC", t(0, day=23), t(20, day=24))
    # Der Agent kennt nur seine Orders: Er verkauft die 10 Stück, die er gekauft hat.
    sell = Order(MAIN_PORTFOLIO, "ABC", Side.SELL, D("10"), t(15, 30, day=24), ("s1",), "Verkauf")

    held = simulate([buy], src, D("2000"), COSTS0)[MAIN_PORTFOLIO].immediate
    assert held.fills[0].quantity == D("20")
    assert held.cash == D("1000")
    assert held.market_value(t(20, day=24), src) == D("2100")

    closed = simulate([buy, sell], src, D("2000"), COSTS0)[MAIN_PORTFOLIO].immediate
    assert closed.positions == []
    assert closed.cash == D("2100")


def test_partial_sell_after_split_sells_same_share():
    src = split_source(hourly("ABC", 23, ["100"] * 4), t(20, day=23))
    buy = Order(MAIN_PORTFOLIO, "ABC", Side.BUY, D("10"), t(14, 30, day=23), ("s1",), "Kauf")
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["50"] * 4) + hourly("ABC", 24, ["50"] * 2))
    src._clock = lambda: t(20, day=24)
    src.download("ABC", t(0, day=23), t(20, day=24))
    sell = Order(MAIN_PORTFOLIO, "ABC", Side.SELL, D("4"), t(14, 30, day=24), ("s1",), "Teil")

    account = simulate([buy, sell], src, D("2000"), COSTS0)[MAIN_PORTFOLIO].immediate
    assert account.position("ABC").quantity == D("12")
    assert account.fills[1].quantity == D("8")


def split_between_23_and_24():
    """Split 2:1 in der Nacht zum 24., erkannt am 24. um 20:00. Kurs 100, danach 50."""
    src = split_source(hourly("ABC", 23, ["100"] * 4), t(20, day=23))
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["50"] * 4) + hourly("ABC", 24, ["50"] * 4))
    src._clock = lambda: t(20, day=24)
    src.download("ABC", t(0, day=23), t(20, day=24))
    return src


def abc(side, quantity, at):
    return Order(MAIN_PORTFOLIO, "ABC", side, D(quantity), at, ("s1",), "Test")


def test_second_partial_sell_after_split_sells_the_rest():
    orders = [
        abc(Side.BUY, "10", t(14, 30, day=23)),
        abc(Side.SELL, "4", t(14, 30, day=24)),
        abc(Side.SELL, "3", t(15, 30, day=24)),
        abc(Side.SELL, "3", t(16, 30, day=24)),
    ]
    account = simulate(orders, split_between_23_and_24(), D("2000"), COSTS0)[MAIN_PORTFOLIO].immediate
    assert [f.quantity for f in account.fills] == [D("20"), D("8"), D("6"), D("6")]
    assert account.positions == []
    assert account.cash == D("2000")


def test_new_position_after_split_does_not_count_the_old_one():
    orders = [
        abc(Side.BUY, "10", t(14, 30, day=23)),
        abc(Side.SELL, "10", t(15, 30, day=23)),
        abc(Side.BUY, "10", t(16, 30, day=23)),
        abc(Side.SELL, "5", t(14, 30, day=24)),
    ]
    account = simulate(orders, split_between_23_and_24(), D("2000"), COSTS0)[MAIN_PORTFOLIO].immediate
    assert account.fills[-1].quantity == D("10")
    assert account.position("ABC").quantity == D("10")


def test_buy_from_the_run_that_saw_the_split_is_not_converted():
    # Der Lauf um 20:00 lädt erst die Kurse (Split erkannt) und entscheidet dann
    # mit dem neuen Kurs 50. Seine Order rechnet schon in neuen Stück.
    src = split_source(hourly("ABC", 23, ["100"] * 4), t(20, day=23))
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["50"] * 4) + hourly("ABC", 24, ["50"] * 2))
    src._clock = lambda: t(20, 0, day=24) + timedelta(seconds=3)  # Uhr läuft weiter
    src.download("ABC", t(0, day=23), t(20, day=24))
    buy = Order(MAIN_PORTFOLIO, "ABC", Side.BUY, D("20"), t(20, day=24), ("s1",), "Kauf")
    src._fetcher = fake_fetcher(hourly("ABC", 25, ["50"] * 2))
    src._clock = lambda: t(20, day=25)
    src.download("ABC", t(0, day=25), t(20, day=25))

    account = simulate([buy], src, D("2000"), COSTS0)[MAIN_PORTFOLIO].immediate
    assert account.fills[0].quantity == D("20")
    assert account.cash == D("1000")


def test_sell_of_everything_counted_also_sells_split_shares():
    # Der zweite Kauf scheitert am Bargeld, der Agent zählt ihn trotzdem mit.
    src = split_source(hourly("ABC", 23, ["100"] * 4), t(20, day=23))
    buys = [
        Order(MAIN_PORTFOLIO, "ABC", Side.BUY, D("10"), t(14, 30, day=23), ("s1",), "Kauf"),
        Order(MAIN_PORTFOLIO, "ABC", Side.BUY, D("5"), t(15, 30, day=23), ("s2",), "Kauf"),
    ]
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["50"] * 4) + hourly("ABC", 24, ["50"] * 2))
    src._clock = lambda: t(20, day=24)
    src.download("ABC", t(0, day=23), t(20, day=24))
    sell = Order(MAIN_PORTFOLIO, "ABC", Side.SELL, D("15"), t(14, 30, day=24), ("s1", "s2"), "Ende")

    account = simulate([*buys, sell], src, D("1200"), COSTS0)[MAIN_PORTFOLIO].immediate
    assert len(account.rejections) == 1
    assert account.positions == []


def test_split_detected_despite_revised_latest_bar():
    old = hourly("ABC", 20, ["90"] * 2) + hourly("ABC", 23, ["100", "100", "100", "50", "50"])
    src = split_source(old, t(20, day=23))
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["50", "50", "50", "50", "48"]))
    src._clock = lambda: t(21, day=23)
    src.download("ABC", t(0, day=23), t(21, day=23))
    assert src.adjustments("ABC") == [(t(18, 30, day=23), D("0.5"))]


def test_adjustment_is_decided_under_the_write_lock(tmp_path, monkeypatch):
    """Dashboard und Lauf laden womöglich gleichzeitig. Ohne Sperre beim Vergleich
    rechneten beide dieselben alten Balken um, der Faktor zählte doppelt."""
    import sqlite3

    db = tmp_path / "kurse.sqlite"
    conn = storage.connect(db)
    src = CachedPriceSource(conn, fake_fetcher(hourly("ABC", 23, ["100"] * 4)),
                            clock=lambda: t(20, day=23), adjust=True)
    src.download("ABC", t(0, day=23), t(20, day=23))
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["50"] * 4))
    src._clock = lambda: t(21, day=23)
    locked = []
    original = CachedPriceSource._apply_adjustment

    def probe(self, bars, seen_at):
        other = sqlite3.connect(db, timeout=0)
        try:
            other.execute("BEGIN IMMEDIATE")
            locked.append(False)
            other.rollback()
        except sqlite3.OperationalError:
            locked.append(True)
        finally:
            other.close()
        return original(self, bars, seen_at)

    monkeypatch.setattr(CachedPriceSource, "_apply_adjustment", probe)
    src.download("ABC", t(0, day=23), t(21, day=23))
    assert locked == [True]
    assert src.adjustments("ABC") == [(t(21, day=23), D("0.5"))]
    conn.close()


# --- Anpassung erkennbar, aber Faktor nicht eindeutig (Review zu PR 40) ---


def unclear_source():
    """Gespeichert: 20. und 23. in alter Größe. Yahoo liefert Split 2:1 und eine
    Dividende (Stichtag 23., 16:30) auf einmal, also zwei verschiedene Faktoren."""
    old = hourly("ABC", 20, ["90"] * 2) + hourly("ABC", 23, ["100"] * 5)
    src = split_source(old, t(20, day=23))
    new = hourly("ABC", 23, ["49", "49", "50", "50", "50"]) + hourly("ABC", 24, ["50"] * 2)
    src._fetcher = fake_fetcher(new)
    src._clock = lambda: t(20, day=24)
    return src


def all_bars(src):
    return src._conn.execute("SELECT * FROM price_bars ORDER BY ticker, bar_start").fetchall()


def test_unclear_factor_stores_nothing_and_is_an_error():
    src = unclear_source()
    before = all_bars(src)
    with pytest.raises(UnclearAdjustmentError, match="ABC.*nicht eindeutig"):
        src.download("ABC", t(0, day=23), t(20, day=24))
    assert all_bars(src) == before
    assert src.adjustments("ABC") == []
    assert list(src.unclear) == ["ABC"]


def test_unclear_factor_does_not_roll_back_the_callers_transaction():
    src = unclear_source()
    src._conn.execute("INSERT INTO price_adjustments VALUES ('XYZ', '2026-11-01', '2')")
    with pytest.raises(UnclearAdjustmentError):
        src.download("ABC", t(0, day=23), t(20, day=24))
    assert len(src.adjustments("XYZ")) == 1


def test_unclear_factor_stays_an_error_after_the_window_has_moved_on():
    # Ohne längeres Fenster gäbe es nach einer Woche keine Überlappung mehr, und
    # die neuen Kurse kämen doch neben die alten.
    src = unclear_source()
    everything = src._fetcher("ABC", None, None) + [
        Bar("ABC", datetime(2026, 12, 4, 14, 30, tzinfo=UTC),
            datetime(2026, 12, 4, 15, 30, tzinfo=UTC), D("50"), D("50"))
    ]
    src._fetcher = lambda ticker, start, end: [b for b in everything if start <= b.start < end]
    now = datetime(2026, 12, 4, 20, tzinfo=UTC)
    src._clock = lambda: now
    before = all_bars(src)
    with pytest.raises(UnclearAdjustmentError):
        src.download("ABC", now - timedelta(days=7), now)
    assert all_bars(src) == before


def test_split_is_found_although_the_ticker_was_not_tracked_for_weeks():
    src = split_source(hourly("ABC", 2, ["100"] * 4), t(20, day=2))
    everything = hourly("ABC", 2, ["50"] * 4) + hourly("ABC", 24, ["51"] * 2)
    src._fetcher = lambda ticker, start, end: [b for b in everything if start <= b.start < end]
    src._clock = lambda: t(20, day=24)
    src.download("ABC", t(0, day=17), t(20, day=24))
    assert src.adjustments("ABC") == [(t(20, day=24), D("0.5"))]


def test_split_with_too_few_stored_bars_is_unclear():
    src = split_source(hourly("ABC", 23, ["100"] * 2), t(20, day=23))
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["50"] * 2) + hourly("ABC", 24, ["50"] * 2))
    src._clock = lambda: t(20, day=24)
    with pytest.raises(UnclearAdjustmentError):
        src.download("ABC", t(0, day=23), t(20, day=24))


def test_small_uneven_corrections_are_stored():
    # Kleine Korrekturen und Dividenden dürfen einen Ticker nicht sperren.
    src = split_source(hourly("ABC", 23, ["100"] * 5), t(20, day=23))
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["99", "99.5", "99.7", "99.8", "100"]))
    src._clock = lambda: t(21, day=23)
    assert src.download("ABC", t(0, day=23), t(21, day=23)) == 5
    assert src.unclear == {}


def test_unclear_mark_is_cleared_by_the_next_good_download():
    src = unclear_source()
    with pytest.raises(UnclearAdjustmentError):
        src.download("ABC", t(0, day=23), t(20, day=24))
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["50"] * 5))
    src.download("ABC", t(0, day=23), t(20, day=24))
    assert src.unclear == {}


def test_yahoo_switching_between_old_and_new_prices_after_a_split_keeps_working():
    """Liefert Yahoo nach dem Split noch einmal alte Kurse, gelten beide Umrechnungen ab demselben Balken."""
    first = datetime(2026, 11, 2, 14, 30, tzinfo=UTC)
    hour = timedelta(hours=1)
    starts = [first + i * hour for i in range(12)]
    split = starts[6]
    state = {"now": split, "before": D(100)}

    def fetch(ticker, start, end):
        return [
            Bar(ticker, s, s + hour, price, price)
            for s in starts
            if start <= s < end
            for price in [state["before"] if s < split else D(50)]
        ]

    src = CachedPriceSource(storage.connect(":memory:"), fetch, clock=lambda: state["now"],
                            adjust=True)
    for hours, before in ((0, 100), (2, 50), (3, 100), (4, 50), (5, 100), (6, 50)):
        state.update(now=split + hours * hour, before=D(before))
        src.download("XYZ", first, state["now"])
        expected = D(before) / 100
        assert src.split_factor_since("XYZ", first) == expected
        assert src.first_at_or_after("XYZ", first) == (first, D(before))


def test_dividend_factor_is_not_rounded_away():
    """0.995 liegt nah an 1. Gerundet bliebe die Dividende in den alten Kursen unberücksichtigt."""
    src = split_source(hourly("ABC", 23, ["200"] * 4), t(20, day=23))
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["199"] * 4) + hourly("ABC", 24, ["199"] * 4))
    src._clock = lambda: t(20, day=24)
    src.download("ABC", t(0, day=23), t(20, day=24))
    assert [f for _, f in src.adjustments("ABC")] == [D("0.995")]


def test_bar_that_ends_right_now_is_stored():
    src = split_source(hourly("ABC", 24, ["10", "11"]), t(16, 30))
    assert src.last_at_or_before("ABC", t(16, 30)) == (t(16, 30), D("11"))


@pytest.mark.parametrize(("close", "next_open"), [("11", "10"), ("10", "11")])
def test_latest_price_wins_not_the_highest(close, next_open):
    bars = [
        Bar("ABC", t(14, 30), t(15, 30), D("10"), D(close)),
        Bar("ABC", t(15, 30), t(16, 30), D(next_open), D("12")),
    ]
    src = split_source(bars, t(17))
    assert src.last_at_or_before("ABC", t(15, 45)) == (t(15, 30), D(next_open))
    assert src.last_at_or_before("ABC", t(15, 15)) == (t(14, 30), D("10"))


def test_reverse_split_halves_the_shares_and_keeps_the_value():
    """Zusammenlegung 1:2 in der Nacht zum 24.: halb so viele Stück, doppelter Kurs."""
    src = split_source(hourly("ABC", 23, ["100"] * 4), t(20, day=23))
    src._fetcher = fake_fetcher(hourly("ABC", 23, ["200"] * 4) + hourly("ABC", 24, ["200"] * 4))
    src._clock = lambda: t(20, day=24)
    src.download("ABC", t(0, day=23), t(20, day=24))
    orders = [abc(Side.BUY, "10", t(14, 30, day=23)), abc(Side.SELL, "4", t(14, 30, day=24))]
    account = simulate(orders, src, D("2000"), COSTS0)[MAIN_PORTFOLIO].immediate
    assert [f.quantity for f in account.fills] == [D("5"), D("2")]
    assert account.cash == D("1400")  # 2000 - 1000 + 400


def test_sell_without_a_position_is_rejected():
    order = abc(Side.SELL, "4", t(14, 30, day=24))
    account = simulate([order], split_between_23_and_24(), D("2000"), COSTS0)[MAIN_PORTFOLIO].immediate
    assert [r.order_id for r in account.rejections] == [order.id]
    assert account.fills == [] and account.cash == D("2000")


# --- Nur der Lauf übernimmt Anpassungen (Review zu PR 40, Befund 1) ---


def test_download_without_adjust_right_stores_nothing_on_a_split():
    """Das Dashboard lädt ohne Anpassungsrecht. Sieht es einen Split, speichert es nichts."""
    src = split_source(hourly("ABC", 23, ["100"] * 4), t(20, day=23))
    dashboard = CachedPriceSource(
        src._conn, fake_fetcher(hourly("ABC", 23, ["50"] * 4) + hourly("ABC", 24, ["50"] * 2)),
        clock=lambda: t(20, 10, day=24),
    )
    before = all_bars(src)
    with pytest.raises(AdjustmentPendingError, match="ABC.*nächste Lauf"):
        dashboard.download("ABC", t(0, day=23), t(20, 10, day=24))
    assert isinstance(AdjustmentPendingError("x"), NoPriceError)
    assert all_bars(src) == before
    assert src.adjustments("ABC") == []


def test_dashboard_refresh_during_a_run_does_not_double_its_buy():
    """Nachgestellt: Der Lauf beginnt um 20:00, das Dashboard lädt um 20:10 und
    sieht den Split 2:1. Früher galt die Anpassung ab 20:10, der Lauf entschied
    aber um 20:00 schon mit dem neuen Kurs, und seine Order wurde noch einmal
    umgerechnet (40 statt 20 Stück)."""
    src = split_source(hourly("ABC", 23, ["100"] * 4), t(20, day=23))
    new = hourly("ABC", 23, ["50"] * 4) + hourly("ABC", 24, ["50"] * 2)
    dashboard = CachedPriceSource(src._conn, fake_fetcher(new), clock=lambda: t(20, 10, day=24))
    with pytest.raises(AdjustmentPendingError):
        dashboard.download("ABC", t(0, day=23), t(20, 10, day=24))
    run = CachedPriceSource(src._conn, fake_fetcher(new), clock=lambda: t(20, 15, day=24),
                            adjust=True)
    run.download("ABC", t(0, day=23), t(20, day=24))
    price = run.last_at_or_before("ABC", t(20, day=24))[1]
    buy = Order(MAIN_PORTFOLIO, "ABC", Side.BUY, D(1000) / price, t(20, day=24), ("s1",), "Kauf")
    run._fetcher = fake_fetcher(hourly("ABC", 25, ["50"] * 2))
    run._clock = lambda: t(20, day=25)
    run.download("ABC", t(0, day=25), t(20, day=25))

    account = simulate([buy], run, D("4000"), COSTS0)[MAIN_PORTFOLIO].immediate
    assert account.fills[0].quantity == D("20")
    assert account.cash == D("3000")


# --- Gesperrten Ticker auflösen (Review zu PR 40, Befund 2) ---


def test_locked_ticker_has_no_current_price_for_this_run():
    """Nach unklarer Anpassung stehen nur alte Kurse in alter Größe da. Der Lauf
    darf damit nicht kaufen, sondern meldet „kein aktueller Kurs“."""
    src = unclear_source()
    with pytest.raises(UnclearAdjustmentError):
        src.download("ABC", t(0, day=23), t(20, day=24))
    with pytest.raises(UnclearAdjustmentError, match="ABC"):
        src.last_at_or_before("ABC", t(20, day=24))


def test_manual_factor_unlocks_the_ticker():
    """A setzt den Faktor von Hand. Danach passt die Überlappung, und der Ticker
    bekommt wieder Kurse. Ältere Orders rechnen mit dem Faktor um."""
    src = unclear_source()
    with pytest.raises(UnclearAdjustmentError):
        src.download("ABC", t(0, day=23), t(20, day=24))
    src._clock = lambda: t(21, day=24)

    assert src.set_factor("abc", D("0.5")) == 7
    assert src.first_at_or_after("ABC", t(0, day=20)) == (t(14, 30, day=20), D("45"))
    assert src.adjustments("ABC") == [(t(21, day=24), D("0.5"))]
    assert src.unclear == {}

    src._clock = lambda: t(22, day=24)
    src.download("ABC", t(0, day=23), t(22, day=24))
    assert src.last_at_or_before("ABC", t(22, day=24))[1] == D("50")
    assert src.split_factor_since("ABC", t(14, 30, day=23)) == D("0.5")


@pytest.mark.parametrize("factor", ["0", "-1"])
def test_manual_factor_must_be_positive(factor):
    src = unclear_source()
    with pytest.raises(ValueError, match="größer als 0"):
        src.set_factor("ABC", D(factor))


def test_manual_factor_needs_stored_prices():
    src = CachedPriceSource(storage.connect(), fake_fetcher([]), clock=lambda: t(20))
    with pytest.raises(NoPriceError, match="XYZ"):
        src.set_factor("XYZ", D("0.5"))
