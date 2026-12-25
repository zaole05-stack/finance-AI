"""Tests für die tägliche Mail."""

from datetime import timedelta
from decimal import Decimal as D

import pytest
from pilot_welt import HOUR, Welt
from test_decision import DAY, T0

from finance_ai.pilot import tagesmail

ABEND = T0 + 7 * HOUR  # Dienstag, 17 Uhr in New York


@pytest.fixture
def w():
    welt = Welt()
    yield welt
    welt.conn.close()


def mail(w, at):
    """Legt die Mail ab, falls fällig, und gibt (Betreff, Text) zurück."""
    if not tagesmail.ablegen(w.conn, w.run, w.konto, w.prices, at):
        return None
    return tuple(w.conn.execute(
        "SELECT betreff, text FROM meldungen WHERE key LIKE 'tagesmail%' ORDER BY id DESC"
    ).fetchone())


def zugestellt(w):
    w.conn.execute("UPDATE meldungen SET sent_at = created_at")
    w.conn.commit()


def test_mail_is_due_once_after_half_past_four(w):
    assert mail(w, T0 + 6 * HOUR) is None  # 16:00 New York
    assert mail(w, T0 + 6 * HOUR + timedelta(minutes=30)) is not None
    assert mail(w, ABEND) is None
    assert mail(w, ABEND + DAY) is not None


def test_mail_of_the_day_is_made_up_for_the_next_morning(w):
    betreff, _ = mail(w, T0 + 23 * HOUR)
    assert "24.11.2026" in betreff


def test_day_without_trading_says_so(w):
    betreff, _ = mail(w, ABEND + 2 * DAY)  # Thanksgiving
    assert "kein Handel" in betreff and "26.11.2026" in betreff


def test_mail_shows_value_changes_and_distances(w):
    w.schritt()
    mail(w, ABEND)
    zugestellt(w)
    w.broker._cash = D(12000)
    w.schritt(T0 + DAY)
    w.broker._cash = D(11000)
    w.schritt(T0 + DAY + HOUR)
    betreff, text = mail(w, ABEND + DAY)
    assert "11.000,00" in betreff
    for teil in ("seit der letzten Mail: +10,0 %", "seit der Einzahlung: +10,0 %",
                 "unter dem Höchststand 12.000,00: -8,3 %", "Abschaltung bei 7.500,00"):
        assert teil in text


def test_mail_compares_with_the_etf(w):
    w.schritt()
    assert "IWM seit dem Start: +0,0 %" in mail(w, ABEND)[1]


def test_mail_lists_trades_with_signal_and_link(w):
    w.kauf("AAA", "100")
    w.schritt()
    text = mail(w, ABEND)[1]
    assert "Kauf AAA: 100 von 100 Stück zu 10,00 (filled)" in text
    assert "AAA Kauf 1" in text and "https://www.sec.gov/AAA/insider/1" in text
    # Am nächsten Tag steht der Kauf nicht noch einmal da, die Position aber schon.
    zugestellt(w)
    text = mail(w, ABEND + DAY)[1]
    assert "Kauf AAA:" not in text
    assert "AAA: 100 Stück, Einstieg 10,00, jetzt 10,00 (+0,0 %), Haltedauer bis 26.11.2026" in text


def test_trades_of_missed_days_are_in_the_next_mail(w):
    w.kauf("AAA")
    w.schritt()
    betreff, text = mail(w, ABEND + 3 * DAY)  # Laptop drei Tage aus
    assert "Kauf AAA" in text and "3 Tage" in text


def test_mail_lists_orders_that_never_went_out_and_errors(w):
    w.lauf(T0, "Scan: SEC nicht erreichbar")
    w.lauf(T0 + HOUR, "Scan: SEC nicht erreichbar")
    order = w.kauf("DDD", at=T0 - 3 * timedelta(minutes=20))
    w.schritt()
    w.schritt(T0 + DAY + 6 * HOUR)
    text = mail(w, ABEND + DAY)[1]
    assert "2 × Scan: SEC nicht erreichbar" in text
    assert "Kauf DDD verfallen" in text
    assert w.ergebnis(order) == "verfallen"


def test_halt_and_shutdown_are_on_top():
    w = Welt(max_loss=D("0.005"))
    w.broker._positions["CCC"] = D(5)
    w.broker._cash = D(9000)
    w.schritt()
    text = mail(w, ABEND)[1]
    assert text.index("ABGESCHALTET") < text.index("ANGEHALTEN") < text.index("Kontowert")


def test_without_any_account_value_the_mail_still_comes(w):
    betreff, text = mail(w, ABEND)
    assert "Kontowert unbekannt" in betreff and "Kontowert" in text


def test_missing_prices_do_not_stop_the_mail(w):
    from finance_ai.paper_trading.prices import StaticPriceSource

    w.kauf("AAA")
    w.schritt()
    w.prices = StaticPriceSource({})
    text = mail(w, ABEND)[1]
    assert "IWM seit dem Start: Kurs fehlt" in text and "jetzt: Kurs fehlt" in text


# --- Aus dem Review --------------------------------------------------------------------


class Kanal:
    def send(self, betreff, text):
        pass


def test_mail_repeats_what_was_never_delivered(w):
    from finance_ai.meldungen import zustellen

    w.kauf("AAA")
    w.schritt()
    for i in range(5):  # Mail fünf Tage gestört
        text = mail(w, ABEND + i * DAY)[1]
        assert "Kauf AAA:" in text
    anzahl = "SELECT COUNT(*) FROM meldungen WHERE key LIKE 'tagesmail%'"
    assert w.conn.execute(anzahl).fetchone()[0] == 1  # die neue ersetzt die alten
    assert zustellen(w.conn, {"mail": Kanal()}, ABEND + 4 * DAY) == 1
    assert "Kauf AAA:" not in mail(w, ABEND + 5 * DAY)[1]


def test_mail_names_undelivered_pushes(w):
    w.broker.reject_next("nein")
    w.kauf("AAA")
    w.schritt()
    assert "Nicht zugestellt (push): Kauf AAA gescheitert" in mail(w, ABEND)[1]


def test_etf_and_position_change_have_the_right_sign(w):
    from finance_ai.paper_trading.prices import StaticPriceSource

    w.kauf("AAA")
    w.schritt()
    w.prices = StaticPriceSource({
        "IWM": [(T0, D(200)), (T0 + 5 * HOUR, D(220))],
        "AAA": [(T0, D(10)), (T0 + 5 * HOUR, D(8))],
    })
    text = mail(w, ABEND)[1]
    assert "IWM seit dem Start: +10,0 %" in text and "jetzt 8,00 (-20,0 %)" in text


def test_etf_without_a_price_since_the_start(w):
    """Der erste Kurs liegt nach dem Stichtag: Der Vergleich liefe rückwärts."""
    from finance_ai.paper_trading.prices import StaticPriceSource

    w.prices = StaticPriceSource({"IWM": [(T0 - DAY, D(200)), (T0 + 2 * DAY, D(220))]})
    assert "IWM seit dem Start: Kurs fehlt" in mail(w, ABEND)[1]
