# finance-AI

Specialised agents watch sources one person has no time to follow (insider purchases first; fund holdings, congressional trades and news later). A decision agent combines their signals and trades one portfolio, for now on paper only, measured against a small-cap ETF.

> **Not financial advice.** This is a student project. No real money is traded.

## Status (2026-12-18)

| Milestone | State |
|---|---|
| M0 Foundation: data types, SQLite with migrations | done |
| M1 Paper trading engine with real hourly prices | done |
| M2 Insider expert on SEC Form 4 (Atom feed) | done |
| M3 Decision agent with shadow evaluation per expert | done |
| M4 Streamlit dashboard | done |
| Technical test on a broker paper account | order journal, reconciliation, shutdown, alerts and daily mail built and tested against a fake broker ([PILOT.md](docs/PILOT.md)); no real broker adapter yet |
| Continuous paper run | ready, not started (the team still has to settle open rules, which are frozen at the start) |
| Backtest of the insider expert | built, full run open |
| Latency measurement (can a day-trading mode work at all?) | running, verdict early January 2027 |

The experts and the decision agent are **rule-based today**. LLM-based experts (news, social media) are planned; the LLM budget is still open, and fixed rules are easier to measure.

## How it works

```text
SEC EDGAR (Form 4) ──► insider expert ──► signals (always with a source link)
                                              │
                                              ▼
                                   decision agent (fixed rules)
                                              │
                         ┌────────────────────┴────────────────────┐
                         ▼                                         ▼
          paper portfolio, executed at once          same orders, executed 1 h later
                         │                                         │
                         └──────────► compared with a small-cap ETF ◄┘
```

- **Insider expert:** only open-market purchases (code P) by officers and directors, at least USD 25,000, no pre-planned 10b5-1 trades, no funds, BDCs, REITs or SPACs. Based on Lakonishok & Lee (2001, *Review of Financial Studies*): insider purchases predict returns, most strongly at small firms.
- **Shadow evaluation:** every signal is scored as if it had been traded alone. That shows whether combining experts beats each expert, and which expert only adds noise.
- **Costs:** fees, taxes and slippage are simulated.

## Risk governance

The rules below decide when, and whether, this system may touch real money. They are written down before the data that tests them, so the results cannot be tuned afterwards. Full text (German): [Weg zum echten Geld](docs/WEG-ZUM-ECHTEN-GELD.md).

**Status: proposed, objection period passed, team confirmation pending.**

1. **Held-out period.** The backtest is developed on 2011-07 to 2022-12. The years 2023–2026 stay unseen until the rule set is frozen, then they are evaluated **exactly once**. If the strategy does not beat the ETF on average there, it is stopped, not repaired.
2. **No rule without a study.** A rule enters the rule set only if a published study supports it, never because it improves the backtest. Changing rules until a backtest looks good measures luck (data snooping).
3. **Technical test before money.** A short run on the broker's paper account checks buying, selling, rule compliance, reconciliation with the broker and alerts, with pass criteria fixed in advance. It tests the plumbing, not the returns.
4. **Hard limits.** Separate cash account only: no margin, no short selling, no options. The system stops at **−25% of the deposit**, measured on the broker's account value, not on its own bookkeeping.
5. **Graded alerts.** Mail and push at −10% and −20% from the account's peak; a daily mail with every trade and its triggering signal; an external heartbeat that alerts when the program stops running.
6. **Pre-registered verdicts.** Every experiment has its verdict rule fixed before the data exists. Example: the latency measurement may only be evaluated after its measurement window ends; the report command refuses to run earlier.

Risks we accept knowingly: a backtest underestimates costs at small, thinly traded stocks; without manual approval a bug trades at once; overnight gaps can push a loss past −25%.

## Team

| Area | Responsibility |
|---|---|
| A | Operations, data model, decision agent |
| B | Insider expert, evaluation and backtest, dashboard |
| C | New experts: news (company and theme), funds, politics |
| D | Currency trading |

Project lead and area A: Björn.

Code ownership is recorded in [CODEOWNERS](.github/CODEOWNERS): the owner of an area is requested automatically as reviewer.

## Development

Requires Python 3.12. Commands for Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

Tests run without network by default; `-m network` includes the ones that call Yahoo Finance and SEC EDGAR. CI runs the offline tests on every pull request and push to `main`.

The SEC requires a User-Agent with name and email: copy `.env.example` to `.env` and fill in `SEC_USER_AGENT`. `.env` is never committed.

Dashboard:

```powershell
.venv\Scripts\streamlit run src/finance_ai/dashboard/app.py
```

The database is `data/finance_ai.sqlite`; set `FINANCE_AI_DB` to use another path. The dashboard only goes online when you press "Kurse aktualisieren" (update prices).

## Daytrader (Deutsch)

Der Daytrader handelt nur auf einem Paper-Konto bei Alpaca (Übungskonto ohne echtes Geld). Er ist bisher nur gegen einen nachgebauten Broker getestet. Als Quelle liest er die Datenbank der Latenz-Messung. Der erste gewertete Lauf ist frühestens am 06.01.2027. Vorher gibt es nur Probeläufe (`--probe`) auf Kopien. Mit einer stehenden Kopie entstehen keine Käufe, weil nur höchstens 30 Sekunden alte Meldungen zählen. Befehle der Reihe nach: Kopie anlegen (bis 05.01.2027 liegt die Messdatenbank im Hauptordner, Pfad anpassen), Probelauf während der US-Handelszeit, bewerten, Stand ansehen, Urteil (erst nach 20 Handelstagen), Notverkauf, Sperren aufheben, Windows-Aufgabe einrichten. `notverkauf` und `freigeben` zeigen ohne `--bestaetigen` nur, was sie täten. Die Windows-Aufgabe führt ohne `-Modus paper` nur das Schattenbuch (Entscheidungen ohne Order). Verkaufe Käufe des Daytraders nie von Hand im Alpaca-Dashboard: Das Programm kann das noch nicht ausbuchen. Mehr steht in [docs/BROKER.md](docs/BROKER.md).

```powershell
Copy-Item data\latency.sqlite data\probe-latency.sqlite
```

```powershell
.venv\Scripts\python -m finance_ai.daytrader lauf --modus paper --probe --bis 16:05 --db data\probe-daytrader.sqlite --latenz-db data\probe-latency.sqlite
```

```powershell
.venv\Scripts\python -m finance_ai.daytrader bewerten --db data\probe-daytrader.sqlite
```

```powershell
.venv\Scripts\python -m finance_ai.daytrader status --db data\probe-daytrader.sqlite
```

```powershell
.venv\Scripts\python -m finance_ai.daytrader urteil
```

```powershell
.venv\Scripts\python -m finance_ai.daytrader notverkauf --ticker ABC --bestaetigen
```

```powershell
.venv\Scripts\python -m finance_ai.daytrader freigeben --bestaetigen
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\register-daytrader-task.ps1 -Modus paper
```

## Documentation (German)

- [Concept](docs/KONZEPT.md): what is decided and what is open
- [Plan](docs/PLAN.md): structure, data sources, milestones
- [Area A](docs/BEREICH-A.md): decisions on test runs, data model and operations
- [Operations](docs/BETRIEB.md): create a test run, run it hourly, check it
- [Latency measurement](docs/LATENZ-BETRIEB.md): how to run it, day by day
- [Path to real money](docs/WEG-ZUM-ECHTEN-GELD.md): risk governance in full
- [Theory](docs/theorie/README.md): key studies behind each expert

## License

Not yet licensed. Until a license is added, all rights are reserved by the contributors.
