# Regime-Check – Präregistrierung (Phase 0) und Implementierungsplan (Phase 1)

> **Für ausführende Agenten:** PFLICHT-SKILL: superpowers:subagent-driven-development
> (empfohlen) oder superpowers:executing-plans, Aufgabe für Aufgabe. Schritte
> mit Checkbox (`- [ ]`). **Teil A ist eingefroren.** Kein Agent ändert dort
> einen Wert, auch nicht „zur Korrektur“. Ein Fehler in Teil A wird als neuer
> Abschnitt „Nachtrag“ mit Datum angehängt, der alte Text bleibt stehen.

Stand: 2026-12-24 · Bereich A (@zaole05-stack) · Phase 2 mit Bereich B (@Jumikage)

**Ziel:** Im täglichen Lauf eine Einordnung der Marktlage berechnen und
speichern (Rezessionsrisiko, Inflation, Straffung, Normal), dazu historische
Basisraten mit Fallzahl. Die Einordnung wirkt auf keine Order. Außerdem legt
dieser Plan vorab fest, wie Bereich B einmalig prüft, ob der Insider-Vorsprung
je Regime verschieden ist.

**Warum:** Die Berichte `reports/Politische Trends und Aktien seit 1965.md`
und `… seit 1871.md` empfehlen einen Regime-Check, der nur beobachtet. Damit
er nicht zum Data Snooping wird, müssen Variablen, Schwellen und Urteilsregel
feststehen, bevor jemand Backtest-Ergebnisse sieht. Das Regelwerk wird am
15.01.2027 eingefroren (`docs/plans/2026-12-16-entscheidungsvorlage.md`,
Block 2). Danach wird der zurückgehaltene Zeitraum 2023–2026 genau einmal
ausgewertet (`docs/WEG-ZUM-ECHTEN-GELD.md`, Abschnitt 2).

**Architektur:** Ein neues Paket `src/finance_ai/regime/` gehört ohne eigene
CODEOWNERS-Zeile zu Bereich A, wie `latency/`. `data/fred.py` lädt
Makroreihen mit dem Tag ihrer **Erstveröffentlichung** laut ALFRED.
`regime/indicators.py` klassifiziert aus Werten, die zum Zeitpunkt `at`
bekannt waren. `regime/basisraten.py` liest eine kleine Fixture. In
`run_once` kommt ein Schritt nach der Entscheidung mit eigenem `try/except`.
Die Snapshots landen in Migration 13.

**Technik:** Python 3.12, sqlite3, `urllib` (FRED-API, JSON), `csv`,
`Decimal`, pytest. Keine neue Abhängigkeit.

**Spec:** Teil A dieses Dokuments. Dazu die Integrationsabschnitte beider
Berichte. Wo diese Berichte und Teil A sich widersprechen, gilt Teil A. Die
Abweichungen stehen in A.9.

---

# Teil A – Präregistrierung (eingefroren am 2026-12-24)

## A.1 Was dieser Check ist und was nicht

- Er **beobachtet**. Bis zum Ende des Piloten wirkt er nicht auf `decide()`,
  auf `DecisionRules`, auf `code_rules()` oder auf einen Fingerabdruck.
- Auch ein positives Ergebnis in Phase 2 führt **in diesem Regelwerk zu
  keiner Regel**. Das Regelwerk wird am 15.01.2027 eingefroren, und der
  zurückgehaltene Zeitraum ist für den Hauptbacktest reserviert. Ein
  Regime-Gate bräuchte einen eigenen, noch ungesehenen Prüfzeitraum. Den gibt
  es erst mit Daten aus dem Paper-Konto nach seiner Festlegung (Phase 3).
- Er sagt keine Kurse voraus. CAPE, EPU und GPR klassifizieren nicht, weil sie
  keine belegte Timing-Kraft haben (Goyal & Welch, *RFS* 2008). Sie erscheinen
  höchstens als Kontext (Phase 1b).

## A.2 Variablen

Alle Makroreihen kommen von FRED/ALFRED (St. Louis Fed). Die Allowlist ist
abschließend.

| Kennung | Reihe | Takt | Bekannt ab (`available_from`) | Rolle |
|---|---|---|---|---|
| `T10Y3M` | 10J minus 3M Treasury | täglich | Beobachtungstag + 1 Tag, 00:00 ET | Straffung |
| `BAA10Y` | Moody's Baa minus 10J Treasury | täglich | wie `T10Y3M` | Kreditsprung |
| `CPIAUCNS` | CPI-U, nicht saisonbereinigt | monatlich | Erstveröffentlichung laut ALFRED (`realtime_start` der ersten Vintage) + 1 Tag, 00:00 ET | Inflation |
| `SAHMREALTIME` | Sahm-Regel in Echtzeit | monatlich | Erstveröffentlichung **von `UNRATE` für denselben Monat** + 1 Tag, 00:00 ET | Rezessionsrisiko |
| `UNRATE` | Arbeitslosenquote | monatlich | nur als Datumsquelle für `SAHMREALTIME` | – |
| `IWM` | Russell-2000-ETF, Yahoo, `adj_close` | täglich | Schluss von Tag d ab d 16:00 ET | Kontext: Trend |
| `^VIX` | Cboe VIX, Yahoo, `close` | täglich | wie `IWM` | Kontext: Stress |

Gründe für die Abweichungen von den Berichten:

- **`BAA10Y` statt `BAMLH0A0HYM2`.** FRED liefert die ICE-HY-Spreads seit
  April 2026 nur noch für die letzten 3 Jahre. Das stand am 24.12.2026 auf
  der Reihenseite: „Starting in April 2026, this series will only include 3
  years of observations“. Daten gab es dort nur ab 2023-12-26. Für 2011–2022
  ist die Reihe damit nicht verfügbar. Außerdem erlaubt ICE nur den internen
  Gebrauch („internal use only“). `BAA10Y` reicht bis 1986-01-02 zurück.
- **Bekannt-ab aus ALFRED statt fester Verzögerung.** Der CPI für September
  2013 erschien wegen des Shutdowns erst am **2013-10-30** (ALFRED, geprüft am
  24.12.2026). Der für August erschien am 2013-09-17. Der Oktober 2025 fehlt
  in `CPIAUCNS` ganz.
- **Sahm über `UNRATE`.** Die ALFRED-Vintages von `SAHMREALTIME` beginnen
  erst am **2019-09-06**: Der Wert für Januar 2011 hat `realtime_start`
  2019-09-06. Ihr erstes Datum ist also kein Veröffentlichungstag. Die
  Reihe ist aber aus Echtzeit-Vintages der Arbeitslosenquote gebaut. Der Wert
  für Monat m war daher am Tag bekannt, an dem `UNRATE` für m zuerst erschien,
  für Januar 2011 am **2011-02-04** (ALFRED).
- **Tagesreihen ohne ALFRED:** Zins- und Spread-Tageswerte sind Marktschlüsse vom selben Tag und werden praktisch nicht revidiert. Ob die ALFRED-Vintages dieser Reihen bis 2011 zurückreichen, ist ungeprüft (Abruf am 24.12.2026 scheiterte). Würden sie erst später beginnen, wäre jeder Wert vor diesem Datum „unbekannt“, wie bei `SAHMREALTIME`. Deshalb gilt für sie der Beobachtungstag + 1 Tag und der heutige Wert.
- **+1 Tag, 00:00 ET:** ALFRED nennt nur ein Datum, keine Uhrzeit. Am Tag der
  Veröffentlichung gilt der Wert deshalb noch nicht als bekannt. Das ist
  vorsichtig und kostet höchstens einen Tag.

**Veraltete Werte gelten als fehlend:**

- Bei Monatsreihen darf das Beobachtungsdatum (der Monatserste) höchstens
  100 Tage vor `at` liegen.
- Bei Tagesreihen darf das Beobachtungsdatum höchstens 10 Kalendertage vor
  `at` liegen.

## A.3 Abgeleitete Größen

- `kurve_20` = Mittel der letzten 20 bekannten `T10Y3M`-Werte. Fehlt
  einer der 20 Werte, ist `kurve_20` fehlend.
- `kredit_63` = letzter bekannter `BAA10Y`-Wert minus der Wert 63 Beobachtungen
  davor, in Prozentpunkten.
- `cpi_jahr(m)` = `CPIAUCNS(m) / CPIAUCNS(m−12) − 1`, für den letzten bekannten
  Monat m. Fehlt m−12 oder m−24, ist der Wert fehlend. Ein fortgeschriebener
  Wert zählt nicht.
- `cpi_steigend` = `cpi_jahr(m) > cpi_jahr(m−12)`. Das ist dieselbe
  Definition wie in `skripte/base.py`, aus der die Basisrate stammt.
- `sahm` = letzter bekannter `SAHMREALTIME`-Wert.
- Kontext: `iwm_trend` = `adj_close` des letzten sichtbaren Tages geteilt durch
  das Mittel der letzten 200 sichtbaren `adj_close` − 1; `vix` = letzter
  sichtbarer Schluss.

## A.4 Schwellen und Klassifikation

| Bedingung | Schwelle | Herkunft |
|---|---|---|
| R1 Sahm | `sahm` ≥ 0,50 | Sahm (2019), Definition der Reihe |
| R2 Kreditsprung | `kredit_63` ≥ +0,50 pp | **gesetzt, nicht geschätzt** (siehe unten) |
| I Inflation | `cpi_jahr` ≥ 5,0 % **und** `cpi_steigend` | Neville et al. (2021), wie Bericht 1871 |
| S Straffung | `kurve_20` < 0 | Bericht 1965 |

Vorrang, die erste zutreffende Zeile gilt:

1. R1 oder R2 → `REZESSIONSRISIKO`
2. I → `INFLATION`
3. S → `STRAFFUNG`
4. Fehlt eine der Größen `sahm`, `kredit_63`, `cpi_jahr`, `kurve_20` →
   `UNBEKANNT`
5. sonst → `NORMAL`

Eine Klasse mit Vorrang kann also auch bei teils fehlenden Daten feststehen.
`NORMAL` dagegen setzt voraus, dass alle vier Größen vorliegen.

`verstaerker_aktiv` = Anzahl erfüllter Bedingungen aus {R1 oder R2, I}, also
0 bis 2. `verstaerker_messbar` = 2. Die Bankenkrise aus Bericht 1871 lässt sich
nicht in Echtzeit messen, denn die JST-Krisendaten werden erst im Nachhinein
gesetzt. Sie wird deshalb nicht mitgezählt. Das Briefing nennt das ausdrücklich.

**Zur Schwelle R2:** Bericht 1965 nannte 100 bp auf den HY-Spread. Diese Reihe
fällt weg (A.2). Die 0,50 pp für `BAA10Y` beruhen auf der **ungeprüften
Annahme**, dass Baa-Spreads etwa halb so stark schwanken wie HY-Spreads. Die
Schwelle wird weder an 2011–2022 noch an späteren Daten nachjustiert. Ist sie
schlecht gewählt, zeigt Phase 2 „kein Beleg“, und so wird es berichtet.

## A.5 Basisraten (Fixture `tests/fixtures/regime/basisraten.csv`)

Die Zahlen sind aus `research_notes/Politische Trends und Aktien seit 1871/daten/`
abgeleitet. Gemessen ist die Monats-Gesamtrendite real (Shiller, `MONAT_RTR`),
Bären ab −20 % per Zickzack.

| klasse | n_episoden | tiefe_median | erholung_median_monate | rendite_1j | rendite_10j | belastbarkeit | zeitraum | Quelle (Datei, Zeile) |
|---|---|---|---|---|---|---|---|---|
| `baer_mit_rezession` | 14 | −0,327 | 49,5 | – | – | robust | 1871–2026 | `baserates_bears_by_split.csv`, True/NBER |
| `baer_ohne_rezession` | 7 | −0,267 | 28 | – | – | mittel | 1871–2026 | `baserates_bears_by_split.csv`, False/NBER |
| `baer_mit_bankenkrise` | 4 | −0,433 | 51,5 | – | – | anekdotisch | 1871–2020 | `baserates_bears_by_split.csv`, True/JSTcrisis |
| `inflation_5_steigend` | 11 | – | – | −0,008 | 0,093 | robust | 1914–2026 | `baserates_cpi_regime_forward.csv`, f1 bzw. f10, 1914–2026, „4 >=5 rising“ (Mittelwerte) |

Feste Regeln:

- Hat eine Klasse `n_episoden` < 5, ist sie `anekdotisch`. Eine Klasse mit
  5 bis 9 Episoden ist höchstens `mittel`.
- Die Basisraten, die zu jedem Regime gehören:
  - `REZESSIONSRISIKO` bekommt `baer_mit_rezession` und `baer_mit_bankenkrise`.
  - `INFLATION` bekommt `inflation_5_steigend`.
  - `STRAFFUNG` und `NORMAL` bekommen `baer_ohne_rezession`.
  - `UNBEKANNT` bekommt keine.
- Die Fixture enthält nur abgeleitete Kennzahlen, keine Shiller- oder
  JST-Rohreihen. Grund sind die Lizenzen: Bericht 1871 nennt sie unter
  „Drittens“.
- `erholung_median_monate` ist ein `Decimal`, weil der Median 49,5 beträgt.
  Bericht 1871 hatte dafür `int`.

## A.6 Phase 2: Insider-Vorsprung je Regime (Bereich B, einmalig)

| Begriff | Festlegung |
|---|---|
| Stichprobe | Ergebnisse aus `measure.single_results`, Stufe `Tier.REALISTIC`, mit den eingefrorenen Regeln. Es zählen nur Signale mit Meldetag ab 2011-07-01, deren **Ausstieg spätestens am 2022-12-31** liegt. So berührt kein Kurs den zurückgehaltenen Zeitraum |
| Regime je Signal | `compute_regime(at=_next_day(filing_date))`, also der Wissensstand zum Einstieg (`measure._next_day`) |
| Größe | `SignalResult.excess`, also der Vorsprung vor IWM nach Kosten und Steuer |
| Hypothese H1 | Der mittlere Vorsprung ist bei `REZESSIONSRISIKO` anders als bei `NORMAL` |
| Hypothese H2 | Der mittlere Vorsprung ist bei `INFLATION` anders als bei `NORMAL` |
| Nur beschrieben | `STRAFFUNG`, `UNBEKANNT`, die Stufen `OPTIMISTIC` und `WORST` |
| Statistik | Differenz der Mittelwerte. Bootstrap mit ganzen Kalendermonaten (nach Meldetag), getrennt je Gruppe gezogen. 10.000 Ziehungen, Seed 0, Perzentil-Intervall |
| Mehrfachtest | 2 Hypothesen, Bonferroni: 97,5-%-Intervall (Quantile 1,25 % / 98,75 %) |
| Mindestumfang | Jede der beiden verglichenen Gruppen hat ≥ 100 Signale **und** ≥ 12 verschiedene Kalendermonate. Sonst gilt „nicht auswertbar“ |
| Hälften | 2011-07 bis 2018-12 und 2019-01 bis 2022-12 (Grenze `HALF_SPLIT`) |
| **Beleg** | Mindestumfang erfüllt, **und** das 97,5-%-Intervall der Differenz schließt 0 aus, **und** die Differenz hat in beiden Hälften dasselbe Vorzeichen wie insgesamt |
| **Kein Beleg** | Alles andere, auch „nicht auswertbar“ |
| Folge „Beleg“ | Keine Regeländerung. Für das nächste Regelwerk entsteht ein Vorschlag (Phase 3). Er wird auf Paper-Daten **nach** seiner Festlegung geprüft. Ohne veröffentlichte Studie, die die Richtung begründet, entsteht kein Vorschlag (`WEG-ZUM-ECHTEN-GELD.md`, „Neue Regeln nur mit Studienbeleg“) |
| Folge „kein Beleg“ | Der Check bleibt beobachtend. Variablen und Schwellen werden **nicht** geändert, um es noch einmal zu versuchen |
| Erwartung | „Kein Beleg“. Dafür sprechen wenige Regime-Episoden in 11,5 Jahren und stark zusammenhängende Signale im März 2020 |
| Bericht | Je Gruppe: n, Monate, Mittelwert, Intervall, Hälften. Dazu das Urteil, wörtlich nach dieser Tabelle |

## A.7 Verbote

1. Niemand sieht sich 2023–2026 mit Regime-Gruppen an. Diese Daten wertet nur
   der Hauptbacktest aus, genau einmal.
2. Nach dem ersten Blick auf Phase-2-Ergebnisse ändert sich keine Schwelle,
   Variable, Vorrangregel oder Stichprobengrenze.
3. Bis zum Ende des Piloten gibt es kein Gate in `decide()`.
4. `RegimeRules` gehören nicht in `code_rules()`. Kein Fingerabdruck ändert
   sich.
5. `USREC`, `NFCI` und die JST-Krisen sind Labels für spätere Beschreibungen,
   nie Eingaben.

## A.8 Lizenzen

| Quelle | Darf ins Repo | Darf in Ausgaben |
|---|---|---|
| `CPIAUCNS`, `UNRATE`, `SAHMREALTIME`, `T10Y3M` (US-Behörden, FRED) | kurze Auszüge als Test-Fixture | ja, mit Quellenangabe |
| `BAA10Y` (© Moody's, „may not be copied … or redistributed“) | **nein**, Tests nur mit synthetischen Werten | nur eigener Snapshot-Wert im lokalen Briefing |
| Yahoo (IWM, ^VIX) | nein | nur lokal |
| Abgeleitete Basisraten (A.5) | ja | ja, mit Zitat |

Die FRED-Nutzungsbedingungen liest der Mensch, der Aufgabe 1 übernimmt, vor
dem ersten Netzabruf. Ist `BAA10Y` dafür ungeeignet, fällt R2 weg, und das
steht als Nachtrag in Teil A. Die Schwelle wird dabei nicht neu gewählt.

## A.9 Abweichungen von den Berichten

| Bericht sagt | Teil A sagt | Grund |
|---|---|---|
| HY-Spread `BAMLH0A0HYM2`, Sprung > 100 bp | `BAA10Y`, Sprung ≥ 0,50 pp | Historie und Lizenz, A.2 |
| `T10Y3M` < 0 als Teil der Rezessions-Ampel | eigene Klasse `STRAFFUNG` | Bei einer Kurve allein unter null wäre die Ampel 2022-11 bis 2024 dauerhaft rot gewesen, ohne Rezession |
| `verstaerker_aktiv` 0..3 mit Bankenkrise | 0..2, Bankenkrise „nicht messbar“ | keine Echtzeitreihe |
| AQR-Korrelation, CAPE, Kreditlücke | nicht in Phase 1 | weniger Variablen, weniger Spielraum; CAPE und Kreditlücke frühestens Phase 1b |
| Briefing-Zeile in `write_briefing` | Zeile aus `regime.check.briefing_zeile`, gespeichert und per CLI | `Decision.briefing` wird nirgends gespeichert; kein Eingriff in `decision/` |
| Generator `scripts/regime_basisraten.py` | Fixture von Hand mit Quellenspalte | 4 Zeilen; die Rohdaten liegen nicht im Repo |
| Test „HY-Sprung Nov. 2026“ | Test mit synthetischer `BAA10Y`-Reihe | Lizenz |
| „Bären ohne Rezession: n = 7, robust“ | `mittel` | Regel in A.5: 5–9 Episoden höchstens `mittel` |

## A.10 Nachtrag vom 2026-12-25: Bekannt-ab der Tagesreihen

**Fehler in A.2.** Für `T10Y3M` und `BAA10Y` steht dort „Beobachtungstag + 1
Tag, 00:00 ET“. FRED veröffentlicht den Wert für Tag d aber erst im Laufe von
d+1, ohne Uhrzeit. Mit der alten Regel sähe ein Rückblick zum Einstieg am
d+1 um 09:30 ET einen Wert, den der Live-Betrieb zu dieser Zeit noch nicht hat.
Das ist ein kleiner, aber systematischer Unterschied zwischen Backtest und
Live-Betrieb. An Schwellentagen kann er R2 oder `STRAFFUNG` kippen. Gefunden
hat ihn die Abschlussprüfung des Branchs `feat/regime-check`.

**Neue Regel.** `T10Y3M` und `BAA10Y` gelten ab **Beobachtungstag + 2 Tage,
00:00 ET** als bekannt. Begründung: Der Veröffentlichungstag ist d+1. Wie bei
den Monatsreihen (A.2, „+1 Tag, 00:00 ET“) gilt der Wert am Tag seiner
Veröffentlichung noch nicht als bekannt.

**Was unverändert bleibt:**

- alle Schwellen, Fenster und Vorrangregeln (A.3, A.4);
- die Regel für veraltete Werte (A.2): Das Beobachtungsdatum ist weiterhin
  höchstens 10 Kalendertage alt;
- die Monatsreihen, `SAHMREALTIME` und die Yahoo-Reihen.

**Kosten.** Der Kontext hängt höchstens einen Handelstag länger hinterher als
nötig. Eine Schwelle wird dafür nicht neu gewählt.

**Teil B.** Dieser Nachtrag ersetzt die Regel „`date` + 1 Tag“ für
`DAILY_SERIES` in Aufgabe 1 und den Test `test_tagesreihe_ab_folgetag`.
Umgesetzt ist er in `data/fred.py` (`_load`), getestet durch
`test_tagesreihe_ab_zweitem_folgetag`.

## A.11 Nachtrag vom 2026-12-25: Schluss des VIX

**Fehler in A.2.** Für `^VIX` steht dort „wie `IWM`“, also Schluss von Tag d
ab d 16:00 ET. Cboe berechnet und veröffentlicht den VIX aber bis 16:15 ET
(Cboe Volatility Index Methodology, Abschnitt 4 „Calculation and
Dissemination“). Ein Wert zwischen 16:00 und 16:15 ET ist ein Zwischenstand.
Gefunden hat das die Code-Prüfung von PR #72.

**Neue Regel.** Der Tagesbalken von `^VIX` für Tag d gilt ab **d 16:15 ET**
als bekannt. Für `IWM` bleibt es bei d 16:00 ET.

**Was unverändert bleibt:** alle Schwellen, Fenster und Vorrangregeln (A.3,
A.4), die Regel für veraltete Werte und alle FRED-Reihen. Der VIX ist nur
Kontext (A.2, Rolle „Stress“) und geht in keine Klassifikation ein.

**Kosten.** Ein Lauf zwischen 16:00 und 16:15 ET zeigt den VIX des Vortags.

**Teil B.** Umgesetzt in `regime/indicators.py` (`SCHLUSSZEIT`, `schluss`).
Es gilt für die Sichtbarkeit in `compute_regime` ebenso wie für
`bars_aus_cache`. Getestet durch `test_vix_schluss_erst_ab_1615` und
`test_bars_aus_cache_vix_erst_ab_1615`. `test_schluss_erst_ab_1600` erwartet
um 16:00 ET jetzt den VIX des Vortags.

---

# Teil B – Phase 1: Implementierung

## Globale Vorgaben

- Kein Import aus `regime/` in `decision/`, `evaluation/` oder `core/`.
  `betrieb.py` bekommt den Check nur als optionalen Parameter.
- Die Migration 13 wird nur an `MIGRATIONS` angehängt. Ältere Migrationen bleiben unverändert.
- `FRED_API_KEY` nur aus `finance_ai.config.fred_api_key()`. Nie loggen,
  nie in Ausnahmen oder in die Datenbank schreiben. Die URL enthält den
  Schlüssel, deshalb wird auch sie nie geloggt.
- Serien-IDs nur aus `ALLOWED_SERIES`. Jede andere ID wirft `ValueError`,
  bevor eine URL entsteht.
- SQL nur mit Parametern. Zeiten in UTC über `core.storage.to_db_time` bzw.
  `from_db_time`, Börsenzeiten in `America/New_York`.
- Caches `data/macro.sqlite` und `data/regime_prices.sqlite`, durch `/data/` in
  `.gitignore` ausgeschlossen.
- Tests ohne Netz; Netz-Tests nur mit `@pytest.mark.network`.
- Arbeitsbranch: `feat/regime-check` von `main`.
- Ein PR, der `paper_trading/daily_prices.py` ändert (Aufgabe 3), braucht
  @Jumikage als Reviewer (CODEOWNERS, geteilt).

## Review-Schwerpunkte

1. **Look-ahead über Revisionen:** Ein Wert, der später revidiert wurde, darf
   nicht mit seinem heutigen Wert, aber dem alten Datum erscheinen. Erwartet:
   `last_known` liefert zu `at` die Vintage, die zu `at` galt (Aufgabe 1,
   `test_revision_zeigt_alten_wert`).
2. **Schlüssel in Fehlermeldungen:** `urllib` wirft bei HTTP-Fehlern
   Ausnahmen. Erwartet: Keine Meldung in `OperationRun.error` enthält den
   Schlüssel (Aufgabe 1, `test_fehler_ohne_schluessel`).
3. **Lauf vor Börsenschluss:** Um 09:30 ET darf der heutige Schlusskurs nicht
   in den 200-Tage-Schnitt einfließen. Erwartet: nur Tage < heute
   (Aufgabe 3, `test_schluss_erst_ab_1600`).
4. **Kein FRED-Schlüssel oder FRED nicht erreichbar:** Erwartet:
   `UNBEKANNT`, wenn keine Vorrangklasse feststeht. Der Lauf und die Orders
   laufen unverändert weiter (Aufgabe 3 und 5).
5. **Regime-Schritt verändert die Entscheidung:** Erwartet: gleiche Orders mit
   und ohne Check, gleicher `code_rules()`-Fingerabdruck (Aufgabe 5).

---

### Task 1: Aufgabe 1 – FRED/ALFRED-Speicher

**Dateien:**
- Neu: `src/finance_ai/data/fred.py`
- Ändern: `src/finance_ai/config.py` (`fred_api_key()`), `.env.example`
  falls vorhanden
- Neu: `tests/fixtures/fred/` mit `CPIAUCNS.json`, `UNRATE.json`,
  `SAHMREALTIME.json`, `T10Y3M.json` (gekürzte echte ALFRED-Antworten) und
  `BAA10Y.json` (**synthetisch**, mit Kommentar-Datei `BAA10Y.README`)
- Test: `tests/test_fred.py`

**Schnittstellen:**
- Nutzt: `core.storage.to_db_time`, `from_db_time`; Muster
  `config.sec_user_agent()` (`MissingSetting`).
- Liefert:
  - `ALLOWED_SERIES = frozenset({"T10Y3M", "BAA10Y", "CPIAUCNS", "SAHMREALTIME", "UNRATE"})`
  - `@dataclass(frozen=True, slots=True) class Observation: series: str; day: date; value: Decimal; available_from: datetime`
  - `Fetcher = Callable[[str], str]`: Serien-ID → JSON-Text von
    `fred/series/observations` mit `realtime_start=1776-07-04`,
    `realtime_end=9999-12-31`
  - `class FredError(RuntimeError)`: Meldung nur mit Serie und HTTP-Code
  - `fetch_alfred(series: str) -> str`: prüft die Allowlist und liest den
    Schlüssel aus `config.fred_api_key()`
  - `DAILY_SERIES = frozenset({"T10Y3M", "BAA10Y"})`: bekannt ab Beobachtungstag + 1 Tag, letzte Vintage
  - `class MacroStore: __init__(self, path: Path, fetcher: Fetcher = fetch_alfred)`
  - `MacroStore.ensure(self, series: str, *, refresh_after: timedelta | None = None) -> bool`
  - `MacroStore.last_known(self, series: str, at: datetime) -> Observation | None`
  - `MacroStore.history(self, series: str, at: datetime, n: int) -> list[Observation]`
    (die letzten n bekannten Beobachtungen, ältere zuerst; für `kurve_20`,
    `kredit_63` und `cpi_jahr`)

- [ ] **Schritt 1: Fehlschlagende Tests schreiben**

```python
ET = ZoneInfo("America/New_York")

def test_unbekannte_serie_ohne_url():
    with pytest.raises(ValueError):
        fetch_alfred("DGS10")

def test_shutdown_2013_cpi_erst_ab_31_oktober(store):
    before = store.last_known("CPIAUCNS", datetime(2013, 10, 30, 12, tzinfo=ET))
    after = store.last_known("CPIAUCNS", datetime(2013, 10, 31, 0, tzinfo=ET))
    assert before.day == date(2013, 8, 1)
    assert after.day == date(2013, 9, 1) and after.value == Decimal("234.149")

def test_sahm_datum_von_unrate(store):
    obs = store.last_known("SAHMREALTIME", datetime(2011, 2, 5, 0, tzinfo=ET))
    assert obs.day == date(2011, 1, 1)
    assert obs.available_from == datetime(2011, 2, 5, 0, tzinfo=ET)
    assert store.last_known("SAHMREALTIME", datetime(2011, 2, 4, 23, tzinfo=ET)).day < date(2011, 1, 1)

def test_revision_zeigt_alten_wert(store):
    # UNRATE Jan. 2011: erst 9.0 (ab 2011-02-04), ab 2012-01-06 9.1
    assert store.last_known("UNRATE", datetime(2011, 6, 1, tzinfo=ET)).value == Decimal("9.0")

def test_luecke_okt_2025_kein_wert(store):
    obs = store.history("CPIAUCNS", datetime(2025, 12, 20, tzinfo=ET), 3)
    assert date(2025, 10, 1) not in [o.day for o in obs]

def test_tagesreihe_ab_folgetag(store):
    assert store.last_known("T10Y3M", datetime(2011, 7, 5, 23, tzinfo=ET)).day < date(2011, 7, 5)
    assert store.last_known("T10Y3M", datetime(2011, 7, 6, 0, tzinfo=ET)).day == date(2011, 7, 5)

def test_fehler_ohne_schluessel(monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "geheim123")
    # urlopen durch eine Funktion ersetzen, die HTTPError mit der URL wirft
    with pytest.raises(FredError) as info:
        fetch_alfred("CPIAUCNS")
    assert "geheim123" not in str(info.value)
```

Die Werte in den Fixtures stammen aus ALFRED-Abfragen vom 24.12.2026.

`CPIAUCNS`:

| Monat | Wert | `realtime_start` |
|---|---|---|
| 2013-08 | 233.877 | 2013-09-17 |
| 2013-09 | 234.149 | 2013-10-30 |
| 2013-10 | 233.546 | 2013-11-20 |

`UNRATE`, Januar 2011:

| Wert | `realtime_start` |
|---|---|
| 9.0 | 2011-02-04 |
| 9.1 | 2012-01-06 |
| 9.2 | 2015-01-09 |
| 9.1 | 2016-01-08 |

Für den Oktober 2025 vor dem Abruf prüfen, wie ALFRED die Lücke liefert:
gar keine Zeile oder `"."`. Beides muss zu „kein Wert“ führen.

- [ ] **Schritt 2: Test laufen lassen**

Befehl: `.venv\Scripts\python -m pytest tests/test_fred.py -v`
Erwartet: FAIL mit `ModuleNotFoundError: finance_ai.data.fred`

- [ ] **Schritt 3: `data/fred.py` und `config.fred_api_key()` umsetzen**

`available_from`:

- Grundregel für Monatsreihen: `min(realtime_start)` je `date` + 1 Tag, 00:00 ET.
- Tagesreihen (`DAILY_SERIES`): `date` + 1 Tag, 00:00 ET, Wert der letzten Vintage.
- Bei `SAHMREALTIME` stattdessen das `available_from` von `UNRATE` für
  denselben Monat. Fehlt es, gibt es keinen Wert.

Revisionen: `last_known` wählt die Vintage mit
`realtime_start + 1 Tag ≤ at < realtime_end + 1 Tag`.

`"."` und fehlende Monate werden nicht gespeichert.

HTTP-Fehler werden als `FredError(f"FRED {series}: HTTP {code}")` neu
geworfen, mit `from None`.

- [ ] **Schritt 4: Tests laufen lassen**

Befehl: `.venv\Scripts\python -m pytest tests/test_fred.py -v`
Erwartet: 7 passed

- [ ] **Schritt 5: Netz-Test ergänzen** (`@pytest.mark.network`):
  `CPIAUCNS` 2013-09 hat `realtime_start` 2013-10-30. Ausführen nur mit
  gesetztem Schlüssel: `.venv\Scripts\python -m pytest tests/test_fred.py -m network -v`

- [ ] **Schritt 6: Commit**

```bash
git add src/finance_ai/data/fred.py src/finance_ai/config.py tests/test_fred.py tests/fixtures/fred/
git commit -m "FRED/ALFRED-Speicher mit Erstveröffentlichung je Beobachtung"
```

### Task 2: Aufgabe 2 – Basisraten

**Dateien:**
- Neu: `src/finance_ai/regime/__init__.py` (Docstring: nur beobachtend, Verweis auf diesen Plan)
- Neu: `src/finance_ai/regime/basisraten.py`
- Neu: `tests/fixtures/regime/basisraten.csv` (die vier Zeilen aus A.5, Spalten wie dort, `quelle` als Text)
- Test: `tests/test_basisraten.py`

**Schnittstellen:**
- Liefert:
  - `class Messung(StrEnum): MONAT_RTR = "monat_rtr"; TAG_KURS = "tag_kurs"`
  - `class Belastbarkeit(StrEnum): ROBUST = "robust"; MITTEL = "mittel"; ANEKDOTISCH = "anekdotisch"`
  - `@dataclass(frozen=True, slots=True) class Basisrate:` mit den Feldern
    - `klasse: str`
    - `n_episoden: int`
    - `tiefe_median: Decimal | None`
    - `erholung_median_monate: Decimal | None`
    - `rendite_1j: Decimal | None`
    - `rendite_10j: Decimal | None`
    - `messung: Messung`
    - `belastbarkeit: Belastbarkeit`
    - `zeitraum: str`
    - `quelle: str`
  - `BASISRATEN_PFAD: Path` (Paketdaten: Kopie der Fixture unter
    `src/finance_ai/regime/basisraten.csv`; ein Test prüft, dass beide Dateien
    gleich sind)
  - `lade_basisraten(path: Path = BASISRATEN_PFAD) -> tuple[Basisrate, ...]`
    (wirft `ValueError` bei verletzter Belastbarkeitsregel)
  - `ZUORDNUNG: Mapping[str, tuple[str, ...]]` (Regime-Wert → Klassen, wie in A.5)

- [ ] **Schritt 1: Fehlschlagende Tests schreiben**

```python
def test_werte_wie_praeregistriert():
    r = {b.klasse: b for b in lade_basisraten(FIXTURE)}
    assert (r["baer_mit_rezession"].n_episoden, r["baer_ohne_rezession"].n_episoden) == (14, 7)
    assert r["baer_mit_rezession"].tiefe_median == Decimal("-0.327")
    assert r["baer_ohne_rezession"].tiefe_median == Decimal("-0.267")
    assert r["baer_mit_rezession"].erholung_median_monate == Decimal("49.5")
    assert r["baer_mit_bankenkrise"].belastbarkeit is Belastbarkeit.ANEKDOTISCH
    assert r["inflation_5_steigend"].rendite_1j == Decimal("-0.008")
    assert r["inflation_5_steigend"].rendite_10j == Decimal("0.093")

def test_belastbarkeitsregel(tmp_path):
    # Zeile mit n_episoden=4 und belastbarkeit=robust -> ValueError
    # Zeile mit n_episoden=7 und belastbarkeit=robust -> ValueError

def test_jede_zeile_hat_quelle_und_zeitraum(): ...
def test_paketkopie_gleich_fixture(): ...
def test_zuordnung_deckt_alle_regime_ausser_unbekannt(): ...
```

- [ ] **Schritt 2: Test laufen lassen.** Befehl:
  `.venv\Scripts\python -m pytest tests/test_basisraten.py -v`. Erwartet:
  FAIL mit `ModuleNotFoundError`.
- [ ] **Schritt 3: `regime/basisraten.py` mit `csv` und `Decimal` umsetzen.**
  Kein pandas. `"–"` oder ein leeres Feld wird zu `None`.
- [ ] **Schritt 4: Tests laufen lassen.** Erwartet: 5 passed.
- [ ] **Schritt 5: Commit**: „Basisraten des Regime-Checks als Fixture“.

### Task 3: Aufgabe 3 – Klassifikation

**Dateien:**
- Neu: `src/finance_ai/regime/indicators.py`
- Ändern: `src/finance_ai/paper_trading/daily_prices.py`: `ensure(ticker, *, refresh_after: timedelta | None = None)`. Ohne Argument bleibt das Verhalten unverändert. Sonst wird neu geladen, wenn `fetched_at` älter ist.
- Test: `tests/test_regime.py`; Ergänzung in `tests/test_daily_prices.py`

**Schnittstellen:**
- Nutzt:
  - `MacroStore.last_known` und `history` (Aufgabe 1)
  - `Basisrate`, `lade_basisraten` und `ZUORDNUNG` (Aufgabe 2)
  - `DailyBar`
- Liefert:
  - `class Regime(StrEnum)` mit den Werten:
    - `REZESSIONSRISIKO = "rezessionsrisiko"`
    - `INFLATION = "inflation"`
    - `STRAFFUNG = "straffung"`
    - `NORMAL = "normal"`
    - `UNBEKANNT = "unbekannt"`
  - `@dataclass(frozen=True, slots=True) class RegimeRules:` mit den Feldern
    - `sahm: Decimal = Decimal("0.50")`
    - `kredit_pp: Decimal = Decimal("0.50")`
    - `kredit_tage: int = 63`
    - `cpi: Decimal = Decimal("0.05")`
    - `kurve_tage: int = 20`
    - `trend_tage: int = 200`
    - `max_alter_monat: int = 100`
    - `max_alter_tag: int = 10`
    - `benchmark: str = "IWM"`
    - `vix: str = "^VIX"`
  - `BarLookup = Callable[[str], Sequence[DailyBar]]` (im Lauf `DailyPriceStore.bars`)
  - `@dataclass(frozen=True, slots=True) class RegimeSnapshot:` mit den Feldern
    - `at: datetime`
    - `regime: Regime`
    - `gruende: tuple[str, ...]`
    - `werte: Mapping[str, Decimal | None]` mit den Schlüsseln `sahm`,
      `kredit_63`, `cpi_jahr`, `kurve_20`, `iwm_trend` und `vix`
    - `verstaerker_aktiv: int`
    - `verstaerker_messbar: int`
    - `basisraten: tuple[Basisrate, ...]`
    - `quellen: tuple[str, ...]`
  - `compute_regime(at: datetime, bars: BarLookup | None, macro: MacroStore | None, rules: RegimeRules = RegimeRules(), raten: Sequence[Basisrate] | None = None) -> RegimeSnapshot`

- [ ] **Schritt 1: Fehlschlagende Tests schreiben.** Makrowerte über einen
  `MacroStore` mit Fixture-Fetcher, synthetisch wo nötig.

```python
def test_vorrang_rezession_vor_inflation():   # sahm 0.6, cpi 6 % steigend -> REZESSIONSRISIKO, verstaerker_aktiv == 2
def test_inflation_braucht_steigend():         # cpi_jahr 6 % < Vorjahr 7 % -> nicht INFLATION
def test_inflation_1990_10():                  # CPIAUCNS-Werte 1988-10..1990-10 echt, realtime_start synthetisch (15. des Folgemonats) -> INFLATION
def test_kurve_allein_ist_straffung():         # kurve_20 < 0, Rest unauffällig -> STRAFFUNG, nicht REZESSIONSRISIKO
def test_kreditsprung_synthetisch():           # BAA10Y 2.00 -> 2.50 über 63 Werte -> REZESSIONSRISIKO; 2.49 -> nicht
def test_fehlender_wert_unbekannt():           # macro=None -> UNBEKANNT, basisraten == ()
def test_fehlender_wert_aber_vorrang():        # nur sahm 0.7 bekannt -> REZESSIONSRISIKO
def test_veraltet_gilt_als_fehlend():          # letzter CPI-Monat 101 Tage vor at -> cpi_jahr None
def test_schluss_erst_ab_1600():               # at 09:30 ET: iwm_trend ohne heutigen Balken; at 16:00 ET: mit
def test_kontext_klassifiziert_nicht():        # vix 80, iwm_trend -40 % bei sonst NORMAL -> NORMAL
def test_basisraten_nach_zuordnung():          # STRAFFUNG -> ("baer_ohne_rezession",)
def test_bankenkrise_nicht_messbar():          # verstaerker_messbar == 2
```

  Dazu in `test_daily_prices.py`: `test_ensure_refresh_after` (Fetcher wird
  nach Ablauf ein zweites Mal aufgerufen, ohne Argument nicht).

- [ ] **Schritt 2: Tests laufen lassen.** Befehl:
  `.venv\Scripts\python -m pytest tests/test_regime.py tests/test_daily_prices.py -v`.
  Erwartet: FAIL. In `test_regime.py` mit `ModuleNotFoundError`, in
  `test_ensure_refresh_after` mit `TypeError`.
- [ ] **Schritt 3: `compute_regime` umsetzen.** Die Größen aus A.3, die
  Vorrangregeln aus A.4. `gruende` enthält je erfüllter Bedingung einen Satz
  mit Wert und Schwelle, z. B. `"Sahm 0,62 ≥ 0,50"`. Ein Tagesbalken ist
  sichtbar, wenn `datetime.combine(bar.day, 16:00, ET) <= at`.
- [ ] **Schritt 4: Tests laufen lassen.** Erwartet: alle neuen Tests passed.
  Die bisherigen Tests in `test_daily_prices.py` bleiben grün.
- [ ] **Schritt 5: Commit**: „Regime-Klassifikation nach Präregistrierung“.

### Task 4: Aufgabe 4 – Speicherung, CLI und Briefing-Zeile

**Dateien:**
- Ändern: `src/finance_ai/core/storage.py`: `_REGIME_SNAPSHOTS_V13` ans Ende von `MIGRATIONS`
- Neu: `src/finance_ai/regime/check.py`, `src/finance_ai/regime/__main__.py`
- Test: `tests/test_regime_check.py`; Ergänzung in `tests/test_migrations.py`

**Schnittstellen:**
- Nutzt: `compute_regime`, `RegimeSnapshot` (Aufgabe 3); `MacroStore` (Aufgabe 1).
- Liefert:
  - Tabelle `regime_snapshots` mit diesen Spalten:
    - `id INTEGER PRIMARY KEY`
    - `at TEXT NOT NULL`
    - `regime TEXT NOT NULL` mit `CHECK` auf die fünf Werte
    - `gruende TEXT NOT NULL` (JSON)
    - `werte TEXT NOT NULL` (JSON, Decimal als String)
    - `verstaerker_aktiv INTEGER NOT NULL`
    - `verstaerker_messbar INTEGER NOT NULL`
    - `basisraten TEXT NOT NULL` (JSON, nur Klassennamen)
    - `quellen TEXT NOT NULL` (JSON, je vorhandenem Wert Quelle und Datenstand)
    - `plan TEXT NOT NULL` (immer `"2026-12-24-regime-check"`)
    - `historisch INTEGER NOT NULL DEFAULT 0` mit `CHECK` auf 0 und 1. 1 heißt:
      Rückblick von Hand mit `check --at`, keine Beobachtung des Laufs.
    - Index `regime_snapshots_at` auf `(historisch, at)`
  - `save_snapshot(conn, s: RegimeSnapshot, *, historisch: bool = False) -> None`
    Im Lauf (`historisch=False`) entfällt die Zeile, wenn `regime`, `gruende`, `werte`,
    beide Verstärker, `basisraten`, `quellen` und `plan` dem letzten Lauf-Snapshot
    (`at`, `id` absteigend) gleichen und `at` nicht älter ist. Rückblicke immer.
  - `list_snapshots(conn, limit: int = 30, *, historisch: bool | None = False) -> list[RegimeSnapshot]`:
    ohne Angabe nur die Snapshots des Laufs, `True` nur Rückblicke, `None` alle.
  - `briefing_zeile(s: RegimeSnapshot) -> str`
  - `run_check(conn, at: datetime, bars: BarLookup | None, macro: MacroStore | None, *, historisch: bool = False) -> RegimeSnapshot` (berechnen und speichern)
  - CLI: `python -m finance_ai.regime check [--at ISO-ZEIT]`. Ohne
    `FRED_API_KEY` läuft sie mit `macro=None` und meldet das in einer Zeile.
    Mit `--at` speichert sie mit `historisch=True`.

- [ ] **Schritt 1: Fehlschlagende Tests schreiben**

```python
def test_briefing_zeile_straffung():
    assert briefing_zeile(snapshot_straffung) == (
        "Regime: Straffung (Kurve 20 Tage −0,12 pp < 0). Verstärker: 0 von 2 messbaren, "
        "Bankenkrise nicht in Echtzeit messbar. Basisrate Bären ohne Rezession: "
        "Median −26,7 %, Erholung 28 Monate, n = 7, mittel (1871–2026, real mit Dividenden, Monatswerte)."
    )

def test_briefing_zeile_unbekannt():           # nennt die fehlenden Größen, keine Basisrate
def test_speichern_und_laden_gleich():         # save_snapshot -> list_snapshots, Decimal exakt
def test_migration_13_auf_v12_datenbank():       # in test_migrations.py: v12-Datei öffnen -> Tabelle da, Daten erhalten
def test_cli_ohne_schluessel(capsys):          # Ausgabe enthält "ohne FRED_API_KEY", Exit 0
```

- [ ] **Schritt 2: Tests laufen lassen.** Befehl:
  `.venv\Scripts\python -m pytest tests/test_regime_check.py tests/test_migrations.py -v`.
  Erwartet: FAIL.
- [ ] **Schritt 3: Migration, `check.py` und `__main__.py` umsetzen.**
  Zahlen erscheinen im deutschen Format mit Komma und echtem Minuszeichen.
  Die Herkunft hängt an der Messart: `MONAT_RTR` heißt „real mit Dividenden,
  Monatswerte“.
- [ ] **Schritt 4: Tests laufen lassen.** Danach die ganze Suite:
  `.venv\Scripts\python -m pytest`. Erwartet: alles grün.
- [ ] **Schritt 5: Commit**: „Regime-Snapshots speichern (Migration 11), CLI und Briefing-Zeile“.

### Task 5: Aufgabe 5 – Schritt im Lauf

**Dateien:**
- Ändern: `src/finance_ai/betrieb.py` (`run_once`)
- Ändern: Aufrufer von `run_once`, der den Check mit `DailyPriceStore` (`data/regime_prices.sqlite`, `refresh_after=timedelta(hours=12)`) und `MacroStore` (`data/macro.sqlite`, gleiche Frist) baut. Ohne Schlüssel wird `macro=None` übergeben.
- Test: `tests/test_betrieb.py`

**Schnittstellen:**
- Nutzt: `run_check` (Aufgabe 4).
- Liefert: `run_once(..., regime_check: Callable[[sqlite3.Connection, datetime], RegimeSnapshot] | None = None)`.
  Der Schritt läuft **nach** der Entscheidung. Ein Fehler wird als
  `"Regime: {error}"` an `errors` angehängt.

- [ ] **Schritt 1: Fehlschlagende Tests schreiben**

```python
def test_regime_fehler_blockiert_nicht(...):
    def kaputt(conn, at): raise RuntimeError("FRED down")
    result = run_once(..., regime_check=kaputt)
    assert "Regime: FRED down" in result.error
    assert result.orders == run_once_ohne_check.orders   # gleiche Ausgangslage, eigene DB

def test_orders_gleich_mit_und_ohne_check(...):
    # zwei frische DBs, gleiche Signale und Kurse; Orderlisten aus storage.list_orders identisch

def test_fingerabdruck_unveraendert():
    assert "regime" not in json.dumps(code_rules())

def test_snapshot_gespeichert(...):
    # mit einem Check, der ein festes RegimeSnapshot liefert: eine Zeile in regime_snapshots
```

- [ ] **Schritt 2: Tests laufen lassen.** Befehl:
  `.venv\Scripts\python -m pytest tests/test_betrieb.py -v`. Erwartet: FAIL
  mit `TypeError: unexpected keyword argument 'regime_check'`.
- [ ] **Schritt 3: Den Parameter und den Schritt umsetzen.** Er bekommt ein
  eigenes `try/except Exception` nach dem Muster der übrigen Schritte.
- [ ] **Schritt 4: Ganze Suite laufen lassen.** Befehl:
  `.venv\Scripts\python -m pytest`. Erwartet: alles grün.
- [ ] **Schritt 5: Commit**: „Regime-Check als beobachtender Schritt in run_once“.

> **Nachtrag vom 2026-12-25 (Teil B):** Seit `main` den Pilot-Schritt hat
> (`pilot.lauf.nach_dem_lauf`, nach `run_once`), liefe der Check aus
> `run_once` davor und könnte mit hängenden Abrufen bei Yahoo oder FRED das
> Senden der Pilot-Orders über den Börsenschluss schieben. Der Schritt ist
> deshalb aus `run_once` heraus: `betrieb.regime_nach_dem_lauf(conn, run,
> result, regime_check) -> str | None` läuft in `_run` nach dem Pilot, zum
> Zeitpunkt `result.started_at`, und hängt einen Fehler als
> `"Regime: {error}"` an die schon gespeicherte Zeile in `operation_runs`.
> Teil A ist davon nicht berührt: Der Check beobachtet weiter nur.

## Nicht in diesem Plan

- **Phase 1b:** Kontextwerte Echtzeit-CAPE und Kreditlücke. Beide kommen erst
  nach der Klärung der Lizenzen, in einem eigenen Plan.
- **Phase 2:** Code bei Bereich B unter `evaluation/`. Die Regeln stehen in
  A.6. Die Funktion übernimmt `compute_regime` unverändert.
- **Anzeige im Dashboard:** Bereich B. Gelesen wird aus `regime_snapshots`.
- **Tägliche Mail des Piloten:** `briefing_zeile` wird dort eingebunden,
  sobald es die Mail gibt.

Alle Zusammenhänge in diesem Plan sind historische Beschreibungen, keine
individuelle Anlageberatung.
