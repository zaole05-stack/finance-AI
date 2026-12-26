# Integration eines Makro-/Politik-Regime-Checks in finance-AI

Quellen sind die Dateien des Repos (Stand: Branch `docs/entscheidungsvorlage`, 23.12.2026), zitiert als `Pfad:Zeile`. Die Links sind relativ zu diesem Ordner (`../../` ist die Wurzel des Repos). Nichts am Repo wurde geändert, außer dass diese Notiz geschrieben wurde.

## 1. Architektur, Bereiche und Regeln: wem gehört neuer Code?

### Takeaway
Das System besteht aus Experten, die nur `Signal`-Objekte liefern, und einem regelbasierten `decide()`. Zuständigkeiten sind streng getrennt. Ein Regime-Check ist kein klassischer Experte (er bezieht sich nicht auf einen Ticker). Er fiele standardmäßig an Bereich A (@zaole05-stack, der Nutzer), weil A `decision/`, `config/`, `core/` und per Wildcard alle nicht zugeordneten Pfade besitzt. Auswertung und Dashboard gehören B.

### Cited Findings
- `Signal` ist „der Vertrag zwischen den Bereichen“, jeder Experte „kennt den Rest des Systems nicht“ — [docs/PLAN.md:187-189](../../docs/PLAN.md)
- Bereiche: A = `core/`, `decision/`, `config/`, CLI/Scheduler; B = `experts/insider.py`, `data/sec_edgar.py`, `data/form4.py`, `evaluation/`, `dashboard/`; C = News-/Fonds-/Politik-Experten inkl. `experts/politics.py`, `data/congress.py`, `data/gdelt.py`, `data/whitehouse.py`; D = FX — [docs/PLAN.md:191-196](../../docs/PLAN.md)
- Regel 1: „`core/` ändert nur A“. Wer eine Schemaänderung braucht, meldet sie als Issue oder schickt einen kleinen PR, den A prüft — [docs/PLAN.md:219-221](../../docs/PLAN.md); ebenso [CLAUDE.md:3-5](../../CLAUDE.md)
- Regel 2: Ein neuer Experte berührt nur `experts/<name>.py`, `data/<quelle>.py`, `tests/test_<name>.py`, `tests/fixtures/<quelle>/`. „Das Einhängen in den Lauf übernimmt A“ — [docs/PLAN.md:222-224](../../docs/PLAN.md)
- Regel 3: ein Branch und ein PR pro Feature, Review durch eine zweite Person. Regel 4: Fixture mit echter Meldung ergibt das erwartete Signal, Netztests mit `@pytest.mark.network`. Regel 5: Offene Konzeptpunkte gemeinsam entscheiden und in `KONZEPT.md` festhalten, „nicht still im Code“ — [docs/PLAN.md:225-232](../../docs/PLAN.md)
- CODEOWNERS: `*` → @zaole05-stack (Standard = A), dazu ausdrücklich `core/`, `decision/`, `config/` — [.github/CODEOWNERS:5-9](../../.github/CODEOWNERS); `evaluation/` und `dashboard/` → @Jumikage (B) — [.github/CODEOWNERS:15-16](../../.github/CODEOWNERS); `experts/politics.py` und `data/congress.py` → @elouanhsg (C) — [.github/CODEOWNERS:45-47](../../.github/CODEOWNERS)
- Vorbild für einen eigenen Bereich außerhalb der Experten: Day Trading ist „ein eigener Gewinnbereich, kein Experte des Haupt-Portfolios“, zuständig ist vorerst A, Code in `latency/` — [docs/PLAN.md:205-209](../../docs/PLAN.md)
- `experts/politics.py` ist ein leerer Platzhalter für Kongress-Trades nach dem STOCK Act, kein Makro-Modul — [src/finance_ai/experts/politics.py:1](../../src/finance_ai/experts/politics.py); Fonds und Social Media sind ebenfalls nur Platzhalter — [src/finance_ai/experts/funds.py:1](../../src/finance_ai/experts/funds.py), [src/finance_ai/experts/social.py:1](../../src/finance_ai/experts/social.py)
- Projektstruktur: Python-Paket `src/finance_ai/` mit `core/ data/ experts/ decision/ paper_trading/ evaluation/ dashboard/ latency/` — [docs/PLAN.md:46-70](../../docs/PLAN.md)
- Abhängigkeiten sind nur `yfinance`, `python-dotenv`, `streamlit`; `pytest` läuft standardmäßig mit `-m 'not network'` — [pyproject.toml:6-10, 22-26](../../pyproject.toml)
- `config/` enthält nur eine README („Beobachtungslisten, simulierte Kosten, Regelschwellen“, Geheimnisse in `.env`) — [config/README.md:3-5](../../config/README.md). Die wirksamen Regeln liegen tatsächlich in SQLite (`settings`) und im Code, nicht in Dateien unter `config/` (siehe Frage 2)

### Inferences
- Ein neues Paket `src/finance_ai/regime/` fällt ohne CODEOWNERS-Eintrag automatisch unter A (Zeile 6, `*`). Das passt zur Präzedenz `latency/` und vermeidet Konflikte mit C (`politics.py` ist für Kongress-Trades reserviert, nicht für Makro).
- Teile, die in `evaluation/` oder `dashboard/` landen, brauchen B als Reviewer (CODEOWNERS fordert B automatisch an).
- Weil der Nutzer selbst A ist, darf er `core/` und `decision/` ändern. Regel 3 (Review durch eine zweite Person) gilt trotzdem.

### Gaps
- Es gibt keine Regel, wem ein „übergreifender“ Filter gehört, der weder Experte noch Betrieb ist. Die Zuordnung zu A ist eine Schlussfolgerung aus CODEOWNERS:6 und der Präzedenz `latency/`, nicht beschlossen.

## 2. Wie Experten aufgebaut sind und wie `decision/` sie kombiniert

### Takeaway
Ein Experte ist eine Funktion, die `Signal(expert, ticker, side, source_url, summary, observed_at, created_at, confidence, id, tags)` erzeugt. Eine Registry-Klasse gibt es nicht. Eingehängt wird über eine `Scan`-Funktion in `betrieb.py`, die Portfolios definieren sich über Expertennamen und Tags. `decide()` handelt nur Käufe, bündelt je Ticker, filtert, reiht nach Konfidenz und kauft, solange Plätze frei sind. Für ein marktweites Regime-Signal ist der `Signal`-Vertrag ungeeignet.

### Cited Findings
- `Signal`-Felder und Prüfungen: Ticker Pflicht, Quellenlink http(s) Pflicht, Zeitzonen Pflicht, `created_at >= observed_at`, `confidence` in [0,1], nur erlaubte Tags — [src/finance_ai/core/models.py:51-85, 151-159](../../src/finance_ai/core/models.py)
- Erlaubte Tags stehen fest in `core/`: `top_executive`, `routine`, `opportunistic`, `unclassified`; „Neue Tags kommen nur hier hinzu“ — [src/finance_ai/core/models.py:19-27](../../src/finance_ai/core/models.py)
- Muster des einzigen echten Experten: Modulkonstante `EXPERT = "insider"`, reine Regelfunktion `signal_from_form4(...) -> Signal | None`, die live und im Backtest gilt („So kann der Backtest nicht still mit anderen Regeln rechnen“), dazu `scan_day`/`scan_recent` mit injizierbarer `clock` — [src/finance_ai/experts/insider.py:54-68, 90-129, 140-147](../../src/finance_ai/experts/insider.py)
- Signal-ID deterministisch `f"{EXPERT}:{accession}"` — [src/finance_ai/experts/insider.py:118-119](../../src/finance_ai/experts/insider.py)
- Einhängen: `Scan = Callable[[datetime, datetime], list[Signal]]`, `edgar_scan` baut ihn, `testlauf-anlegen` nutzt `default_portfolios([EXPERT])` nur mit dem Insider — [src/finance_ai/betrieb.py:70-71, 220-238, 317-324](../../src/finance_ai/betrieb.py)
- Portfolios: `PortfolioSpec(key, experts, counts_for_verdict, include_tags, exclude_tags)` mit `tag_rejection()`. Ein Signal, das am Filter scheitert, wird mit Grund gespeichert — [src/finance_ai/core/testrun.py:31-75](../../src/finance_ai/core/testrun.py); Kontroll-Portfolio nur zur Beobachtung (`counts_for_verdict=False`) als Vorbild — [src/finance_ai/core/testrun.py:120-146](../../src/finance_ai/core/testrun.py)
- `decide(portfolio, signals, holdings, at, prices, rules, market_cap)`: Signale nur mit `created_at <= at`; Verkaufssignale „werden noch nicht gehandelt“; Ablehnungsgründe (Alter, Konfidenz, schon im Depot, Börsenwert, kein Kurs); Rangfolge Konfidenz → Anzahl Signale → Alter; gleich große Positionen — [src/finance_ai/decision/agent.py:7-21, 116-125, 150-156, 158-203, 206-219](../../src/finance_ai/decision/agent.py)
- `DecisionRules` (frozen dataclass): `start_cash`, `max_positions`, `holding_period`, `max_signal_age`, `min_confidence`, `max_market_cap` — [src/finance_ai/decision/agent.py:47-65](../../src/finance_ai/decision/agent.py)
- Lauf über alle Portfolios: `pending_signals` → Tag-Filter → `decide` → `save_decision` — [src/finance_ai/decision/run.py:88-113](../../src/finance_ai/decision/run.py)
- Regeln im Code werden beim Testlauf eingefroren und per Fingerabdruck geprüft; „Neue Regeln im Code gehören hier hinein. Sonst sind sie nicht eingefroren.“ — [src/finance_ai/decision/regelwerk.py:3-13, 26-44, 51-66](../../src/finance_ai/decision/regelwerk.py); `run_test_run` bricht bei Abweichung mit `CodeRulesChangedError` ab — [src/finance_ai/decision/run.py:53-73](../../src/finance_ai/decision/run.py)
- Einstellungen (ETF, Regeln, Kosten) liegen als JSON in SQLite. Bei neuen Regeln muss der Standard „das bisherige Verhalten ergeben“, weil eingefrorene Testläufe beim Laden den Standard bekommen — [src/finance_ai/core/settings.py:26-35, 47-72, 83-102](../../src/finance_ai/core/settings.py)
- Beschluss 9/10: `confidence` soll die Wahrscheinlichkeit sein, den ETF zu schlagen, bis zur Kalibrierung gilt 0,5 — [docs/BEREICH-A.md:87-96](../../docs/BEREICH-A.md); Beschluss 16/17: Routinekäufe lehnt der Entscheidungs-Agent ab, nicht der Experte; Portfolios über Filter — [docs/BEREICH-A.md:138-150](../../docs/BEREICH-A.md)
- Engpass sind die Plätze, nicht die Signale (~80 Insider-Signale/Woche), die Reihenfolge in `decide()` bestimmt die Käufe — [docs/PLAN.md:241-246](../../docs/PLAN.md)

### Inferences
- Ein „Regime-Experte“ nach Regel 2 passt nicht. `Signal` braucht einen Ticker und einen Quellenlink je Ereignis. Ein SELL-Signal würde von `decide()` ignoriert (agent.py:153-154), ein BUY-Signal auf IWM würde mit Insider-Signalen um Plätze konkurrieren und die Messung verfälschen.
- Passende Formen sind (a) ein separater Zustand `RegimeSnapshot`, den der Lauf berechnet, (b) wahlweise ein Tag am Signal, das der Lauf setzt (wie Beschluss 16: „der Lauf stuft ein, nicht der Experte“, siehe auch [docs/plans/2026-12-16-entscheidungsvorlage.md:223-225](../../docs/plans/2026-12-16-entscheidungsvorlage.md)), und/oder (c) eine eigene Ablehnungsregel in `decide()`.
- Jede Regel, die Käufe beeinflusst, muss in `code_rules()` und/oder `DecisionRules` + `settings_to_json/settings_from_json`. Ihr Standard muss „aus“ sein, sonst ändern sich eingefrorene Testläufe still.

### Gaps
- Es gibt kein Experten-Interface (Protocol/ABC) und keine Registry. Ob A eine einführen will, ist nicht dokumentiert.

## 3. Backtest, Speicherung und Schutz vor Look-ahead

### Takeaway
Das Projekt schützt konsequent vor Look-ahead: Zeitzonen-Pflicht, `created_at <= at`, Kursbalken gelten erst ab `bar_end`, damalige Aktienzahl, einmaliger Backtest-Lauf mit Fingerabdruck, Prüfabschnitt 2011-07 bis 2022-12 und zurückgehaltener Zeitraum 2023 bis 2026. Ein Regime-Filter wäre nach den Projektregeln eine Strategieänderung. Er braucht dann einen Studienbeleg, muss vor dem Einfrieren des Regelwerks (Frist 15.01.2027) feststehen und erfordert einen neuen Backtest.

### Cited Findings
- SQLite-Schema: `signals`, `orders`, `order_signals`, `positions`, `decisions` (jedes Signal je Portfolio genau einmal mit Grund), `price_bars` („Schlusskurs erst ab bar_end“), `settings` — [src/finance_ai/core/storage.py:28-95](../../src/finance_ai/core/storage.py); später `test_runs`, `run_portfolios`, Tags, `insider_trades`, `code_rules`, `operation_runs`, `bug_fixes`, `insider_history_quarters`, insgesamt 8 Migrationen — [src/finance_ai/core/storage.py:283-286](../../src/finance_ai/core/storage.py)
- Migrationen nur anhängen, nie ändern, Version in `PRAGMA user_version` — [src/finance_ai/core/storage.py:20-27](../../src/finance_ai/core/storage.py); Trigger frieren Testläufe in der Datenbank ein — [src/finance_ai/core/storage.py:97-99](../../src/finance_ai/core/storage.py)
- Live-Kurse: `CachedPriceSource.last_at_or_before` nimmt den Schlusskurs nur, wenn `bar_end <= at` — [src/finance_ai/paper_trading/market_data.py:128-146](../../src/finance_ai/paper_trading/market_data.py)
- Backtest-Kurse: `DailyPriceSource` liefert je Tag Eröffnung 09:30 und Schluss 16:00 New York (bereinigt um Dividenden/Splits) — [src/finance_ai/paper_trading/daily_prices.py:1-20, 210-243](../../src/finance_ai/paper_trading/daily_prices.py)
- „Kein Blick in die Zukunft bei der Auswahl“: Aktienzahl nur aus vorher eingereichten Berichten, damaliger Schlusskurs; spätere Daten nur für den Status der Messung — [src/finance_ai/evaluation/backtest.py:16-20, 214-226](../../src/finance_ai/evaluation/backtest.py)
- Zeitraum des Backtests: `START = 2006-01-01`, `STRESS_END = 2011-06-30` (Stresstest Finanzkrise), `END = 2026-09-30` — [src/finance_ai/evaluation/backtest.py:47-49, 79-81](../../src/finance_ai/evaluation/backtest.py)
- Fenster-Simulation: jeden Handelstag zur Eröffnung `decide()`, sichtbar sind nur Signale im Fenster `[at - max_signal_age, at]`, `created_at` = Meldezeit — [src/finance_ai/evaluation/measure.py:14-20, 333-351, 354-390](../../src/finance_ai/evaluation/measure.py)
- Einmaliger Lauf mit Fingerabdruck des Regelwerks; ein geändertes Regelwerk heißt neuer Backtest, kein Neulauf — [src/finance_ai/evaluation/backtest_runs.py:1-19, 61-80](../../src/finance_ai/evaluation/backtest_runs.py); [docs/plans/2026-11-26-insider-backtest.md:156-158](../../docs/plans/2026-11-26-insider-backtest.md)
- Backtest-Plan, YAGNI: „Keine Varianten, keine Auswahl, kein LLM, keine Verkaufssignale, keine weiteren Experten“ — [docs/plans/2026-11-26-insider-backtest.md:160-162](../../docs/plans/2026-11-26-insider-backtest.md)
- Prüfabschnitt 2011-07 bis 2022-12, zurückgehalten 2023-01-01 bis 2026, genau einmal auswerten; „Neue Regeln nur mit Studienbeleg … nicht weil sie im Backtest besser aussieht“ (Data Snooping) — [docs/WEG-ZUM-ECHTEN-GELD.md:32-49](../../docs/WEG-ZUM-ECHTEN-GELD.md)
- Regelwerk E3 bis E11 wird vor dem Backtest eingefroren, Frist 15.01.2027; „Wer eine Regel erst festlegt, nachdem er Ergebnisse gesehen hat, misst den Zufall mit“ — [docs/plans/2026-12-16-entscheidungsvorlage.md:34-53](../../docs/plans/2026-12-16-entscheidungsvorlage.md)
- Mehrfachtests: Harvey, Liu & Zhu (2016) fordern t > 3; Bailey & López de Prado (2014) Deflated Sharpe Ratio, „ließe sich direkt im Auswertungsmodul umsetzen“ — [docs/theorie/06-backtests-und-statistik.md:9-31](../../docs/theorie/06-backtests-und-statistik.md)

### Inferences
- Der Regime-Check darf nur Daten nutzen, die zum Zeitpunkt `at` veröffentlicht waren. Bei Kursreihen (IWM, ^VIX) sorgt `last_at_or_before(at)` dafür. Bei Makrodaten (Arbeitslosenquote, BIP, Einkaufsmanager) braucht jeder Wert ein eigenes `available_from` (Veröffentlichungstag) oder einen Echtzeit-Jahrgang (ALFRED), weil revidierte Werte sonst in die Vergangenheit sickern.
- Der Backtest umfasst nur 2006 bis 2026, also im Kern zwei Krisen (2008/09 im Stressabschnitt, 2020 im Urteilsabschnitt). Eine Regime-Bedingung hätte darin wenige unabhängige Episoden und wäre nach Harvey et al. kaum belastbar. Die These „60 Jahre Politik/Makro“ lässt sich mit den Insider-Daten des Projekts nicht prüfen. Dafür bräuchte es eine eigene Index-Studie (IWM erst ab 2000, Russell 2000 länger).
- Ein Regime-Filter, der nach dem 15.01.2027 kommt, verlangt einen neuen Backtest. Wer ihn auf dem Prüfabschnitt „ausprobiert“ und dann übernimmt, betreibt genau das Data Snooping, das WEG:46-49 ausschließt.

### Gaps
- Ob die Insider-Quartalsdatensätze der SEC vor 2006 nutzbar wären, ist im Repo nicht dokumentiert (START ist gesetzt, nicht begründet).
- Im Repo findet sich keine Studie, die einen Makro- oder Regime-Filter für Insider-Strategien bei kleinen Firmen belegt (in `docs/theorie/` keine Treffer zu Konjunktur, Zinsen oder Krise außer Tetlock-Sentiment, [docs/theorie/07-studien-zu-unseren-experten.md:135-140](../../docs/theorie/07-studien-zu-unseren-experten.md)).

## 4. Angebundene Datenquellen und Helfer

### Takeaway
Angebunden sind nur SEC EDGAR (eigener `urllib`-Client mit Pflicht-User-Agent und 8 Anfragen/s) und Yahoo über `yfinance` (Stunden- und Tageskurse mit SQLite-Cache). GDELT und whitehouse.gov sind geplant (Bereich C), aber nicht gebaut. FRED gibt es nicht. Makro-Indikatoren auf Kursbasis (IWM-Trend, ^VIX, Zinsen über Yahoo-Symbole) gingen sofort über den vorhandenen `DailyPriceStore`; FRED bräuchte einen neuen `data/fred.py` nach dem Muster von `sec_edgar.py`.

### Cited Findings
- Geplante freie Quellen: EDGAR, BaFin, GDELT, whitehouse.gov, 13F, Kongress-Offenlegungen, Yahoo; FRED steht nicht auf der Liste — [docs/PLAN.md:32-44](../../docs/PLAN.md); keine kostenpflichtigen Daten-APIs — [docs/KONZEPT.md:94-97](../../docs/KONZEPT.md)
- `data/` enthält nur `form4.py`, `sec_company.py`, `sec_edgar.py`, `sec_insider_datasets.py`, `sec_insider_history.py` (`git ls-files`); `data/gdelt.py` und `data/whitehouse.py` sind nur in CODEOWNERS reserviert — [.github/CODEOWNERS:38-39](../../.github/CODEOWNERS)
- `EdgarClient`: Pflicht-User-Agent mit Kontakt, Ratenbegrenzung, `get`/`get_bytes` — [src/finance_ai/data/sec_edgar.py:8-9, 35-40, 55-81](../../src/finance_ai/data/sec_edgar.py)
- `.env` über `python-dotenv`, `sec_user_agent()` wirft `MissingSetting` — [src/finance_ai/config.py:13-28](../../src/finance_ai/config.py); Vorlage [.env.example:3-4](../../.env.example); `.env` nie committen, nie loggen; keine ungeprüften Nutzereingaben in URLs; SQL nur mit Parametern — [CLAUDE.md:15](../../CLAUDE.md)
- `DailyPriceStore(path, fetcher=fetch_yahoo_daily)`: Cache in eigener SQLite-Datei, nur `ensure` geht ins Netz, „auch ‚nichts gefunden‘ wird gespeichert“, Tabelle `fetched` sperrt ein erneutes Laden — [src/finance_ai/paper_trading/daily_prices.py:18-20, 115-130, 133-179](../../src/finance_ai/paper_trading/daily_prices.py)
- `PriceSource`-Protokoll (`first_at_or_after`, `last_at_or_before`) und `StaticPriceSource` für Tests — [src/finance_ai/paper_trading/prices.py:22-66](../../src/finance_ai/paper_trading/prices.py)
- Stundenkurse von Yahoo nur für 730 Tage, deshalb Tageskurse im Backtest — [src/finance_ai/paper_trading/daily_prices.py:3-7](../../src/finance_ai/paper_trading/daily_prices.py)
- Der Kursabruf soll hinter einer Schnittstelle bleiben, weil inoffizielle Quellen ausfallen — [docs/PLAN.md:258-259](../../docs/PLAN.md)

### Inferences
- Für Indikatoren auf Kursbasis (IWM gegen 200-Tage-Schnitt, Drawdown, ^VIX, `^TNX`/`^IRX` als Zinsstruktur-Ersatz) reicht `DailyPriceStore` + `DailyPriceSource`. Kurse werden nicht revidiert, das Vintage-Problem entfällt. Achtung: `ensure` lädt jeden Ticker nur einmal (daily_prices.py:164-166). Für den Live-Betrieb braucht es einen eigenen Refresh, sonst veraltet der Cache. `yahoo_symbol()` lässt `^VIX` unverändert (ersetzt nur `.` und `/`, daily_prices.py:62-64).
- FRED (z. B. `T10Y3M`, `SAHMREALTIME`, `USREC`) bräuchte `src/finance_ai/data/fred.py` mit `urllib` wie `sec_edgar.py`, einer festen Liste erlaubter Serien-IDs (Sicherheitsregel aus CLAUDE.md:15) und optional `FRED_API_KEY` in `.env` nach dem Muster von `config.py`.
- Politische Faktoren (Wahljahr, Partei im Weißen Haus, Kongressmehrheit) sind deterministische Kalender. Am besten eine versionierte, mit Quelle belegte Tabelle als Fixture/Datei, kein Netzabruf.

### Gaps
- Ob FRED-CSV-Abrufe ohne API-Schlüssel stabil möglich sind, ob ALFRED-Vintages einen Schlüssel brauchen und ob Yahoo `^VIX`/`^TNX` lückenlos ab 2006 liefert, ist im Repo nicht geprüft. Vor dem Bau mit einem `@pytest.mark.network`-Test klären.
- GDELT als Quelle für ein „politisches Klima“ ist geplant (C), aber es gibt keinen Code und keine Fixture.

## 5. Betrieb, Pilot, Scheduler und Dashboard: wo ein Check andocken kann

### Takeaway
Der Betrieb ist ein stündlicher `betrieb lauf` aus der Windows-Aufgabenplanung (Backup → Scan → Kurse → Entscheidung → Protokollzeile). Ein Broker-Pilot ist geplant, aber noch nicht gebaut (Abschalten bei −25 %, gestufte Warnungen, tägliche Mail). Das Dashboard (Streamlit, B) zeigt Übersicht, Briefings, Signale, Backtest und Einstellungen und rechnet nicht selbst. Die natürlichen Andockpunkte sind ein zusätzlicher Schritt in `run_once` und das Warnsystem.

### Cited Findings
- `betrieb lauf`: tägliches Backup, Scan seit letztem Erfolg, Stundenkurse, Entscheidung „jetzt“, Zeile in `operation_runs`; ohne Kurse keine Entscheidung — [src/finance_ai/betrieb.py:15-27](../../src/finance_ai/betrieb.py); `run_once` fängt je Schritt `Exception` und protokolliert — [src/finance_ai/betrieb.py:120-177](../../src/finance_ai/betrieb.py); CLI-Unterbefehle per `argparse` — [src/finance_ai/betrieb.py:400-423](../../src/finance_ai/betrieb.py)
- Zeitsteuerung: Windows-Aufgabenplanung stündlich — [docs/PLAN.md:30](../../docs/PLAN.md); PowerShell-Skripte nur für die Latenz-Messung — [scripts/register-latency-task.ps1](../../scripts/register-latency-task.ps1), [README.md:63-76](../../README.md)
- Pilot: mindestens 10 Handelstage auf dem Paper-Konto des Brokers; Anbindung inkl. „Abschalten bei −25 %, Notfall-Verkauf, tägliche Mail“ bis Anfang Februar; Pilot nur bei Backtest „bestanden“ — [docs/plans/2026-12-16-entscheidungsvorlage.md:261-270](../../docs/plans/2026-12-16-entscheidungsvorlage.md); Abschalten bei −25 % am Broker-Kontowert, Warnungen bei −10 %/−20 % vom Höchststand — [docs/WEG-ZUM-ECHTEN-GELD.md:97-125](../../docs/WEG-ZUM-ECHTEN-GELD.md)
- Bestehende Abbruchregel im Code: `verdict()` → `Verdict.STOP` bei Verlust unter `MAX_LOSS`, sonst Vergleich mit dem ETF — [src/finance_ai/evaluation/report.py:33-39, 117-127](../../src/finance_ai/evaluation/report.py); im Dashboard als Warnung „Abbruchregel greift“ — [src/finance_ai/dashboard/data.py:85-110](../../src/finance_ai/dashboard/data.py); Abbruch bei Rückstand zum ETF ist nur gemeldet, nicht umgesetzt — [docs/KONZEPT.md:146-148](../../docs/KONZEPT.md)
- Dashboard-Tabs `overview, briefings, signals, backtest, config` — [src/finance_ai/dashboard/app.py:287](../../src/finance_ai/dashboard/app.py); Netzzugriff nur über „Kurse aktualisieren“ — [src/finance_ai/dashboard/app.py:279](../../src/finance_ai/dashboard/app.py), [README.md:44-48](../../README.md); Startkonfiguration `dashboard-demo` auf Port 8510 in `.claude/launch.json`
- Nicht gemergt: Branch `feat/waechter` mit `src/finance_ai/waechter.py` (Lebenszeichen an healthchecks.io aus jedem `lauf`), Branch `feat/broker-schicht` (Broker-Journal) — `git diff --stat main...feat/waechter`, `main...feat/broker-schicht`
- Briefing je Entscheidung als Markdown (`write_briefing`) — [src/finance_ai/decision/agent.py:237-256](../../src/finance_ai/decision/agent.py)
- CI: `pytest -q` ohne Netz unter Windows bei jedem PR — [.github/workflows/tests.yml:18-32](../../.github/workflows/tests.yml)

### Inferences
- Bewertung der vier Optionen:
  1. **Als neuer Experte:** passt nicht (Frage 2). Abgelehnt.
  2. **Als Gate/Overlay in `decision/`:** technisch sauber machbar (neue Ablehnungsregel in `_rejection`, Grund wird gespeichert). Nach WEG:42-44 aber nur mit Studienbeleg und vor dem Einfrieren am 15.01.2027, sonst neuer Backtest. Erst als Phase 3.
  3. **Als Pre-Trade-Check-Skript / Schritt im Lauf:** passt am besten zur bestehenden Architektur. Berechnen, protokollieren, im Briefing nennen, später per Mail/Push warnen, ohne Orders zu ändern. Ändert keinen Fingerabdruck und gefährdet nicht den Zeitplan zum Piloten.
  4. **Als Dashboard-Panel:** sinnvoll als Anzeige, gehört aber B und hängt an E13 (Dashboard-Auswertungen bis nach dem Piloten verschieben, [docs/plans/2026-12-16-entscheidungsvorlage.md:237-243](../../docs/plans/2026-12-16-entscheidungsvorlage.md)).
- Empfehlung: zuerst Option 3, nur beobachtend; parallel eine vorab registrierte Auswertung „Insider-Vorsprung nach Regime“ im Prüfabschnitt; Option 2 erst nach einer Studie und als neuer Backtest.

### Gaps
- Mail/Push-Infrastruktur gibt es auf `main` noch nicht. Die Warnstufen aus WEG:115-121 sind nicht gebaut, ein Regime-Hinweis hätte dort heute keinen Kanal.

## 6. Konkreter Integrationsvorschlag

### Takeaway
Drei Phasen, die den eingefrorenen Weg zum Piloten nicht stören: (1) `src/finance_ai/regime/` (A) berechnet einen `RegimeSnapshot` aus Kurs- und FRED-Daten mit `available_from`, protokolliert ihn je Lauf und nennt ihn im Briefing. Wirkung auf Orders: null. (2) Eine vorab festgelegte Aufteilung der Backtest-Ergebnisse nach Regime (B, `evaluation/`), nur im Prüfabschnitt. (3) Erst mit Studienbeleg ein abschaltbares Gate in `decide()`, Standard „aus“, eingetragen in `code_rules()`, mit neuem Backtest.

### Cited Findings (Konventionen, auf die sich der Vorschlag stützt)
- Frozen dataclasses mit `slots=True` und Prüfung in `__post_init__` — [src/finance_ai/core/models.py:51-85](../../src/finance_ai/core/models.py), [src/finance_ai/decision/agent.py:47-61](../../src/finance_ai/decision/agent.py)
- Injizierbare Uhr (`Clock = Callable[[], datetime]`) und Netz-Abrufer (`fetcher`) für Tests — [src/finance_ai/experts/insider.py:64-68](../../src/finance_ai/experts/insider.py), [src/finance_ai/paper_trading/daily_prices.py:59, 136](../../src/finance_ai/paper_trading/daily_prices.py)
- Ablehnung als Text-Grund in `outcomes` — [src/finance_ai/decision/agent.py:170-171, 206-219](../../src/finance_ai/decision/agent.py)
- Neue Code-Regel → `code_rules()` — [src/finance_ai/decision/regelwerk.py:13, 26-44](../../src/finance_ai/decision/regelwerk.py); neue Einstellung → Standard = bisheriges Verhalten — [src/finance_ai/core/settings.py:48-52](../../src/finance_ai/core/settings.py)
- Schritt in `run_once` mit eigenem `try/except` und Eintrag in `errors` — [src/finance_ai/betrieb.py:137-162](../../src/finance_ai/betrieb.py)
- Schemaänderung = neue Migration am Ende von `MIGRATIONS` (wäre Nr. 9) — [src/finance_ai/core/storage.py:20-23, 283-286](../../src/finance_ai/core/storage.py)
- Fixtures unter `tests/fixtures/<quelle>/`, Laden über `Path(__file__).parent / "fixtures" / ...`, Netztests mit `@pytest.mark.network` — [tests/test_insider.py:24, 200](../../tests/test_insider.py), [tests/test_sec_company.py:3, 20-25, 169](../../tests/test_sec_company.py); Testmuster mit `StaticPriceSource` und festem `T0` — [tests/test_decision.py:12-40](../../tests/test_decision.py)
- Plan-Dokumente unter `docs/plans/JJJJ-MM-TT-<thema>.md`, TDD gegen Fixtures — [CLAUDE.md:13](../../CLAUDE.md)

### Vorschlag im Detail (Inferenz, nicht im Repo beschlossen)

**Dateien und Zuständigkeit**

| Datei | Bereich | Inhalt |
|---|---|---|
| `docs/plans/2027-01-xx-regime-check.md` | A | Plan, Hypothesen und Schwellen **vor** jeder Auswertung festgelegt (Präregistrierung) |
| `src/finance_ai/data/fred.py` | A (CODEOWNERS ergänzen) | `FredClient` mit `urllib`, Allowlist der Serien, Cache in `data/macro.sqlite` |
| `src/finance_ai/regime/__init__.py`, `indicators.py`, `check.py`, `__main__.py` | A (fällt unter `*`) | reine Berechnung + CLI |
| `src/finance_ai/regime/politik_kalender.py` oder `tests/fixtures/regime/politik_kalender.csv` | A | Wahltermine, Partei Präsident/Kongress, je Zeile Quellenlink |
| `core/storage.py` Migration 9 `regime_snapshots` | A | Protokoll je Lauf |
| `betrieb.py` Schritt „Regime“ in `run_once` | A | berechnen, speichern, Fehler ins Protokoll |
| `evaluation/regime_split.py` | B | Auswertung nach Regime, nur Prüfabschnitt |
| `dashboard/regime_view.py` + Tab | B | Anzeige (nach E13 erst nach dem Piloten) |
| `tests/test_regime.py`, `tests/test_fred.py`, `tests/fixtures/fred/`, `tests/fixtures/regime/` | A | TDD gegen Fixtures |

**Signaturen (an bestehende Konventionen angelehnt)**

```python
# src/finance_ai/data/fred.py
ALLOWED_SERIES = frozenset({"T10Y3M", "SAHMREALTIME", "BAMLH0A0HYM2", "USREC"})

@dataclass(frozen=True, slots=True)
class Observation:
    series: str
    day: date              # Bezugsdatum
    value: Decimal         # Decimal wie im ganzen Projekt, kein float
    available_from: datetime  # Veröffentlichung, mit Zeitzone

Fetcher = Callable[[str], str]          # Serien-ID -> CSV-Text; in Tests aus Fixture

class MacroStore:                        # Muster DailyPriceStore
    def __init__(self, path: Path, fetcher: Fetcher = fetch_fred_csv): ...
    def ensure(self, series: str, *, refresh_after: timedelta | None = None) -> bool: ...
    def last_known(self, series: str, at: datetime) -> Observation | None:
        """Jüngster Wert mit available_from <= at (kein Blick in die Zukunft)."""
```

```python
# src/finance_ai/regime/indicators.py
class Regime(StrEnum):
    NORMAL = "normal"
    ANGESPANNT = "angespannt"
    KRISE = "krise"

@dataclass(frozen=True, slots=True)
class RegimeSnapshot:
    at: datetime
    regime: Regime
    gruende: tuple[str, ...]           # wie outcomes: lesbare Begründung je Kriterium
    werte: Mapping[str, Decimal | None]  # z. B. iwm_vs_sma200, vix, t10y3m, sahm
    quellen: tuple[str, ...]           # Links wie bei Signal.source_url
    wahljahr: bool
    praesident_partei: str | None

def compute_regime(
    at: datetime,
    prices: PriceSource,               # DailyPriceSource oder CachedPriceSource
    macro: MacroStore | None,
    rules: RegimeRules = RegimeRules(),
) -> RegimeSnapshot: ...

@dataclass(frozen=True, slots=True)
class RegimeRules:                     # Schwellen fest im Code, in code_rules() aufgenommen
    benchmark: str = "IWM"
    trend_days: int = 200
    vix_stress: Decimal = Decimal("30")
    sahm_trigger: Decimal = Decimal("0.5")
```

```python
# src/finance_ai/regime/check.py  (Phase 1, wirkt nicht auf Orders)
def run_check(conn: sqlite3.Connection, at: datetime, prices: PriceSource,
              macro: MacroStore | None) -> RegimeSnapshot: ...   # berechnen + speichern
# CLI:  python -m finance_ai.regime check [--at 2026-12-23T15:00Z]
#        python -m finance_ai.regime verlauf --von 2006-01-01   (für die Auswertung)
```

```python
# Phase 3, nur nach Studienbeleg und vor/als neuer Backtest:
# decision/agent.py
@dataclass(frozen=True, slots=True)
class DecisionRules:
    ...
    regime_gate: str | None = None   # None = aus (settings.py:48-52: Standard = bisheriges Verhalten)

RegimeLookup = Callable[[datetime], Regime | None]

def decide(..., market_cap: MarketCapLookup | None = None,
           regime: RegimeLookup | None = None) -> Decision: ...
# in _rejection: if rules.regime_gate and regime and regime(at) is Regime.KRISE:
#     return "Regime-Filter: krise"   # landet wie jeder Grund in `decisions`
# decision/regelwerk.py code_rules(): Gruppe "Regime" mit RegimeRules + Quelle der Studie
# evaluation/measure.py run_window(): regime-Lookup durchreichen (B)
```

**Optional statt Gate: Tag + Beobachtungs-Portfolio.** Neuer Tag `regime_krise` in `core/models.py:19-27`. Der Lauf setzt ihn beim Speichern des Signals (wie Beschluss 16). Dazu ein `PortfolioSpec("kontrolle:ohne-krise", exclude_tags={"regime_krise"}, counts_for_verdict=False)` nach dem Vorbild von `testrun.py:137-145`. So entsteht ein Schattenvergleich, ohne das Urteil zu verändern. Ein neues Portfolio heißt allerdings ein neuer Testlauf, weil Portfolios eingefroren sind (`testrun.py:1-7`).

**Konfiguration**
- `.env`: optional `FRED_API_KEY=` (nur falls die API statt CSV genutzt wird), gelesen über eine neue Funktion in `config.py` nach dem Muster von `sec_user_agent()` (config.py:20-28). Nie loggen.
- Schwellen in `RegimeRules` im Code und in `code_rules()`, nicht in `config/`. Nur dann sind sie eingefroren (regelwerk.py:13). Eine abschaltbare Wirkung (Phase 3) gehört in `DecisionRules` + `settings_to_json`/`settings_from_json` (settings.py:47-102), Standard `None`.
- Speicherpfad: `data/macro.sqlite` (nicht committen, wie `data/latency.sqlite`, README:121).

**Tests (TDD, vor dem Code)**
1. `test_fred.py`: echte, gekürzte CSV-Antwort als Fixture `tests/fixtures/fred/T10Y3M.csv`. Parsen ergibt `Observation` mit `Decimal`. Unbekannte Serien-ID wirft `ValueError` (Allowlist). `last_known(at)` gibt keinen Wert mit `available_from > at` zurück.
2. `test_regime.py`: `StaticPriceSource` mit IWM-Reihe unter dem 200-Tage-Schnitt → `ANGESPANNT`. Dazu VIX > 30 → `KRISE`. Wert am Tag `at` nach 16:00 sichtbar, um 09:30 nur der Vortag plus die Eröffnung (Look-ahead-Test analog market_data.py:128-146).
3. Ein Fixture-Test „bekannter vergangener Zustand“ nach Regel 4 (PLAN:226-229), z. B. Oktober 2008 = `KRISE`, Juni 2017 = `NORMAL`, mit Kursen als Fixture.
4. `test_betrieb.py`: Regime-Fehler landet in `OperationRun.error`, die Entscheidung läuft trotzdem (Muster betrieb.py:137-162).
5. Phase 3: `decide()` ohne `regime` und mit `regime_gate=None` liefert dieselben Orders wie vorher (Regressionstest). Altes Settings-JSON ohne `regime_gate` lädt als `None`.
6. `@pytest.mark.network`: ein echter Abruf von FRED und `^VIX`, nur auf Wunsch.

**Backtest ohne Look-ahead**
- Regime je Handelstag `at` (09:30 New York) nur aus `prices.last_at_or_before(at)` und `macro.last_known(at)`. Bei Monatsdaten gilt `available_from` = Veröffentlichungstag, nicht das Monatsende. Wo ALFRED-Vintages fehlen, nur nicht revidierte Reihen nutzen (Kurse, Zinsdifferenzen, `SAHMREALTIME` laut FRED als Echtzeitreihe angelegt, das ist zu prüfen).
- Phase 2 (B): `regime_split(results: Sequence[SignalResult], regime_at: Callable[[date], Regime]) -> dict[Regime, Summary]` auf Basis von `measure.summarize` ([src/finance_ai/evaluation/measure.py:243-263](../../src/finance_ai/evaluation/measure.py)). Nur Prüfabschnitt 2011-07 bis 2022-12, Schwellen und Hypothese vorher im Plan festgeschrieben. Der zurückgehaltene Zeitraum bleibt tabu.
- Für die Bewertung mehrerer Regime-Varianten die Korrekturen aus [docs/theorie/06-backtests-und-statistik.md:9-31](../../docs/theorie/06-backtests-und-statistik.md) anwenden (t > 3, Deflated Sharpe). Bei nur ~2 Krisen im Datensatz ist ein „signifikanter“ Effekt nicht zu erwarten. Das Ergebnis ist dann „kein Beleg“, kein Grund zum Nachjustieren.

### Inferences (Kritik an der Grundidee, für den Bericht)
- Zielkonflikt: Die Strategie kauft Small Caps nach Insider-Käufen und misst sich am IWM. Ein Gate, das in Krisen nicht kauft, hält Bargeld. Bargeld „zählt im Vergleich mit dem ETF gegen das Portfolio“, wenn der Markt sich erholt ([docs/plans/2026-12-16-entscheidungsvorlage.md:140-142](../../docs/plans/2026-12-16-entscheidungsvorlage.md)). Ein Regime-Gate kann also das ETF-Urteil verschlechtern, gerade nach Tiefpunkten, an denen Insider oft kaufen.
- Zeitplan: Ein wirksames Gate jetzt einzubauen, würde Block 2 der Entscheidungsvorlage (Einfrieren bis 15.01.2027) aufbrechen oder einen zweiten Backtest erzwingen. Die Projektregeln sprechen klar für „beobachten statt eingreifen“ bis nach dem Piloten.
- Der sinnvollste Nutzen kurzfristig ist Risiko-Kommunikation: Regime-Zeile im Briefing und später in der täglichen Mail (WEG:107-121). Das ist auch der einzige Teil, der ohne Studienbeleg mit den Regeln vereinbar ist.

### Gaps
- Keine Studie im Repo, die ein Regime-Gate für Insider-Käufe bei kleinen Firmen stützt. Ohne sie verbietet WEG:42-44 Phase 3.
- Unklar, ob Bereich C den „politischen“ Teil (Wahlen, Regierungswechsel) als Teil des Politik-Experten sehen würde. Das wäre vor dem PR mit @elouanhsg zu klären (Regel 5).
- Nicht geprüft: Verfügbarkeit und Lizenzbedingungen von FRED-/ALFRED-Daten, Historie von `^VIX`/`^TNX` bei Yahoo ab 2006.
