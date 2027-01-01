"""Streamlit-Dashboard. Start: `streamlit run src/finance_ai/dashboard/app.py`.

Die Seite liest nur aus der Datenbank (Pfad aus `FINANCE_AI_DB`). Netzwerk gibt
es nur über den Knopf "Kurse aktualisieren". Alle Kennzahlen kommen aus
`finance_ai.dashboard.data`, das wiederum nur `evaluate` aufruft.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

import streamlit as st

from finance_ai.core import storage
from finance_ai.core.models import Side
from finance_ai.core.settings import Settings, load_settings, save_settings
from finance_ai.dashboard import backtest_view, data, testlauf_view
from finance_ai.decision.agent import DecisionRules
from finance_ai.paper_trading.costs import CostModel
from finance_ai.paper_trading.market_data import CachedPriceSource


def pct(value: Decimal) -> str:
    return f"{float(value) * 100:+.2f} %"


def when(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%d.%m.%Y %H:%M UTC")


def page_overview(view: data.Overview) -> None:
    if view.error:
        st.warning(view.error)
    if view.test_start is None:
        st.info("Noch keine Orders außerhalb der Testläufe. Testläufe stehen im Tab „Testläufe“.")
        return
    elapsed = (view.at - view.test_start).days
    st.caption(
        f"Teststart {when(view.test_start)} · Tag {elapsed} · Stand {when(view.at)}"
    )
    for w in view.warnings:
        (st.error if w.level == "error" else st.info)(w.text)
    if not view.reports:
        return
    st.dataframe(
        [
            {
                "Portfolio": r.portfolio,
                "Orders": r.orders,
                "Offen (verzögert)": r.pending_delayed,
                "Rendite sofort": pct(r.return_immediate),
                "Rendite verzögert": pct(r.return_delayed),
                "ETF": pct(r.benchmark_return),
                "Vorsprung (verzögert)": pct(r.excess_delayed),
                "Kosten der Freigabe": pct(r.approval_cost),
            }
            for r in view.reports
        ],
        hide_index=True,
    )
    st.caption(
        "Nur Portfolios außerhalb der Testläufe, gerechnet mit den heutigen Einstellungen. "
        "Renditen nach Gebühren, Slippage und Steuern (Liquidationswert). Maßgeblich "
        "ist die verzögerte Ausführung (1 Stunde Freigabe)."
    )


def page_briefings(conn) -> None:
    names = data.portfolios(conn)
    if not names:
        st.info("Noch keine Entscheidungen.")
        return
    portfolio = st.selectbox("Portfolio", names)
    for i, run in enumerate(data.runs(conn, portfolio)):
        title = f"{when(run.decided_at)} · {len(run.orders)} Orders"
        with st.expander(title, expanded=i == 0):
            for order in run.orders:
                verb = "Kauf" if order.side is Side.BUY else "Verkauf"
                st.markdown(f"#### {verb} {order.quantity.normalize():f} {order.ticker}")
                st.text(order.rationale)  # enthält Freitext aus der Meldung, daher kein Markdown
            if run.rejected:
                st.markdown("#### Nicht gekauft")
                for reason, rows in sorted(run.rejected.items()):
                    by_ticker: dict[str, list] = {}
                    for r in rows:
                        by_ticker.setdefault(r["ticker"], []).append(r)
                    links = ", ".join(
                        f"[{t}]({rs[0]['source_url']})" + (f" ({len(rs)} Signale)" if len(rs) > 1 else "")
                        for t, rs in by_ticker.items()
                    )
                    st.markdown(f"- **{reason}:** {links}")


def page_signals(conn) -> None:
    signals = storage.list_signals(conn)
    if not signals:
        st.info("Noch keine Signale.")
        return
    st.dataframe(
        [
            {
                "Beobachtet": when(s.observed_at),
                "Experte": s.expert,
                "Ticker": s.ticker,
                "Richtung": str(s.side),
                "Konfidenz": s.confidence,
                "Zusammenfassung": s.summary,
                "Quelle": s.source_url,
            }
            for s in sorted(signals, key=lambda s: s.observed_at, reverse=True)
        ],
        hide_index=True,
        column_config={"Quelle": st.column_config.LinkColumn("Quelle", display_text="öffnen")},
    )


def page_settings(conn, settings: Settings) -> None:
    rules, costs = settings.rules, settings.costs
    st.caption(
        "Vorlage für den nächsten Testlauf. Angelegte Testläufe behalten ihre eingefrorenen "
        "Einstellungen. Die Übersicht rechnet mit den Werten hier, auch rückwirkend."
    )
    with st.form("settings"):
        st.markdown("#### Vergleich")
        benchmark = st.text_input("Vergleichs-ETF (Ticker)", settings.benchmark_ticker)
        fixed_start = st.checkbox("Teststart festlegen (sonst: erste Order)", settings.test_start is not None)
        start_day = st.date_input(
            "Teststart (UTC, 00:00)", (settings.test_start or datetime.now(UTC)).date()
        )

        st.markdown("#### Entscheidungs-Agent")
        c1, c2 = st.columns(2)
        start_cash = c1.number_input("Startkapital (USD)", min_value=100, value=int(rules.start_cash), step=1000)
        max_positions = c2.number_input("Positionen höchstens", min_value=1, max_value=100, value=rules.max_positions)
        holding = c1.number_input("Haltedauer (Tage)", min_value=1, value=rules.holding_period.days)
        max_age = c2.number_input("Signal höchstens so alt (Tage)", min_value=0, value=rules.max_signal_age.days)
        min_conf = c1.slider("Mindest-Konfidenz", 0.0, 1.0, rules.min_confidence, 0.05)
        cap_limit = c2.checkbox("Börsenwert begrenzen", rules.max_market_cap is not None)
        cap_mio = c2.number_input(
            "Börsenwert höchstens (Mio. USD)",
            min_value=1,
            value=int((rules.max_market_cap or Decimal("2e9")) / 1_000_000),
            step=100,
        )

        st.markdown("#### Kosten")
        c3, c4 = st.columns(2)
        fee_fixed = c3.text_input("Gebühr je Order (USD)", f"{costs.fee_fixed}")
        fee_rate = c4.text_input("Gebühr in % des Volumens", f"{costs.fee_rate * 100}")
        slippage = c3.text_input("Slippage in %", f"{costs.slippage_rate * 100}")
        tax = c4.text_input("Steuer auf Gewinne in %", f"{costs.tax_rate * 100}")

        if not st.form_submit_button("Speichern", type="primary"):
            return
    try:
        new = Settings(
            benchmark_ticker=benchmark,
            test_start=datetime.combine(start_day, time(), UTC) if fixed_start else None,
            rules=DecisionRules(
                start_cash=Decimal(int(start_cash)),
                max_positions=int(max_positions),
                holding_period=timedelta(days=int(holding)),
                max_signal_age=timedelta(days=int(max_age)),
                min_confidence=float(min_conf),
                max_market_cap=Decimal(int(cap_mio)) * 1_000_000 if cap_limit else None,
            ),
            costs=CostModel(
                fee_fixed=Decimal(fee_fixed.replace(",", ".")),
                fee_rate=Decimal(fee_rate.replace(",", ".")) / 100,
                slippage_rate=Decimal(slippage.replace(",", ".")) / 100,
                tax_rate=Decimal(tax.replace(",", ".")) / 100,
            ),
        )
    except (ValueError, ArithmeticError) as error:
        st.error(f"Nicht gespeichert: {error}")
        return
    save_settings(conn, new)
    st.success("Gespeichert.")
    st.rerun()


def _table(rows: list[dict]) -> None:
    st.dataframe(rows, hide_index=True)


def page_backtest() -> None:
    path = backtest_view.backtest_path()
    v = backtest_view.view(backtest_view.load_runs(path))
    if v is None:
        st.info(
            f"Noch kein Backtest in `{path}`. Start, sobald das Regelwerk eingefroren ist:"
        )
        st.code(backtest_view.START_COMMAND, language="bash")
        return
    st.warning(f"**{v.note}**")
    if v.warning:
        st.error(f"**Warnung:** {v.warning}")
    st.caption(f"Lauf vom {v.stand} · Regelwerk `{v.fingerprint[:12]}`")

    st.markdown(f"### Urteil: {v.verdict}")
    st.caption("Mittlere Stufe (vorsichtig-realistisch), Urteilsabschnitt 2011–2026.")
    for i, c in enumerate(v.criteria, 1):
        st.markdown(f"{i}. {c}")
    st.markdown("**Messbare Signale** (Yahoo hat Kurse über die ganze Haltedauer)")
    _table(v.coverage)
    st.caption("Zielsegment (Urteilsabschnitt, Börsenwert bis zur Grenze), nach Börsenwert:")
    _table(v.classes)

    st.markdown("#### Vorsprung je 6-Monats-Fenster")
    verdict_windows = v.windows.get("Urteil", [])
    if verdict_windows:
        st.bar_chart(
            {"Vorsprung (Pp)": {w["Start"]: w["Vorsprung"] * 100 for w in verdict_windows}},
            y_label="Pp gegenüber ETF",
        )
    else:
        st.caption("Keine Fenster gespeichert.")

    st.markdown("#### Drei Stufen")
    st.caption("Signale ohne Kurs: optimistisch fallen sie weg, vorsichtig-realistisch "
               "Übernahme 0 %, Pleite und Unbekanntes −55 %, im schlimmsten Fall alle −100 %.")
    _table(v.tiers)
    st.markdown("#### Hälften des Urteilsabschnitts")
    _table(v.halves)
    st.markdown("#### Doppelte Slippage und Zweit-ETF")
    st.caption("Fließt nicht ins Urteil. Aussagekräftiger ist hier der Vorsprung je Signal.")
    _table(v.extra)

    st.divider()
    st.markdown("### Stresstest Finanzkrise 2006–2011")
    st.warning("Zählt nicht fürs Urteil, **ohne Börsenwert-Grenze**. Misst Insider-Käufe "
               "allgemein in der Krise, nicht genau die Small-Cap-Strategie.")
    _table(v.stress)
    stress_windows = v.windows.get("Stresstest Finanzkrise", [])
    if stress_windows:
        st.bar_chart({"Vorsprung (Pp)": {w["Start"]: w["Vorsprung"] * 100 for w in stress_windows}},
                     y_label="Pp gegenüber ETF")

    st.divider()
    with st.expander("Messbar und weggefallen"):
        st.caption("Was später mit den Firmen geschah, laut SEC-Meldungen nach dem Meldetag.")
        _table(v.comparison)
    with st.expander(f"Einzelsignale ({len(v.signals)})"):
        st.dataframe(
            [{**s, "Vorsprung": None if s["Vorsprung"] is None else s["Vorsprung"] * 100} for s in v.signals],
            hide_index=True,
            column_config={
                "Quelle": st.column_config.LinkColumn("Quelle", display_text="öffnen"),
                "Vorsprung": st.column_config.NumberColumn("Vorsprung (Pp)", format="%+.1f"),
                "Börsenwert": st.column_config.NumberColumn("Börsenwert (USD)", format="%.0f"),
            },
        )
    with st.expander("Regelwerk"):
        st.caption(f"Fingerabdruck `{v.fingerprint}`")
        _table(v.regelwerk)
    st.markdown("#### Alle Läufe")
    _table(v.runs)


def page_test_runs(conn, prices, at: datetime) -> None:
    runs = {r.id: r for r in testlauf_view.list_runs(conn)}
    if not runs:
        st.info("Noch kein Testlauf. Anlegen mit `python -m finance_ai.betrieb testlauf-anlegen` "
                "(docs/BETRIEB.md).")
        return
    chosen = st.selectbox("Testlauf", list(runs), key="testlauf",
                          format_func=lambda i: f"{runs[i].name} ({i})")
    v = testlauf_view.view(conn, runs[chosen], prices, at)
    state = f"beendet {when(v.run.ended_at)}" if v.run.is_ended else "läuft"
    st.caption(f"Start {when(v.run.started_at)} · {state} · Verantwortlich: {v.run.owner} · "
               f"Stand {when(v.at)}")
    if v.changed_rules:
        effect = "" if v.run.is_ended else ", dieser Testlauf entscheidet nicht mehr"
        st.error(f"Regeln im Code weichen vom eingefrorenen Stand ab{effect}: "
                 + ", ".join(v.changed_rules))
    if v.error:
        st.warning(v.error)
    if v.without_quote:
        st.warning("Seit über 7 Tagen ohne Kurs: " + ", ".join(v.without_quote) + ". Bleibt das nach "
                   "„Kurse aktualisieren“ so, wird die Aktie wohl nicht mehr gehandelt. Die Order "
                   "bleibt offen, ein Bestand zählt mit dem letzten Kurs.")

    st.markdown("#### Portfolios")
    if any(p.report and p.report.benchmark_pending for p in v.portfolios):
        st.info("Der ETF hat seit Teststart noch keinen Kurs. Er wird zum ersten Kurs gekauft.")
    _table([
        {
            "Portfolio": p.key,
            "Zählt fürs Urteil": "ja" if p.counts_for_verdict else "nein, nur Beobachtung",
            "Rendite verzögert": pct(r.return_delayed) if r else "–",
            "ETF": pct(r.benchmark_return) if r else "–",
            "Vorsprung (verzögert)": pct(r.excess_delayed) if r else "–",
            "Rendite sofort": pct(r.return_immediate) if r else "–",
            "Orders": str(r.orders) if r else "–",
            "Offen (verzögert)": str(r.pending_delayed) if r else "–",
            "Abgelehnt (verzögert)": str(r.rejected_delayed) if r else "–",
            "Signale": p.signals,
        }
        for p in v.portfolios
        for r in [p.report]
    ])
    st.caption("Nur Orders dieses Testlaufs, gerechnet mit seinen eingefrorenen Einstellungen. "
               "Nach Gebühren, Slippage und Steuern (Liquidationswert). „–“: noch keine Orders "
               "oder Kurse fehlen.")

    st.markdown("#### Letzte Läufe")
    if v.operations:
        _table([
            {
                "Start": when(o.started_at),
                "Neue Signale": o.new_signals,
                "Orders": o.orders,
                "Ohne Kurs": ", ".join(o.missing_prices),
                "Fehler": o.error or "",
            }
            for o in v.operations
        ])
    else:
        st.caption("Noch kein Lauf im Protokoll.")

    st.markdown("#### Bug-Fixes")
    if v.bugfixes:
        _table([
            {"Zeitpunkt": when(f.fixed_at), "Regel": f.rule, "Grund": f.reason, "Commit": f.commit}
            for f in v.bugfixes
        ])
    else:
        st.caption("Keine eingetragen.")

    with st.expander("Eingefrorene Regeln"):
        _table(v.rules)


def main() -> None:
    st.set_page_config(page_title="finance-AI", layout="wide")
    path = data.database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = storage.connect(path)
    settings = load_settings(conn)
    prices = CachedPriceSource(conn)

    with st.sidebar:
        st.markdown("### finance-AI")
        st.caption(f"Datenbank: `{path}`")
        st.caption(f"Vergleich: {settings.benchmark_ticker}")
        if st.button("Kurse aktualisieren", help="Lädt Stundenkurse von Yahoo ab Teststart."):
            with st.spinner("Lade Kurse …"):
                missing = data.refresh_prices(conn, settings, prices, datetime.now(UTC))
            if missing:
                st.warning("Keine Kurse für: " + ", ".join(missing))
            else:
                st.success("Kurse aktuell.")

    overview, test_runs, briefings, signals, backtest, config = st.tabs(
        ["Übersicht", "Testläufe", "Briefings", "Signale", "Backtest", "Einstellungen"]
    )
    with overview:
        page_overview(data.overview(conn, settings, prices))
    with test_runs:
        page_test_runs(conn, prices, datetime.now(UTC))
    with briefings:
        page_briefings(conn)
    with signals:
        page_signals(conn)
    with backtest:
        page_backtest()
    with config:
        page_settings(conn, settings)


main()
