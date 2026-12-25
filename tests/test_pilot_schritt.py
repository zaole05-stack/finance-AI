"""Tests für den Pilot-Schritt nach jedem Lauf. Nur Schein-Broker, kein Netz."""

from datetime import timedelta
from decimal import Decimal as D

import pytest
from pilot_welt import HOUR, START, Welt
from test_decision import DAY, T0

from finance_ai.broker import BrokerError
from finance_ai.broker.abschaltung import release_shutdown, shutdown_state
from finance_ai.pilot import konto as konten


@pytest.fixture
def w():
    welt = Welt()
    yield welt
    welt.conn.close()


# --- Senden ----------------------------------------------------------------------------


def test_only_orders_of_the_main_portfolio_go_out_once(w):
    order = w.kauf("AAA")
    w.kauf("BBB", portfolio="pilot/insider")
    assert w.schritt().gesendet == 1
    assert w.schritt(T0 + HOUR).gesendet == 0
    assert w.broker.received == [order.id]


def test_orders_from_before_the_account_are_ignored(w):
    w.kauf("AAA", at=START - HOUR)
    assert w.schritt().gesendet == 0


def test_sells_go_out_before_buys(w):
    w.kauf("AAA", "900")  # 9000 von 10000
    w.schritt()
    kauf = w.kauf("BBB", "400", at=T0 + HOUR)  # 8000, geht erst mit dem Erlös
    verkauf = w.verkauf("AAA", "900", at=T0 + HOUR)
    w.schritt(T0 + HOUR)
    assert w.broker.received[1:] == [verkauf.id, kauf.id]
    assert w.broker.positions() == {"BBB": D(400)}


def test_sell_uses_the_quantity_held_at_the_broker(w):
    """Die Simulation rechnet mit anderen Stückzahlen, z. B. nach einem Split."""
    w.kauf("AAA", "100")
    w.schritt()
    w.verkauf("AAA", "50", at=T0 + HOUR)
    w.schritt(T0 + HOUR)
    assert w.broker.positions() == {}


def test_market_closed_sends_nothing_next_session_does(w):
    order = w.kauf("AAA", at=T0 + 8 * HOUR)
    assert w.schritt(T0 + 8 * HOUR).gesendet == 0
    assert w.schritt(T0 + DAY).gesendet == 1
    assert w.broker.received == [order.id]


def test_holiday_sends_nothing(w):
    w.kauf("AAA", at=T0 + DAY + 8 * HOUR)
    assert w.schritt(T0 + 2 * DAY).gesendet == 0  # Thanksgiving
    assert w.schritt(T0 + 3 * DAY).gesendet == 1


def test_buy_expires_after_the_next_session(w):
    order = w.kauf("AAA")
    w.schritt(T0 + DAY + 7 * HOUR)  # Mittwoch nach Schluss
    assert w.ergebnis(order) == "verfallen"
    w.schritt(T0 + 3 * DAY)
    assert w.broker.received == []


def test_too_little_cash_keeps_the_buy_open_until_it_expires(w):
    order = w.kauf("AAA", "2000")
    result = w.schritt()
    assert result.gesendet == 0 and "Bargeld" in " ".join(result.hinweise)
    assert w.ergebnis(order) is None
    w.schritt(T0 + DAY + 7 * HOUR)
    assert w.ergebnis(order) == "verfallen"


def test_money_of_open_buys_is_not_spent_twice(w):
    w.broker.fill_next_partially(D(1))
    w.kauf("AAA", "900")
    w.schritt()  # 8990 stehen noch aus
    w.kauf("BBB", "100", at=T0 + HOUR)
    assert w.schritt(T0 + HOUR).gesendet == 0


def test_no_more_positions_than_allowed(w):
    for ticker in ("AAA", "BBB", "CCC"):
        w.kauf(ticker, "10")
    assert w.schritt().gesendet == 2
    assert len(w.broker.positions()) == 2


def test_held_ticker_is_not_bought_again(w):
    w.kauf("AAA", "10")
    w.schritt()
    w.kauf("AAA", "10", at=T0 + HOUR)
    assert w.schritt(T0 + HOUR).gesendet == 0


def test_missing_price_keeps_the_buy_open(w):
    order = w.kauf("DDD")
    assert "Kein" in " ".join(w.schritt().hinweise)
    assert w.ergebnis(order) is None and w.broker.received == []


def test_buy_is_dropped_when_the_sell_was_already_decided(w):
    """Sonst käme der Kauf nach seinem eigenen Verkauf und bliebe für immer liegen."""
    kauf = w.kauf("AAA", at=T0 + 8 * HOUR)
    verkauf = w.verkauf("AAA", at=T0 + 20 * HOUR)
    assert w.schritt(T0 + DAY).gesendet == 0
    assert (w.ergebnis(kauf), w.ergebnis(verkauf)) == ("entfaellt", "entfaellt")


# --- Störungen beim Senden -------------------------------------------------------------


def test_rejected_buy_is_reported_and_its_sell_dropped(w):
    w.broker.reject_next("Ticker nicht handelbar")
    kauf = w.kauf("AAA")
    w.schritt()
    assert w.meldungen() == [f"order:{kauf.id}"]
    verkauf = w.verkauf("AAA", at=T0 + HOUR)
    w.schritt(T0 + HOUR)
    assert w.ergebnis(verkauf) == "entfaellt"
    assert w.meldungen() == [f"order:{kauf.id}"]


def test_partly_filled_buy_delays_the_sell(w):
    kauf = w.kauf("AAA")
    w.broker.fill_next_partially(D(40))
    w.schritt()
    w.verkauf("AAA", at=T0 + HOUR)
    assert w.schritt(T0 + HOUR).gesendet == 0
    w.broker.fill_rest(kauf.id)
    assert w.schritt(T0 + 2 * HOUR).gesendet == 1
    assert w.broker.positions() == {}


def test_lost_answer_stops_sending_for_this_run_only(w):
    w.broker.timeout_next()
    w.kauf("AAA", "10")
    w.kauf("BBB", "10")
    w.schritt()
    assert len(w.broker.received) == 1 and w.konto.halted_at is None
    w.schritt(T0 + HOUR)
    assert len(w.broker.received) == 2 and w.konto.halted_at is None
    assert w.broker.positions() == {"AAA": D(10), "BBB": D(10)}


def test_sell_that_was_not_sent_stops_the_run_and_goes_out_in_the_next(w):
    w.kauf("AAA")
    w.schritt()
    w.verkauf("AAA", at=T0 + HOUR)
    w.kauf("BBB", at=T0 + HOUR)
    w.broker.refuse_next("keine Verbindung")
    ergebnis = w.schritt(T0 + HOUR)
    assert ergebnis.gesendet == 0 and "AAA: nicht gesendet" in ergebnis.fehler[0]
    assert w.meldungen() == [] and w.broker.positions() == {"AAA": 100}
    assert w.schritt(T0 + 2 * HOUR).gesendet == 2
    assert w.broker.positions() == {"BBB": 100}


def test_buy_that_was_not_sent_still_expires(w):
    order = w.kauf("AAA")
    w.broker.refuse_next("keine Verbindung")
    w.schritt()
    w.schritt(T0 + 2 * DAY)
    assert w.ergebnis(order) == "verfallen" and w.broker.received == []


def test_order_not_sent_three_times_gives_one_push(w):
    w.kauf("AAA")
    for i in range(3):
        w.broker.refuse_next("keine Verbindung")
        w.schritt(T0 + i * HOUR)
    assert len(w.meldungen()) == 1 and w.meldungen()[0].startswith("folge:Broker:")


def test_any_error_while_sending_counts_as_unknown_outcome(w):
    def kaputt(*a):
        raise RuntimeError("Antwort nicht lesbar")

    w.broker.place_order = kaputt
    order = w.kauf("AAA", "10")
    w.kauf("BBB", "10")
    assert "Antwort nicht lesbar" in w.schritt().fehler[0]
    assert [e.client_order_id for e in w.journal.entries()] == [order.id]


def test_order_lost_on_the_way_is_reported_and_never_resent(w):
    w.broker.drop_next()
    order = w.kauf("AAA")
    w.schritt()
    w.schritt(T0 + timedelta(minutes=10))
    assert w.meldungen() == []
    w.schritt(T0 + HOUR)
    assert w.meldungen() == [f"order:{order.id}"] and w.broker.received == []


def test_unknown_outcome_does_not_halt_when_only_that_ticker_differs(w):
    """Ausgeführt, aber der Status ist gerade nicht abrufbar: warten, nicht anhalten."""
    w.broker.timeout_next()
    w.kauf("AAA")
    w.schritt()

    def kaputt(_, **kw):
        raise BrokerError("aus")

    w.broker.order_status = kaputt
    w.kauf("BBB", "10", at=T0 + HOUR)
    assert w.schritt(T0 + HOUR).gesendet == 0
    assert w.konto.halted_at is None


# --- Abgleich --------------------------------------------------------------------------


def test_foreign_position_halts_with_one_push_until_released(w):
    w.broker._positions["CCC"] = D(5)
    w.kauf("AAA")
    for i in range(3):
        assert w.schritt(T0 + i * HOUR).gesendet == 0
    assert len(w.meldungen()) == 1 and w.meldungen()[0].startswith("abweichung:")
    del w.broker._positions["CCC"]
    assert w.schritt(T0 + 3 * HOUR).gesendet == 0  # stimmt wieder, bleibt aber angehalten
    konten.fortsetzen(w.conn, "paper")
    assert w.schritt(T0 + 4 * HOUR).gesendet == 1


def test_second_halt_is_reported_again(w):
    w.broker._positions["CCC"] = D(5)
    w.schritt()
    w.conn.execute("UPDATE meldungen SET sent_at = created_at")
    w.conn.commit()
    konten.fortsetzen(w.conn, "paper")
    w.schritt(T0 + HOUR)
    assert len(w.meldungen()) == 2


def test_difference_that_vanishes_on_the_second_look_is_none(w):
    echte, antworten = w.broker.positions, [{"CCC": D(1)}]
    w.broker.positions = lambda: antworten.pop() if antworten else echte()
    w.kauf("AAA")
    assert w.schritt().gesendet == 1 and w.konto.halted_at is None


# --- Kontowert, Warnungen, Abschaltung -------------------------------------------------


@pytest.mark.parametrize("wert", [D(0), D(-5), D("NaN"), None])
def test_unreadable_account_value_neither_trades_nor_shuts_down(w, wert):
    def account_value():
        if wert is None:
            raise BrokerError("nicht erreichbar")
        return wert

    w.broker.account_value = account_value
    w.kauf("AAA")
    result = w.schritt()
    assert result.gesendet == 0 and result.fehler
    assert shutdown_state(w.conn, "paper") is None and w.konto.halted_at is None


def test_shutdown_stops_buys_and_sells_and_is_reported_once():
    w = Welt(max_loss=D("0.005"))
    w.kauf("AAA", "100")
    w.schritt()
    w.broker.prices["AAA"] = D("9")  # −1 %
    w.verkauf("AAA", at=T0 + HOUR)
    alt = w.kauf("BBB", "10", at=T0 + HOUR)
    for i in (1, 2):
        assert w.schritt(T0 + i * HOUR).gesendet == 0
    assert len(w.meldungen("push")) == len(w.meldungen("mail")) == 1
    assert w.meldungen()[0].startswith("abschaltung:")
    # Nach der Freigabe gilt ein alter Kauf nicht mehr.
    w.schritt(T0 + DAY + 7 * HOUR)
    release_shutdown(w.conn, "paper")
    w.broker.prices["AAA"] = D("10")
    w.schritt(T0 + 3 * DAY)
    assert w.ergebnis(alt) == "verfallen"
    assert w.broker.positions() == {}  # der Verkauf gilt weiter


def test_warning_levels_are_reported_once_until_a_new_high(w):
    def bei(wert, stunde):
        w.broker._cash = D(wert)
        w.schritt(T0 + stunde * HOUR)
        return len(w.meldungen("push")), len(w.meldungen("mail"))

    assert bei(12000, 0) == (0, 0)
    assert bei(10800, 1) == (1, 1)   # genau −10 % vom Höchststand
    assert bei(10700, 2) == (1, 1)
    assert bei(9600, 3) == (2, 2)    # −20 %
    assert bei(10700, 4) == (2, 2)   # erholt, aber kein neuer Höchststand
    assert bei(12100, 5) == (2, 2)
    assert bei(10800, 6) == (3, 3)


def test_first_high_is_the_deposit(w):
    w.broker._cash = D(9000)
    w.schritt()
    assert w.meldungen()[0].startswith("warnung:10:")


# --- Liegen gebliebener Bestand --------------------------------------------------------


def test_leftover_position_is_reported_daily_but_not_resold(w):
    w.kauf("AAA")
    w.schritt()
    w.verkauf("AAA", at=T0 + HOUR)
    w.broker.reject_next("Handel ausgesetzt")
    w.schritt(T0 + HOUR)
    w.schritt(T0 + 2 * HOUR)
    w.schritt(T0 + DAY)
    assert w.meldungen(ohne=("order",)) == ["rest:AAA:2026-11-24", "rest:AAA:2026-11-25"]
    assert len(w.broker.received) == 2


def test_waiting_sell_is_no_leftover(w):
    w.kauf("AAA")
    w.schritt()
    w.verkauf("AAA", at=T0 + 8 * HOUR)
    w.schritt(T0 + 8 * HOUR)
    assert w.meldungen() == []


# --- Meldungen zum Lauf ----------------------------------------------------------------


def test_three_failed_scans_in_a_row_give_one_push(w):
    for i in range(4):
        w.lauf(T0 + i * HOUR, "Scan: SEC nicht erreichbar | Kurse: AAA fehlt" if i else "Scan: x")
        w.schritt(T0 + i * HOUR)
        erwartet = {0: 0, 1: 0, 2: 1, 3: 2}[i]  # nach 3 der Scan, nach 4 auch die Kurse
        assert len(w.meldungen()) == erwartet
    w.lauf(T0 + 4 * HOUR)
    w.schritt(T0 + 4 * HOUR)
    for i in range(5, 8):
        w.lauf(T0 + i * HOUR, "Scan: x")
        w.schritt(T0 + i * HOUR)
    assert len(w.meldungen()) == 3


def test_changed_rules_give_one_push_per_day(w):
    text = ("Entscheidung: Testlauf pilot: Regeln im Code geändert seit dem Start "
            "(Insider.Konfidenz)")
    for i in (0, 1, 24):
        w.lauf(T0 + i * HOUR, text)
        w.schritt(T0 + i * HOUR)
    assert w.meldungen() == ["regeln:2026-11-24", "regeln:2026-11-25"]


def test_broker_unreachable_three_times_gives_one_push(w):
    def aus():
        raise BrokerError("nicht erreichbar")

    w.broker.account_value = aus
    for i in range(4):
        w.schritt(T0 + i * HOUR)
    assert len(w.meldungen()) == 1 and w.meldungen()[0].startswith("folge:Broker:")


def test_without_adapter_the_step_only_reports(w):
    from finance_ai.pilot.schritt import pilot_step

    w.kauf("AAA")
    result = pilot_step(w.conn, w.run, None, w.konto, w.prices, T0)
    assert "Adapter" in result.fehler[0] and w.journal.entries() == []


def test_every_run_is_recorded(w):
    w.kauf("AAA", "10")
    w.schritt()
    [row] = w.conn.execute("SELECT * FROM pilot_laeufe").fetchall()
    assert (row["wert"], row["gesendet"], row["abgleich"], row["fehler"]) == (
        "10000", 1, "Bestände stimmen überein", None)


def test_a_bug_in_one_part_does_not_stop_the_rest(w, monkeypatch):
    from finance_ai.pilot import schritt

    def kaputt(*a, **k):
        raise ZeroDivisionError("x")

    monkeypatch.setattr(schritt, "reconcile_journal", kaputt)
    w.kauf("AAA")
    w.lauf(error="Entscheidung: Regeln im Code geändert")
    result = w.schritt()
    assert result.gesendet == 0 and "ZeroDivisionError" in result.fehler[0]
    assert w.meldungen() == ["regeln:2026-11-24"]




# --- Aus dem Review --------------------------------------------------------------------


def test_outdated_buy_is_never_sent_when_a_run_broke_off(w):
    """Sein Verkauf ist schon abgelegt, der Lauf brach vor dem Kauf ab."""
    w.kauf("BBB", "10", at=T0 + 8 * HOUR)
    kauf = w.kauf("AAA", at=T0 + 9 * HOUR)
    w.verkauf("AAA", at=T0 + 20 * HOUR)
    w.broker.timeout_next()  # BBB: Ausgang unklar, der Lauf endet hier
    w.schritt(T0 + DAY)
    w.schritt(T0 + DAY + HOUR)
    assert w.ergebnis(kauf) == "entfaellt" and "AAA" not in w.broker.positions()


@pytest.mark.parametrize("zuerst", [D(0), D(40)])
def test_running_order_with_unreadable_status_does_not_halt(w, zuerst):
    w.broker.fill_next_partially(zuerst)
    kauf = w.kauf("AAA")
    w.schritt()
    w.broker.fill_rest(kauf.id)
    status = w.broker.order_status

    def kaputt(_, **kw):
        raise BrokerError("429")

    w.broker.order_status = kaputt
    w.schritt(T0 + HOUR)
    assert w.konto.halted_at is None
    w.broker.order_status = status
    w.schritt(T0 + 2 * HOUR)
    assert w.konto.halted_at is None and w.journal.expected_positions() == {"AAA": D(100)}


def test_running_order_the_broker_forgot_is_closed_after_a_day(w):
    w.broker.fill_next_partially(D(40))
    kauf = w.kauf("AAA")
    w.schritt()
    del w.broker._orders[kauf.id]
    w.schritt(T0 + HOUR)
    assert w.journal.get(kauf.id).status.value == "partially_filled"
    w.verkauf("AAA", at=T0 + DAY + HOUR)
    w.schritt(T0 + DAY + HOUR)
    assert w.broker.positions() == {} and f"order:{kauf.id}" in w.meldungen()


def test_position_of_an_ended_test_run_is_reported(w):
    from finance_ai.core.testrun import end_test_run

    w.kauf("AAA")
    w.schritt()
    w.run = end_test_run(w.conn, "pilot", T0 + HOUR)
    w.schritt(T0 + 2 * HOUR)
    assert w.meldungen() == ["rest:AAA:2026-11-24"]


def test_shutdown_message_names_orders_still_running():
    w = Welt(max_loss=D("0.005"))
    w.broker.fill_next_partially(D(0))
    w.kauf("AAA")
    w.schritt()
    w.broker._cash = D(9000)
    w.schritt(T0 + HOUR)
    text = w.conn.execute("SELECT text FROM meldungen WHERE key LIKE 'abschaltung%'").fetchone()[0]
    assert "Kauf AAA" in text and "beim Broker" in text


def test_long_error_series_is_still_one_push(w):
    w.conn.executemany(
        "INSERT INTO operation_runs (test_run, started_at, finished_at, scan_since, new_signals,"
        " orders, error) VALUES ('pilot', ?, ?, ?, 0, 0, 'Scan: x')",
        [((T0 + i * HOUR).isoformat(),) * 3 for i in range(2100)],
    )
    for i in range(2100, 2103):
        w.lauf(T0 + i * HOUR, "Scan: x")
        w.schritt(T0 + i * HOUR)
    assert len(w.meldungen()) == 1


# Geld bewegt sich erst, dann kommt der Befehl.
@pytest.mark.parametrize("vorher, wert, summe", [(12000, 12000, 12000), (10000, 8500, 8500)])
def test_deposit_change_restarts_the_high_at_the_account_value(w, vorher, wert, summe):
    w.broker._cash = D(vorher)
    w.schritt()
    w.broker._cash = D(wert)
    w.schritt(T0 + HOUR)
    bisher = len(w.meldungen())
    konten.einzahlung_setzen(w.conn, "paper", D(summe), w.broker.account_value())
    assert (w.konto.deposit, w.konto.hoechststand, w.konto.warnstufe) == (D(summe), D(wert), 0)
    w.schritt(T0 + 2 * HOUR)
    assert len(w.meldungen()) == bisher
    w.broker._cash = D(wert) * D("0.89")
    w.schritt(T0 + 3 * HOUR)
    assert len(w.meldungen()) == bisher + 1


def test_deposit_that_would_shut_down_at_once_is_refused(w):
    with pytest.raises(ValueError, match="noch nicht"):
        konten.einzahlung_setzen(w.conn, "paper", D(14000), D(10000))
    assert w.konto.deposit == D(10000)


def test_order_running_longer_than_a_day_is_reported_daily(w):
    """Sonst wartete ein Verkauf unbemerkt für immer auf sie."""
    w.broker.fill_next_partially(D(40))
    kauf = w.kauf("AAA")
    w.schritt()
    w.schritt(T0 + HOUR)
    assert w.meldungen() == []
    for stunden in (25, 26):
        w.schritt(T0 + stunden * HOUR)
    assert w.meldungen() == [f"laeuft:{kauf.id}:2026-11-25"]
    text = w.conn.execute("SELECT text FROM meldungen WHERE key LIKE 'laeuft:%'").fetchone()[0]
    # Kann der Broker sie nicht mehr belegen, hilft nur der Eintrag von Hand.
    assert "order-klaeren" in text and kauf.id in text


def test_forgotten_order_with_a_wrong_position_halts_and_can_be_adopted(w):
    from finance_ai.pilot import hand

    w.broker.fill_next_partially(D(40))
    kauf = w.kauf("AAA")
    w.schritt()
    w.broker._positions["AAA"] = D(70)
    del w.broker._orders[kauf.id]
    w.schritt(T0 + HOUR)
    assert w.konto.halted_at is None
    w.schritt(T0 + 25 * HOUR)
    assert w.konto.halted_at
    hand.bestand_uebernehmen(w.conn, w.broker, w.konto, T0 + 26 * HOUR)
    w.schritt(T0 + 27 * HOUR)
    assert w.konto.halted_at is None and w.journal.expected_positions() == {"AAA": D(70)}


def test_order_already_sent_by_a_parallel_run_stops_this_one(w, monkeypatch):
    import sqlite3

    from finance_ai.broker.journal import OrderJournal

    def doppelt(*a):
        raise sqlite3.IntegrityError("UNIQUE")

    w.kauf("AAA")
    monkeypatch.setattr(OrderJournal, "send", doppelt)
    ergebnis = w.schritt()
    assert ergebnis.gesendet == 0 and "in einem anderen Lauf" in ergebnis.hinweise[0]


# --- Aus der Nachprüfung ---------------------------------------------------------------


def test_no_buy_goes_out_after_the_test_run_ended(w):
    from finance_ai.core.testrun import end_test_run

    w.kauf("AAA")
    w.schritt()
    kauf = w.kauf("BBB", "10", at=T0 + 7 * HOUR)
    verkauf = w.verkauf("AAA", at=T0 + 7 * HOUR)
    w.run = end_test_run(w.conn, "pilot", T0 + 8 * HOUR)
    w.schritt(T0 + DAY)
    assert w.ergebnis(kauf) == "entfaellt" and w.broker.positions() == {}
    assert w.journal.get(verkauf.id).filled_quantity == 100


def test_forgotten_order_is_closed_even_when_another_ticker_differs(w):
    w.broker.fill_next_partially(D(40))
    kauf = w.kauf("AAA")
    w.schritt()
    del w.broker._orders[kauf.id]
    w.broker._positions["CCC"] = D(5)
    w.schritt(T0 + 25 * HOUR)
    assert w.konto.halted_at and w.journal.get(kauf.id).status.value == "cancelled"


def test_shutdown_message_does_not_name_an_order_filled_meanwhile():
    w = Welt(max_loss=D("0.005"))
    w.broker.fill_next_partially(D(0))
    kauf = w.kauf("AAA")
    w.schritt()
    w.broker.fill_rest(kauf.id)
    w.broker._cash = D(8000)
    w.schritt(T0 + HOUR)
    text = w.conn.execute("SELECT text FROM meldungen WHERE key LIKE 'abschaltung%'").fetchone()[0]
    assert "Kauf AAA" not in text


def test_warning_comes_again_when_the_high_returns_to_an_old_value(w):
    w.broker._cash = D(8900)
    w.schritt()
    konten.einzahlung_setzen(w.conn, "paper", D(10000), D(10000))
    w.schritt(T0 + HOUR)
    assert [m.split(":")[:2] for m in w.meldungen()] == [["warnung", "10"]] * 2


def test_standstill_without_a_halt_is_pushed_after_three_runs(w):
    """Unterschied nur bei einer laufenden Order: kein Halt, aber es geht nichts hinaus."""
    w.broker.fill_next_partially(D(40))
    kauf = w.kauf("AAA")
    w.schritt()
    w.broker._positions["AAA"] = D(100)
    del w.broker._orders[kauf.id]
    for i in (1, 2):
        w.schritt(T0 + i * HOUR)
    assert w.meldungen() == []
    for i in (3, 4):
        w.schritt(T0 + i * HOUR)
    assert len(w.meldungen()) == 1 and w.meldungen()[0].startswith("folge:Abgleich:")
