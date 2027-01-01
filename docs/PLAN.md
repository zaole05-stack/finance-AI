# finance-AI – Umsetzungsplan

Stand: 2026-12-10 · Grundlage: [KONZEPT.md](KONZEPT.md)

## Ziel der ersten Ausbaustufe

Ein **Backtest**, der die Entscheidungsregel aus dem Konzept beantwortet:
Schlägt die Strategie den Small-Cap-ETF nach Kosten? Danach ein **technischer
Test** von mindestens 10 Handelstagen auf dem Paper-Konto von Interactive
Brokers, der die Orders, den Abgleich und die Warnungen prüft.

Echtes Geld und kostenpflichtige Daten-APIs gehören **nicht** zu dieser Stufe.

> **Beschlossen am 25.12.2026:** Der Backtest mit zurückgehaltenem Zeitraum und
> der kurze Test auf dem Paper-Konto ersetzen die 6 Monate Paper Trading
> ([WEG-ZUM-ECHTEN-GELD.md](WEG-ZUM-ECHTEN-GELD.md)). Entschieden hat A, der das
> Projekt vorerst allein führt. Siehe [BEREICH-A.md](BEREICH-A.md), Offen 11
> und 12.

## Technische Entscheidungen (Vorschlag, noch änderbar)

| Thema | Wahl | Grund |
|---|---|---|
| Sprache | Python 3.12 | Die besten Bibliotheken für Daten, LLMs und Finanzen |
| Speicher | SQLite | Eine Datei, kein Server. Reicht für eine Person völlig. |
| Dashboard | Streamlit | Lokal, schnell gebaut, ohne Frontend-Code |
| LLM | Claude über die Anthropic-API | Die einzige unvermeidbare API, Budget noch offen |
| Zeitsteuerung | Windows-Aufgabenplanung, stündlich `betrieb lauf` | Kein Cloud-Dienst nötig. Läuft auch nach Ruhezustand oder Neustart weiter und holt verpasste Läufe nach ([BETRIEB.md](BETRIEB.md)). |

## Freie Datenquellen

| Experte | Quelle | Hinweis |
|---|---|---|
| Insider (USA) | SEC EDGAR, Form 4 | Kostenlos. Die SEC verlangt einen User-Agent mit Kontaktangabe und begrenzt die Abfragerate. |
| Insider (DE) | BaFin-Datenbank für Eigengeschäfte von Führungskräften | Kostenlos, Abruf über die Webseite |
| Nachrichten | GDELT | Kostenlos, offizielle API, alle 15 Minuten aktualisiert |
| Reden, Mitteilungen | whitehouse.gov, Behörden (RSS) | Kostenlos, offiziell |
| Thema → Firma | SEC EDGAR: Branchencode (SIC) und 10-K | Kostenlos |
| Fonds | SEC EDGAR, 13F | Kostenlos, bis zu 45 Tage verzögert |
| Politiker | Offenlegungsseiten von US-Repräsentantenhaus und Senat | Kostenlos, teils als PDF, bis zu 45 Tage verzögert |
| Social Media | – | **Offen.** Ohne API ist kein sauberer Zugang möglich, Scraping verstößt meist gegen die Nutzungsbedingungen. |
| Kurse | Yahoo Finance (`yfinance`), Stunden- und Tageskurse | Kostenlos, aber inoffiziell. Für den Papiertest vertretbar. Für den Backtest fehlen viele delistete Aktien, siehe [Datencheck-Befunde](plans/2026-11-28-datencheck-befunde.md), Abschnitt 1. |

## Projektstruktur

```text
finance-AI/
├── docs/                 Konzept, Plan, Bereiche, Betrieb, Theorie
│   └── plans/            Pläne und Befunde einzelner Vorhaben
├── config/               Einstellungen (Beobachtungslisten, Kosten, Regeln)
├── scripts/              PowerShell für die Windows-Aufgabenplanung (Latenz-Messung)
├── src/finance_ai/
│   ├── betrieb.py        Einstiegspunkt: Testlauf anlegen, stündlicher Lauf, Protokoll, Backup
│   ├── core/             Datentypen, SQLite mit Migrationen, Testlauf, Backup,
│   │                     Bug-Fix-Protokoll, Insider-Historie
│   ├── data/             Abruf der freien Quellen (EDGAR, Form 4, Quartalsdatensätze, Firmendaten)
│   ├── experts/          Ein Modul pro Experte
│   │   ├── insider.py
│   │   ├── funds.py
│   │   ├── politics.py
│   │   └── social.py
│   ├── decision/         Entscheidungs-Agent, Lauf über alle Portfolios, Regeln im Code
│   ├── paper_trading/    Papier-Depot, Ausführung (sofort und verzögert), Kosten, Kurse
│   ├── evaluation/       Schatten-Bewertung, Vergleich mit ETF, Datencheck, Backtest
│   ├── dashboard/        Streamlit-Oberfläche
│   └── latency/          Latenz-Messung (Stufe 0 des Day-Trading-Modus)
└── tests/
```

## Meilensteine

Jeder Meilenstein ist erst fertig, wenn sein Prüfkriterium erfüllt ist.

### M0 – Fundament

- [x] Python-Projekt, Abhängigkeiten, SQLite-Schema
- [x] Datentypen `Signal` (immer mit Quellenlink), `Order`, `Position`
- **Prüfung:** Tests für die Datentypen laufen grün.

### M1 – Paper-Trading-Engine

- [x] Papier-Depot mit Startkapital
- [x] Ausführung jeder Order zweimal: sofort und mit 1 Stunde Verzögerung
- [x] Simulierte Gebühren, Steuern und Slippage
- [x] ETF-Vergleich über denselben Zeitraum
- [x] Echte Kursquelle: Stundenkurse von Yahoo Finance, zwischengespeichert in SQLite (`CachedPriceSource`)
- **Prüfung:** Ein Test mit festen historischen Kursen ergibt die von Hand
  berechnete Rendite.

### M2 – Insider-Experte (erster Experte)

- [x] Form-4-Meldungen von EDGAR abrufen und nur **Käufe** herausfiltern
  (Tagesindex, Code P, nur Officers/Directors, ohne 10b5-1-Pläne, ab 25.000 USD)
- [x] Daraus Signale mit Quellenlink erzeugen (ein Signal je Meldung)
- [x] **Prüfung:** Für einen bekannten vergangenen Insider-Kauf entsteht das
  richtige Signal (Aldeyra Therapeutics, CEO, 24.11.2026, Test mit der
  echten Meldung).

Der Insider-Experte kommt zuerst, weil seine Quelle die am besten belegte und
kostenlos ist.

Damals offen, Stand heute:
- [x] Atom-Feed der SEC statt Tagesindex: Signale nach Minuten statt nach
  einem Tag (PR #12). Der Tagesindex bleibt für Lücken über einen Tag.
- [x] Routinemäßige Käufer erkennen (Cohen, Malloy & Pomorski 2012). Regel,
  Tabelle und Tag-Filter wirken im Lauf, sobald die Historie geladen ist
  ([BEREICH-A.md](BEREICH-A.md), Stand der Umsetzung).
- [x] Filter auf kleine Firmen nach Börsenwert: in M3 umgesetzt (bis 2 Mrd. USD).

### M3 – Entscheidungs-Agent und Schatten-Bewertung

- [x] Der Entscheidungs-Agent erzeugt aus den Signalen Orders für das
      Haupt-Portfolio, mit begründetem Briefing (vorerst feste Regeln ohne LLM)
- [x] Jedes Expertensignal wird zusätzlich einzeln im Schatten bewertet
- [x] Vorfilter: keine Fonds, BDCs, REITs, SPACs; Börsenwert bis 2 Mrd. USD;
      oberste Führung (CEO, CFO …) mit höherem Rang. Den Vorrang deckt keine
      Studie, er ist seit dem 01.01.2027 gestrichen
      ([BEREICH-A.md](BEREICH-A.md), Beschluss 11).
- [x] Auswertung je Portfolio gegen den ETF mit Urteil nach den Konzept-Regeln
- [x] **Prüfung:** Für jede Order lässt sich nachvollziehen, welche Signale dazu
  geführt haben. Auch jedes abgelehnte Signal ist mit Grund gespeichert.

Standardwerte (in `DecisionRules`, entschieden am 01.01.2027, siehe
[Nachtschicht](plans/2027-01-01-nachtschicht.md)): 15 Plätze zu gleichen Teilen
des aktuellen Depotwerts, Startkapital 15.000 USD, Haltedauer 30 Tage, Signale
höchstens 3 Tage alt. Für das Urteil zählt die Ausführung mit 1 Stunde Verzögerung.
Ein LLM kann später die übrig gebliebenen Kandidaten zusätzlich prüfen,
sobald das Budget feststeht.

### M4 – Dashboard

- [x] Briefings und Begründungen der Orders
- [x] Kennzahlen: Haupt-Portfolio und jeder Experte gegen den ETF, sofort und
      verzögert
- [x] Warnung, sobald eine Abbruchregel greift
- [x] Einstellungen im Dashboard änderbar (ETF, Teststart, Regeln, Kosten),
      gespeichert in der Datenbank
- **Prüfung:** Alle Zahlen im Dashboard stimmen mit der Auswertung überein.
  Erfüllt: Das Dashboard rechnet nicht selbst, es zeigt das Ergebnis von
  `evaluate` (Test `test_overview_numbers_equal_evaluation`).
- Nebenbei behoben: Die Auswertung nutzt nur Kurse bis zum Stichtag. Orders
  ohne Kurs (direkt nach der Entscheidung, nachts, am Wochenende) gelten als
  offen statt abgelehnt. Vorher brach die Auswertung dann ab oder nahm spätere
  Kurse.
- Erledigt: Die gespeicherten Regeln wirken jetzt. `betrieb testlauf-anlegen`
  friert sie zusammen mit den Regeln im Code ein, `betrieb lauf` entscheidet
  damit. Scan und Entscheidung starten bewusst nicht aus dem Dashboard, sondern
  aus der Aufgabenplanung ([BETRIEB.md](BETRIEB.md)).
- Erledigt: Der Tab „Testläufe“ zeigt Testläufe, deren eingefrorene Regeln und
  die Auswertung damit. Offen: Die Übersicht rechnet weiter mit den aktuellen
  Einstellungen ([BEREICH-A.md](BEREICH-A.md), Offen 7).

### Backtest des Insider-Experten (Bereich B)

Prüft, ob das eingefrorene Regelwerk den Small-Cap-ETF in der Vergangenheit
nach Kosten geschlagen hätte: [Plan](plans/2026-11-26-insider-backtest.md).

- [x] Datencheck (Schritt 4b): bestanden nach der festgelegten Schwelle. Die
      eigentliche Lücke sind Aktien, die Yahoo nicht mehr führt
      ([Befunde](plans/2026-11-28-datencheck-befunde.md), Abschnitt 1).
- [x] Signale, Messung, Lauf, Bericht und Dashboard-Tab (Schritte 5–9, PR #27)
- [ ] Voller Lauf, sobald das Regelwerk feststeht. Vorher zu entscheiden:
      Kursquelle (Befunde, Abschnitt 1) und Umgang mit Insidern ohne
      Historie (Befunde, Abschnitt 3).

### M5 – Weitere Experten

- [ ] Nachrichten-Experte: Firmen (GDELT, whitehouse.gov), zuerst
- [ ] Nachrichten-Experte: Themen (Zuordnung nur über die SEC-Firmenliste)
- [ ] Fonds-Experte (13F), zurückgestellt
- [ ] Politik-Experte (Kongress-Offenlegungen)
- [ ] Social-Media-Experte, erst wenn der Datenzugang geklärt ist
- **Prüfung:** wie bei M2, für jeden Experten.

### M6 – Testlauf

- [x] Dauerbetrieb technisch bereit: Testlauf mit eingefrorenen Regeln,
      stündlicher Lauf, Protokoll, Bug-Fixes, Backup ([BETRIEB.md](BETRIEB.md))
- [x] Routine-Filter wirksam im Lauf (Historie laden: [BETRIEB.md](BETRIEB.md))
- [ ] Vor dem Start: OneDrive-Backup einmal zurückspielen, offene Punkte aus [BEREICH-A.md](BEREICH-A.md) klären
- [x] Technischer Test auf dem Paper-Konto vorbereitet, gegen einen
      Schein-Broker geprüft ([PILOT.md](PILOT.md))
- [x] Broker gewählt (Interactive Brokers), Adapter gebaut, noch nicht am echten Gateway
      gelaufen ([BROKER.md](BROKER.md))
- [ ] Technischen Test bestehen
- [ ] Backtest nach der Entscheidungsregel aus dem Konzept auswerten

## Zusammenarbeit

Vier Personen, vier Bereiche. Jeder Experte liefert nur `Signal`-Objekte und
kennt den Rest des Systems nicht. `Signal` ist damit der Vertrag zwischen den
Bereichen. Wer wofür zuständig ist, steht auch in `.github/CODEOWNERS`.

| Bereich | Person | Gehört dazu | Startaufgabe |
|---|---|---|---|
| **A – Betrieb, Datenmodell (M6)** | @zaole05-stack | `core/`, `decision/`, `config/`, Einstiegspunkt (CLI, Scheduler) | ~~Ein Befehl für Scan → Entscheidung mit gespeicherten Regeln → Kursabruf~~ erledigt (`betrieb lauf`). ~~Nachlauf über 3–6 Monate EDGAR~~ entfällt: Die Signale pro Woche zeigt der Datencheck von B. Weiter: [BEREICH-A.md](BEREICH-A.md), Nächste Schritte. |
| **B – Insider, Auswertung, Dashboard** | @Jumikage | `experts/insider.py`, `data/sec_edgar.py`, `data/form4.py`, `evaluation/`, `dashboard/` | ~~Atom-Feed der SEC statt Tagesindex~~ erledigt (#12). Signale pro Woche im Dashboard. Filter anhand des Nachlaufs von A prüfen (jetzt: anhand des eigenen Datenchecks). |
| **C – Neue Experten (M5)** | @elouanhsg | `experts/news_company.py`, `experts/news_theme.py`, `data/gdelt.py`, `data/whitehouse.py`, `data/sec_companies.py`, `experts/funds.py`, `experts/politics.py`, `data/sec_13f.py`, `data/congress.py` | Nachrichten-Experte für Firmen (GDELT, whitehouse.gov), zuerst nur gegen Fixtures. Danach der Themen-Agent, dann 13F. Politik-Experte erst, wenn die Signalmenge aus A es rechtfertigt. Siehe KONZEPT.md, Abschnitt Nachrichten-Experten. |
| **D – Währungshandel** | @flooo13 | `experts/fx.py`, `data/fx_*.py` | Konzept für einen Devisen-Experten mit eigenem Vergleichsmaßstab, getrennt vom Aktien-Testlauf. Zuerst klären: welche Paare, welche freie Kursquelle, welcher Maßstab, welche Kosten (Spread). Code erst danach. |

Social Media bekommt niemand, bis der Datenzugang geklärt ist (siehe Konzept).

Währungshandel (D) läuft getrennt vom Aktien-Testlauf. Das Haupt-Portfolio,
`decide()` und der Small-Cap-ETF als Maßstab gelten nur für Aktien. Braucht D
Änderungen an `core/` oder `decision/` (etwa Devisenpaare in `Signal`), gilt
Regel 1: Meldung an A.

Day Trading ist ein eigener Gewinnbereich, kein Experte des Haupt-Portfolios.
Es bekommt ein eigenes Portfolio, eine eigene Bewertung und ein eigenes Budget
und darf den langfristigen Modus nicht gefährden. Zuständig ist vorerst A, der
Code liegt in `latency/`. Ob es weitergeht, entscheidet das Urteil von Stufe 0
(Latenz-Messung, etwa Anfang Januar 2027). Stufe N (Nachrichten und Social
Media) ist zurückgestellt, mit einer Studiensuche jedes Quartal. Eine eigene
Struktur und eine eigene Person kommen frühestens nach WEITER. Stufen, Hürden und Beschlüsse:
[WEG-ZUM-ECHTEN-GELD.md](WEG-ZUM-ECHTEN-GELD.md), Abschnitt 8.

Zwischenstand von A (Beschlüsse und offene Fragen zu Testlauf, Datenmodell und
Betrieb): [BEREICH-A.md](BEREICH-A.md).

### Regeln

1. **`core/` ändert nur A**, vor allem `models.py` und `storage.py`. Wer eine
   Schema-Änderung braucht, meldet sie als Issue oder schickt einen kleinen
   eigenen PR, den A prüft.
2. **Ein neuer Experte berührt nur seine eigenen Dateien:**
   `experts/<name>.py`, `data/<quelle>.py`, `tests/test_<name>.py`,
   `tests/fixtures/<quelle>/`. Das Einhängen in den Lauf übernimmt A.
3. **Ein Branch und ein PR pro Feature**, Review durch eine zweite Person.
   Kein direkter Push auf `main` außer für Absprachen wie diese.
4. **Prüfung für jeden Experten wie bei M2:** Eine echte vergangene Meldung als
   Fixture ergibt genau das erwartete Signal. Tests mit Internetzugriff bekommen
   `@pytest.mark.network`.
5. **Offene Punkte aus dem Konzept** (ETF, Standardwerte, LLM-Budget)
   entscheiden wir gemeinsam und halten sie in `KONZEPT.md` fest, nicht still im
   Code.

### Reihenfolge

Zuerst laufen A und B, C baut parallel gegen Fixtures. Sobald die Zahl der
Signale pro Woche vorliegt, entscheiden wir gemeinsam, ob M5 voll weiterläuft
oder ob zuerst der Insider-Filter angepasst wird. Bei nur etwa 20 Trades in
6 Monaten je Portfolio ist sonst kein Experte belastbar messbar.

Stand 2026-12-10: Die Zahl liegt vor, aus dem Datencheck von B statt aus einem
Nachlauf. Es gibt etwa 80 Insider-Signale pro Woche im Zielsegment, vor Routine-Filter
und Kursprüfung ([BEREICH-A.md](BEREICH-A.md), Offen 4). Zu wenige Signale sind
also nicht das Problem. Der Engpass sind die Plätze, und die Reihenfolge in
`decide()` bestimmt, welche Signale gekauft werden. Die Entscheidung über M5
steht noch aus.

## Risiken

- **Zu wenige Insider-Käufe bei kleinen Werten:** Dann gibt es zu wenige Trades
  für eine aussagekräftige Messung. Deshalb ab M2 die Anzahl der Signale pro
  Woche beobachten. *Stand:* Nach dem Datencheck nicht der Fall (etwa 80 pro
  Woche). Zu wenige Trades drohen trotzdem, aber wegen der Zahl der Plätze und
  der Haltedauer, nicht wegen der Signale.
- **Kursdaten ohne delistete Aktien:** Yahoo führt viele verschwundene Firmen
  nicht mehr. Ein Backtest damit gilt nur für Firmen, die es heute noch gibt.
- **LLM-Kosten laufen davon.** Deshalb ab M3 die Kosten pro Tag protokollieren.
- **Inoffizielle Kursquellen fallen aus.** Deshalb den Kursabruf hinter einer
  Schnittstelle kapseln, damit die Quelle austauschbar bleibt.
