"""Tests für Eingriffe von Hand, Befehle und die Anbindung an den stündlichen Lauf."""

import subprocess
import sys
from dataclasses import replace
from decimal import Decimal as D

import pytest
from pilot_welt import HOUR, Welt
from test_decision import DAY, T0

from finance_ai import betrieb
from finance_ai.broker import FakeBroker, OrderStatus
from finance_ai.broker.abschaltung import shutdown_state
from finance_ai.core import storage
from finance_ai.core.testrun import get_test_run
from finance_ai.pilot import __main__ as cli
from finance_ai.pilot import hand, lauf
from finance_ai.pilot import konto as konten
from finance_ai.pilot.hand import NichtMoeglich

NACHTS = T0 + 10 * HOUR


@pytest.fixture
def w(tmp_path):
    welt = Welt(tmp_path / "test.sqlite")
    yield welt
    welt.conn.close()


# --- Notfall-Verkauf -------------------------------------------------------------------


def test_emergency_sell_closes_the_position_and_drops_the_later_sell(w):
    w.kauf("AAA")
    w.schritt()
    entry = hand.notverkauf(w.conn, w.broker, w.konto, "aaa", T0 + HOUR)
    assert entry.filled_quantity == 100 and w.broker.positions() == {}
    spaeter = w.verkauf("AAA", at=T0 + 2 * HOUR)
    w.schritt(T0 + 2 * HOUR)
    assert w.ergebnis(spaeter) == "entfaellt" and w.konto.halted_at is None


def test_emergency_sell_works_after_shutdown_and_halt():
    w = Welt(max_loss=D("0.005"))
    w.kauf("AAA")
    w.schritt()
    w.broker.prices["AAA"] = D(9)
    w.broker._positions["CCC"] = D(1)
    w.schritt(T0 + HOUR)
    assert shutdown_state(w.conn, "paper") and w.konto.halted_at
    hand.notverkauf(w.conn, w.broker, w.konto, "AAA", T0 + 2 * HOUR)
    assert "AAA" not in w.broker.positions()


@pytest.mark.parametrize("at, ticker, grund", [
    (NACHTS, "AAA", "Börse ist geschlossen"), (T0 + HOUR, "BBB", "kein Bestand"),
])
def test_emergency_sell_refuses_with_a_reason(w, at, ticker, grund):
    w.kauf("AAA")
    w.schritt()
    with pytest.raises(NichtMoeglich, match=grund):
        hand.notverkauf(w.conn, w.broker, w.konto, ticker, at)


def test_emergency_sell_waits_for_an_open_order(w):
    w.kauf("AAA")
    w.schritt()
    w.broker.fill_next_partially(D(10))
    hand.notverkauf(w.conn, w.broker, w.konto, "AAA", T0 + HOUR)
    with pytest.raises(NichtMoeglich, match="läuft noch ein Verkauf"):
        hand.notverkauf(w.conn, w.broker, w.konto, "AAA", T0 + HOUR)


def test_emergency_sell_is_not_blocked_by_a_running_buy(w):
    w.broker.fill_next_partially(D(40))
    w.kauf("AAA")
    w.schritt()
    assert hand.notverkauf(w.conn, w.broker, w.konto, "AAA", T0 + HOUR).filled_quantity == 40


# --- Bestand übernehmen ----------------------------------------------------------------


def test_adopting_the_broker_positions_ends_a_difference(w):
    """Von Hand beim Broker verkauft, oder ein Split: Das Journal lernt den echten Bestand."""
    w.kauf("AAA", "100")
    w.schritt()
    w.broker._positions = {"AAA": D(200), "CCC": D(5)}  # Split und fremder Bestand
    w.schritt(T0 + HOUR)
    assert w.konto.halted_at
    hand.bestand_uebernehmen(w.conn, w.broker, w.konto, T0 + 2 * HOUR)
    konten.fortsetzen(w.conn, "paper")
    w.schritt(T0 + 3 * HOUR)
    assert w.konto.halted_at is None
    assert w.journal.expected_positions() == {"AAA": D(200), "CCC": D(5)}


def test_adopting_refuses_holdings_other_than_us_stocks(w):
    """Eine Option im Journal belegte einen Platz, und kein Halt wiese mehr auf sie hin."""
    w.kauf("AAA", "100")
    w.schritt()
    w.broker._positions = {"AAA": D(100), "FREMD:OPT:AAA 270115C00010000": D(1)}
    konten.anhalten(w.conn, "paper", "Bestand weicht ab", T0 + HOUR)
    with pytest.raises(NichtMoeglich, match="FREMD:OPT"):
        hand.bestand_uebernehmen(w.conn, w.broker, w.konto, T0 + 2 * HOUR)
    assert w.journal.expected_positions() == {"AAA": D(100)}
    assert w.konto.halted_at


@pytest.mark.parametrize("stoerung", ["drop_next", "teilweise"])
def test_adopting_is_refused_while_an_order_is_running(w, stoerung):
    """Sonst zählte die Korrektur Stücke, die später noch als Ausführung kommen."""
    if stoerung == "teilweise":
        w.broker.fill_next_partially(D(40))
    else:
        w.broker.drop_next()
    w.kauf("AAA")
    w.schritt()
    with pytest.raises(NichtMoeglich, match="läuft noch"):
        hand.bestand_uebernehmen(w.conn, w.broker, w.konto, T0 + HOUR / 6)


# --- Befehle ---------------------------------------------------------------------------


def befehl(path, *args, at=T0):
    return cli.main(["--db", str(path), *args], clock=lambda: at)


ANLEGEN = ["konto-anlegen", "--konto", "paper", "--testlauf", "p1", "--name", "Pilot",
           "--owner", "a", "--adapter", "offen", "--einzahlung", "5000"]


def test_create_account_with_its_own_short_test_run(tmp_path, capsys):
    path = tmp_path / "neu.sqlite"
    assert befehl(path, *ANLEGEN, "--haltedauer-tage", "2", "--abschaltgrenze", "0.005") == 0
    conn = storage.connect(path)
    run, konto = get_test_run(conn, "p1"), konten.laden(conn, "paper")
    assert run.settings.rules.start_cash == 5000 and run.settings.rules.holding_period == 2 * DAY
    assert (konto.test_run, konto.deposit, konto.max_loss) == ("p1", D(5000), D("0.005"))
    # Die allgemeinen Einstellungen bleiben, wie sie sind.
    from finance_ai.core.settings import load_settings
    assert load_settings(conn).rules.holding_period == 91 * DAY
    conn.close()
    with pytest.raises(SystemExit, match="gibt es schon"):
        befehl(path, *ANLEGEN)
    andere = ["p2" if a == "p1" else "paper " if a == "paper" else a for a in ANLEGEN]
    with pytest.raises(SystemExit, match="gibt es schon"):
        befehl(path, *andere)
    conn = storage.connect(path)
    assert get_test_run(conn, "p2") is None
    conn.close()


@pytest.mark.parametrize("extra", [["--haltedauer-tage", "2"], ["--abschaltgrenze", "0.3"]])
@pytest.mark.parametrize("konto", ["live", "echt"])
def test_only_paper_accounts_take_test_shortcuts(tmp_path, extra, konto):
    path = tmp_path / "neu.sqlite"
    args = [konto if a == "paper" else a for a in ANLEGEN]
    with pytest.raises(SystemExit, match="mit paper beginnt"):
        befehl(path, *args, *extra)
    conn = storage.connect(path)
    assert get_test_run(conn, "p1") is None
    conn.close()


def test_bad_deposit_creates_nothing(tmp_path):
    path = tmp_path / "neu.sqlite"
    with pytest.raises(SystemExit):
        befehl(path, *["-5" if a == "5000" else a for a in ANLEGEN])
    conn = storage.connect(path)
    assert get_test_run(conn, "p1") is None
    conn.close()


def test_status_names_what_is_missing(w, tmp_path, capsys):
    w.broker._positions["CCC"] = D(5)
    w.schritt()
    assert befehl(tmp_path / "test.sqlite", "status", "--konto", "paper") == 0
    out = capsys.readouterr().out
    for teil in ("angehalten", "Mail: nicht eingerichtet", "Push: nicht eingerichtet",
                 "Kein Adapter", "1 Meldung nicht zugestellt", "Handelskalender bis 31.12.2028"):
        assert teil in out


def test_emergency_sell_command_needs_confirmation_and_adapter(w, tmp_path, monkeypatch, capsys):
    w.kauf("AAA")
    w.schritt()
    args = ["notverkauf", "--konto", "paper", "--ticker", "AAA"]
    path = tmp_path / "test.sqlite"
    with pytest.raises(SystemExit, match="Adapter"):
        befehl(path, *args, "--bestaetigen")
    monkeypatch.setattr(cli, "broker_fuer", lambda konto: w.broker)
    with pytest.raises(SystemExit, match="bestaetigen"):
        befehl(path, *args)
    w.broker.refuse_next("keine Verbindung")
    with pytest.raises(SystemExit, match="Nicht ausgeführt: keine Verbindung"):
        befehl(path, *args, "--bestaetigen")
    assert w.broker.positions()
    assert befehl(path, *args, "--bestaetigen") == 0
    assert w.broker.positions() == {}


def test_continue_release_and_deposit_commands(tmp_path, monkeypatch, capsys):
    path = tmp_path / "db.sqlite"
    w = Welt(path, max_loss=D("0.005"))
    w.broker._cash = D(9000)
    w.broker._positions["CCC"] = D(5)
    w.schritt()
    assert w.konto.halted_at and shutdown_state(w.conn, "paper")
    monkeypatch.setattr(cli, "broker_fuer", lambda konto: w.broker)
    uebernehmen = ["fortsetzen", "--konto", "paper", "--bestand-uebernehmen"]
    with pytest.raises(SystemExit, match="bestaetigen"):
        befehl(path, *uebernehmen)
    assert befehl(path, *uebernehmen, "--bestaetigen") == 0
    out = capsys.readouterr().out
    assert "CCC: 0 -> 5 Stück" in out and "noch abgeschaltet" in out
    assert w.konto.halted_at is None and w.journal.expected_positions() == {"CCC": D(5)}
    with pytest.raises(SystemExit, match="bestaetigen"):
        befehl(path, "freigeben", "--konto", "paper")
    assert befehl(path, "freigeben", "--konto", "paper", "--bestaetigen") == 0
    assert shutdown_state(w.conn, "paper") is None
    w.broker._cash = D(12000)
    with pytest.raises(SystemExit, match="bestaetigen"):
        befehl(path, "einzahlung", "--konto", "paper", "--summe", "12000")
    assert befehl(path, "einzahlung", "--konto", "paper", "--summe", "12000", "--bestaetigen") == 0
    assert (w.konto.deposit, w.konto.hoechststand) == (D(12000), w.broker.account_value())
    w.conn.close()


def test_unknown_account(tmp_path):
    with pytest.raises(SystemExit, match="gibt es nicht"):
        befehl(tmp_path / "neu.sqlite", "status", "--konto", "x")


# --- Anbindung an `betrieb lauf` -------------------------------------------------------


def test_run_without_pilot_account_does_nothing(w):
    w.conn.execute("DELETE FROM pilot_konten")
    assert lauf.nach_dem_lauf(w.conn, w.run, w.prices, T0) is None
    assert w.conn.execute("SELECT COUNT(*) FROM meldungen").fetchone()[0] == 0


class Kanal:
    def __init__(self, kaputt=False):
        self.kaputt, self.gesendet = kaputt, []

    def send(self, betreff, text):
        if self.kaputt:
            raise RuntimeError("aus")
        self.gesendet.append(betreff)


def test_after_the_run_orders_and_messages_go_out(w, monkeypatch):
    monkeypatch.setattr(lauf, "broker_fuer", lambda konto: w.broker)
    mail, push = Kanal(kaputt=True), Kanal()
    monkeypatch.setattr(lauf, "kanaele_aus_env", lambda: ({"mail": mail, "push": push}, []))
    w.kauf("AAA")
    w.broker.reject_next("nein")
    zeile = lauf.nach_dem_lauf(w.conn, w.run, w.prices, T0)
    assert zeile.startswith("Pilot paper") and len(push.gesendet) == 1
    lauf.nach_dem_lauf(w.conn, w.run, w.prices, T0 + 7 * HOUR)
    mail.kaputt = False
    lauf.nach_dem_lauf(w.conn, w.run, w.prices, T0 + 8 * HOUR)
    assert len(mail.gesendet) == 1 and len(push.gesendet) == 1


def test_a_crash_in_the_pilot_does_not_break_the_run(w, monkeypatch):
    def kaputt(*a):
        raise ZeroDivisionError("x")

    monkeypatch.setattr(lauf, "pilot_step", kaputt)
    zeile = lauf.nach_dem_lauf(w.conn, w.run, w.prices, T0)
    assert "FEHLER" in zeile and "ZeroDivisionError" in zeile


def test_hourly_run_calls_the_pilot_before_the_heartbeat(w, tmp_path, monkeypatch, capsys):
    reihenfolge = []
    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.org")
    monkeypatch.setattr(betrieb, "run_once", lambda conn, run, *a, **k: betrieb.OperationRun(
        run.id, T0, T0, T0, T0, 0, 0, (), None, None))
    monkeypatch.setattr(lauf, "broker_fuer",
                        lambda konto: reihenfolge.append("pilot") or FakeBroker(D(1), {}))
    monkeypatch.setattr(betrieb, "_heartbeat", lambda: reihenfolge.append("lebenszeichen"))
    args = ["--db", str(tmp_path / "test.sqlite"), "lauf", "--testlauf", "pilot"]
    assert betrieb.main(args, clock=lambda: T0) == 0
    assert reihenfolge == ["pilot", "lebenszeichen"]
    assert "Pilot paper" in capsys.readouterr().out


def test_status_shows_why_a_channel_does_not_work(w, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FINANCE_AI_PUSH_URL", "http://unsicher.example")
    befehl(tmp_path / "test.sqlite", "status", "--konto", "paper")
    assert "FINANCE_AI_PUSH_URL" in capsys.readouterr().out


def test_message_probe_needs_both_channels(monkeypatch, capsys):
    mail, push = Kanal(), Kanal(kaputt=True)
    monkeypatch.setattr(cli, "kanaele_aus_env", lambda: ({"mail": mail}, []))
    assert cli.main(["meldung-testen"]) == 1
    monkeypatch.setattr(cli, "kanaele_aus_env", lambda: ({"mail": mail, "push": push}, []))
    assert cli.main(["meldung-testen"]) == 1
    push.kaputt = False
    assert cli.main(["meldung-testen"]) == 0
    assert len(mail.gesendet) == 3 and "push: gesendet" in capsys.readouterr().out


def test_odd_characters_do_not_break_a_redirected_output(w, tmp_path, monkeypatch):
    """Umgeleitet schreibt Windows cp1252, die Texte vom Broker können alles enthalten."""
    import io
    import sys

    ausgabe = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", ausgabe)
    konten.anhalten(w.conn, "paper", "Grund \u2192 \u4e2d", T0)
    assert befehl(tmp_path / "test.sqlite", "status", "--konto", "paper") == 0


def test_odd_characters_do_not_stop_the_hourly_run(w, monkeypatch):
    import io
    import sys

    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="cp1252"))
    monkeypatch.setattr(lauf, "pilot_step", lambda *a: _wirf("\u2192"))
    print(lauf.nach_dem_lauf(w.conn, w.run, w.prices, T0), flush=True)


def _wirf(text):
    raise RuntimeError(text)


def test_status_lists_undelivered_messages_with_the_reason(w, tmp_path, capsys):
    from finance_ai.meldungen import KanalFehler, melden, zustellen

    class Aus:
        def send(self, betreff, text):
            raise KanalFehler("HTTP 500")

    melden(w.conn, "paper", "k1", ("push",), "Betreff eins", "T", T0)
    zustellen(w.conn, {"push": Aus()}, T0)
    befehl(tmp_path / "test.sqlite", "status", "--konto", "paper", at=T0 + 4 * DAY)
    out = capsys.readouterr().out
    assert "Betreff eins" in out and "HTTP 500" in out and "zu alt" in out


def test_emergency_sell_closes_a_sell_the_broker_forgot(w):
    w.kauf("AAA")
    w.schritt()
    w.broker.fill_next_partially(D(40))
    erster = hand.notverkauf(w.conn, w.broker, w.konto, "AAA", T0 + HOUR)
    del w.broker._orders[erster.client_order_id]
    hand.notverkauf(w.conn, w.broker, w.konto, "AAA", T0 + 26 * HOUR)
    assert w.broker.positions() == {} and w.journal.expected_positions() == {}


@pytest.mark.parametrize("uebernehmen", [[], ["--bestand-uebernehmen", "--bestaetigen"]])
def test_settled_states_are_not_reported_afterwards(tmp_path, monkeypatch, uebernehmen):
    path = tmp_path / "db.sqlite"
    w = Welt(path, max_loss=D("0.005"))
    w.broker._cash = D(9000)
    w.broker._positions["CCC"] = D(5)
    w.schritt()
    monkeypatch.setattr(cli, "broker_fuer", lambda konto: w.broker)
    zustand = ("abschaltung", "abweichung")
    assert [k.split(":")[0] for k in w.meldungen(ohne=("warnung",))] == list(zustand)
    befehl(path, "fortsetzen", "--konto", "paper", *uebernehmen)
    assert [k.split(":")[0] for k in w.meldungen(ohne=("warnung",))] == ["abschaltung"]
    befehl(path, "freigeben", "--konto", "paper", "--bestaetigen")
    assert w.meldungen(ohne=("warnung",)) == [] and w.meldungen("mail", ohne=("warnung",)) == []
    w.conn.close()


# --- IBKR-Adapter ----------------------------------------------------------------------


def test_status_works_without_gateway_and_settings(w, tmp_path, monkeypatch, capsys):
    from finance_ai.broker import ibkr

    def verboten():
        raise AssertionError("status darf sich nicht verbinden")

    monkeypatch.setattr(ibkr, "_neues_ib", verboten)
    monkeypatch.delenv("FINANCE_AI_IBKR_ACCOUNT", raising=False)
    w.conn.execute("UPDATE pilot_konten SET adapter = 'ibkr-paper'")
    w.conn.commit()
    assert befehl(tmp_path / "test.sqlite", "status", "--konto", "paper") == 0
    assert "Adapter: vorhanden" in capsys.readouterr().out


def test_pilot_loads_without_the_ibkr_library():
    """ib_async ist ein Extra. Erst das Verbinden braucht es."""
    code = "import sys, finance_ai.pilot.__main__; sys.exit('ib_async' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_missing_settings_are_a_broker_error(w, monkeypatch):
    from finance_ai.broker import BrokerError
    from finance_ai.pilot.adapter import broker_fuer

    monkeypatch.delenv("FINANCE_AI_IBKR_ACCOUNT", raising=False)
    with pytest.raises(BrokerError, match="FINANCE_AI_IBKR_ACCOUNT"):
        broker_fuer(replace(w.konto, adapter="ibkr-paper")).account_value()


@pytest.mark.parametrize("name, adapter", [("paper-x", "ibkr"), ("live", "ibkr-paper")])
def test_new_account_refuses_unknown_adapter_and_paper_adapter_for_real_money(
    tmp_path, name, adapter
):
    with pytest.raises(SystemExit):
        befehl(tmp_path / "neu.sqlite", "konto-anlegen", "--konto", name, "--testlauf", "t",
               "--name", "T", "--owner", "a", "--adapter", adapter, "--einzahlung", "5000")


def test_run_and_commands_close_the_connection(w, tmp_path, monkeypatch):
    zu = []
    w.broker.close = lambda: zu.append(1)
    monkeypatch.setattr(lauf, "broker_fuer", lambda konto: w.broker)
    monkeypatch.setattr(cli, "broker_fuer", lambda konto: w.broker)
    lauf.nach_dem_lauf(w.conn, w.run, w.prices, T0)
    assert zu == [1]
    with pytest.raises(SystemExit):  # ohne --bestaetigen
        befehl(tmp_path / "test.sqlite", "einzahlung", "--konto", "paper", "--summe", "1")
    assert zu == [1, 1]


# --- Unklare Order von Hand klären -----------------------------------------------------


def _unklar(w):
    w.broker.drop_next()
    order = w.kauf("AAA")
    w.schritt()
    assert w.journal.get(order.id).status is OrderStatus.PENDING
    return order


def test_status_names_the_id_of_a_running_order(w, tmp_path, capsys):
    order = _unklar(w)
    befehl(tmp_path / "test.sqlite", "status", "--konto", "paper")
    assert order.id in capsys.readouterr().out


@pytest.mark.parametrize("angaben, status, bestand", [
    (["--nicht-angekommen"], OrderStatus.LOST, {}),
    (["--ausgefuehrt", "100", "--kurs", "10"], OrderStatus.FILLED, {"AAA": D(100)}),
    (["--ausgefuehrt", "40", "--kurs", "10"], OrderStatus.CANCELLED, {"AAA": D(40)}),
])
def test_settle_an_unclear_order_by_hand(w, tmp_path, angaben, status, bestand):
    order = _unklar(w)
    args = ["order-klaeren", "--konto", "paper", "--id", order.id, *angaben]
    with pytest.raises(SystemExit, match="bestaetigen"):
        befehl(tmp_path / "test.sqlite", *args)
    assert w.journal.get(order.id).status is OrderStatus.PENDING
    assert befehl(tmp_path / "test.sqlite", *args, "--bestaetigen") == 0
    assert w.journal.get(order.id).status is status
    assert w.journal.expected_positions() == bestand


@pytest.mark.parametrize("angaben", [
    ["--ausgefuehrt", "101", "--kurs", "10"], ["--ausgefuehrt", "0", "--kurs", "10"],
    ["--ausgefuehrt", "NaN", "--kurs", "10"], ["--ausgefuehrt", "10", "--kurs", "0"],
    ["--ausgefuehrt", "10"],
])
def test_settling_refuses_impossible_numbers(w, tmp_path, angaben):
    order = _unklar(w)
    with pytest.raises(SystemExit):
        befehl(tmp_path / "test.sqlite", "order-klaeren", "--konto", "paper", "--id", order.id,
               *angaben, "--bestaetigen")
    assert w.journal.get(order.id).status is OrderStatus.PENDING


def test_settling_asks_the_broker_first(w, tmp_path, monkeypatch):
    """Was der Broker selbst belegt, trägt niemand von Hand anders ein."""
    monkeypatch.setattr(cli, "broker_fuer", lambda konto: w.broker)
    w.broker.fill_next_partially(D(40))
    offen = w.kauf("AAA")
    w.schritt()
    args = ["order-klaeren", "--konto", "paper", "--nicht-angekommen", "--bestaetigen", "--id"]
    with pytest.raises(SystemExit, match="noch beim Broker"):
        befehl(tmp_path / "test.sqlite", *args, offen.id)
    w.broker.fill_rest(offen.id)
    with pytest.raises(SystemExit, match="filled"):
        befehl(tmp_path / "test.sqlite", *args, offen.id)
    assert w.journal.expected_positions() == {"AAA": D(100)}
    with pytest.raises(SystemExit, match="gibt es nicht"):
        befehl(tmp_path / "test.sqlite", *args, "x")


def _antwortet_nicht(fehler):
    def order_status(client_order_id, **_):
        raise fehler
    return order_status


def test_settling_stops_when_the_broker_cannot_be_asked(w, tmp_path, monkeypatch):
    """Gateway aus oder Client-ID belegt: Dann weiß der Broker es vielleicht doch."""
    from finance_ai.broker import BrokerError
    order = _unklar(w)
    monkeypatch.setattr(cli, "broker_fuer", lambda konto: w.broker)
    w.broker.order_status = _antwortet_nicht(BrokerError("ConnectionRefusedError"))
    with pytest.raises(SystemExit, match="ConnectionRefusedError"):
        befehl(tmp_path / "test.sqlite", "order-klaeren", "--konto", "paper", "--id", order.id,
               "--nicht-angekommen", "--bestaetigen")
    assert w.journal.get(order.id).status is OrderStatus.PENDING


def test_settling_by_hand_when_the_broker_cannot_prove_it(w, tmp_path, monkeypatch):
    from finance_ai.broker import NotProvable
    order = _unklar(w)
    monkeypatch.setattr(cli, "broker_fuer", lambda konto: w.broker)
    w.broker.order_status = _antwortet_nicht(NotProvable("stammt nicht von heute"))
    assert befehl(tmp_path / "test.sqlite", "order-klaeren", "--konto", "paper", "--id",
                  order.id, "--nicht-angekommen", "--bestaetigen") == 0
    assert w.journal.get(order.id).status is OrderStatus.LOST
