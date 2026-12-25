"""Aufbau für die Pilot-Tests: Testlauf, Konto, Schein-Broker, ausgedachte Orders."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D

from test_decision import DAY, T0, sig
from test_decision import prices as kurse

from finance_ai.broker import FakeBroker
from finance_ai.broker.journal import OrderJournal
from finance_ai.core import storage
from finance_ai.core.models import Order, Side
from finance_ai.core.settings import DecisionRules, Settings
from finance_ai.core.testrun import create_test_run, default_portfolios
from finance_ai.decision.regelwerk import code_rules
from finance_ai.experts import insider
from finance_ai.pilot import konto as konten
from finance_ai.pilot.schritt import pilot_step

HOUR = timedelta(hours=1)
START = T0 - timedelta(hours=2)  # T0: Dienstag, 24.11.2026, 10 Uhr in New York
RULES = DecisionRules(
    start_cash=D("10000"), max_positions=2, holding_period=2 * DAY, max_market_cap=None
)


class Welt:
    def __init__(self, path=":memory:", max_loss=D("0.25"), cash="10000"):
        self.conn = storage.connect(path)
        self.run = create_test_run(
            self.conn, "pilot", "Pilot", "a", START, Settings(rules=RULES),
            default_portfolios([insider.EXPERT]), code_rules=code_rules(),
        )
        konten.anlegen(self.conn, "paper", self.run, "fake", D("10000"), max_loss, START)
        self.broker = FakeBroker(D(cash), {"AAA": D(10), "BBB": D(20), "CCC": D(30), "IWM": D(200)})
        self.prices = kurse(AAA="10", BBB="20", CCC="30", IWM="200")
        self.n = 0

    @property
    def konto(self):
        return konten.laden(self.conn, "paper")

    @property
    def journal(self):
        return OrderJournal(self.conn, self.broker, "paper")

    def order(self, side, ticker, qty="100", at=T0, portfolio="pilot/main"):
        self.n += 1
        signal = replace(sig(ticker, n=self.n), observed_at=at - HOUR, created_at=at)
        storage.save_signal(self.conn, signal)
        order = Order(portfolio, ticker, side, D(qty), at, (signal.id,), "Test")
        storage.save_order(self.conn, order)
        return order

    def kauf(self, ticker, qty="100", at=T0, **kw):
        return self.order(Side.BUY, ticker, qty, at, **kw)

    def verkauf(self, ticker, qty="100", at=T0, **kw):
        return self.order(Side.SELL, ticker, qty, at, **kw)

    def schritt(self, at=T0, broker=None):
        return pilot_step(self.conn, self.run, broker or self.broker, self.konto, self.prices, at)

    def lauf(self, at=T0, error=None):
        """Trägt einen stündlichen Lauf ins Protokoll ein."""
        self.conn.execute(
            "INSERT INTO operation_runs (test_run, started_at, finished_at, scan_since, scan_until,"
            " new_signals, orders, missing_prices, backup, error)"
            " VALUES ('pilot', ?, ?, ?, NULL, 0, 0, '[]', NULL, ?)",
            (*[storage.to_db_time(at)] * 3, error),
        )
        self.conn.commit()

    def meldungen(self, kanal="push", ohne=()):
        rows = self.conn.execute(
            "SELECT key FROM meldungen WHERE kanal = ? AND key NOT LIKE 'tagesmail%' ORDER BY id",
            (kanal,),
        )
        return [r[0] for r in rows if r[0].split(":")[0] not in ohne]

    def ergebnis(self, order):
        row = self.conn.execute(
            "SELECT ergebnis FROM pilot_orders WHERE order_id = ?", (order.id,)
        ).fetchone()
        return row and row[0]
