# Entscheidungsvorlage bis zum Piloten

Stand: 2026-12-16, E2 und E12 geändert am 25.12. · von A (@zaole05-stack) · an B (@Jumikage), C (@elouanhsg), D (@flooo13)

**Pilot** heißt hier: der kurze Test auf dem Paper-Konto des Brokers aus
[WEG-ZUM-ECHTEN-GELD.md](../WEG-ZUM-ECHTEN-GELD.md), Abschnitt 3. Dort gibt das
System zum ersten Mal selbst Orders auf.

**Nachtrag vom 25.12.2026:** A führt das Projekt vorerst allein und hat E1 und
E2 entschieden, beide wie vorgeschlagen. E3 bis E13 waren da noch offen. Der Text
unten ist der Stand vor dieser Entscheidung.

**Nachtrag vom 01.01.2027:** E3 bis E13 sind im Auftrag von A entschieden, alle wie
vorgeschlagen. Nur E10 hatte keinen Vorschlag: Es gibt keine Volumengrenze, dafür muss der
Backtest auch mit doppelter Slippage bestehen. E12 bleibt eine offene Aufgabe für B. Belege:
[Nachtschicht](2027-01-01-nachtschicht.md).

## Warum diese Vorlage

Seit dem 29.11. kommen alle Commits von A. Im Dezember gab es keinen Review und
einen einzigen Kommentar in einem PR, ebenfalls von A. Am Code liegt es nicht, dass der Pilot
noch nicht starten kann. Es fehlen Entscheidungen, und es fehlen Reviews: Regel 3
verlangt eine zweite Person. Am 18.12. warteten deshalb 11 PRs. Bis zum 25.12.
hat A sie und alle späteren ohne Review gemergt (E12).

Alle offenen Fragen stehen hier an einer Stelle. Zu jeder gibt es einen Vorschlag
und eine Frist. Die Quellen sind verlinkt, damit niemand suchen muss.

## So antwortet ihr

- Kommentar in den PR zu dieser Datei, je Punkt eine Zeile:
  `E3: OK` oder `E3: dagegen, weil … Gegenvorschlag: …`.
- **Schweigen zählt diesmal nicht als Zustimmung.** Bei Offen 11 ist die
  Einwandfrist ohne Kommentar abgelaufen. Seitdem ist unklar, ob der Beschluss
  gilt. Jeder Punkt braucht deshalb ein ausdrückliches OK der Personen in der
  Spalte „Wer“.
- Strittige Punkte klären wir in einem kurzen Gespräch. Vorschlag: Woche ab
  dem 11.01.2027.
- Was beschlossen ist, trägt A danach in [BEREICH-A.md](../BEREICH-A.md) und
  [KONZEPT.md](../KONZEPT.md) ein (Regel 5).

## Übersicht

| Nr | Frage | Vorschlag A | Wer | Frist |
|---|---|---|---|---|
| **E1** | Papiertest über 6 Monate oder Backtest mit Test auf dem Paper-Konto? | Backtest und Paper-Konto, wie in WEG beschrieben | alle | **beschlossen 25.12.** |
| **E2** | Welcher Broker? | Interactive Brokers (geändert am 25.12.) | alle | **beschlossen 25.12.** |
| **E3** | Routine-Regel: nur Insider mit dreijähriger Historie oder nur Routinekäufer ausschließen? | wie in der Studie: nur Insider mit Historie, opportunistische behalten | B | **entschieden 01.01.** |
| **E4** | Haltedauer | 30 Tage statt 91 | B, alle | **entschieden 01.01.** |
| **E5** | Plätze und Startkapital im Backtest | 15 Plätze, 15.000 USD | B | **entschieden 01.01.** |
| **E6** | Reihenfolge der Kandidaten | Vorrang der Führung (0,6) streichen, sonst bleibt alles | B | **entschieden 01.01.** |
| **E7** | „Kein freier Platz“: endgültig oder 3 Tage offen? | 3 Tage offen, wie im Backtest | B | **entschieden 01.01.** |
| **E8** | Quelle für den Börsenwert | SEC-Rechnung wie im Backtest, unbekannt heißt ablehnen | B | **entschieden 01.01.** |
| **E9** | Fenster-Regel im Backtest-Urteil | `vor-etf` | B | **entschieden 01.01.** |
| **E10** | Abrechnung wenig gehandelter Werte im Backtest | B macht einen Vorschlag mit Quelle | B | **entschieden 01.01.** |
| **E11** | Vergleichs-ETF | IWM | alle | **entschieden 01.01.** |
| **E12** | PRs, die ohne Review gemergt sind | B prüft die PRs mit Dateien von B nach (#44, #49, #51, #53, #55, #68, #72) und #45, bestätigt Entscheidung 6 aus #54 | B | **entschieden 01.01.** |
| **E13** | Auswertung der Beobachtungs-Portfolios und Testläufe im Dashboard | bis nach dem Piloten verschieben | B | **entschieden 01.01.** |

Die Punkte E3 bis E11 gehören zum Regelwerk. Es wird eingefroren, bevor der
Backtest läuft, und gilt danach unverändert im Betrieb. Wer eine Regel erst
festlegt, nachdem er Ergebnisse gesehen hat, misst den Zufall mit (WEG,
Abschnitt 2).

## Block 1: entscheidet über alles Weitere (Frist 08.01.2027)

### E1 – Offen 11 bestätigen

**Beschlossen am 25.12.2026 von A:** bestätigt.

**Frage:** Gilt [WEG-ZUM-ECHTEN-GELD.md](../WEG-ZUM-ECHTEN-GELD.md)? Dann gibt
es keinen Papiertest über 6 Monate. An seine Stelle treten der Backtest mit
zurückgehaltenem Zeitraum (2011-07 bis 2022-12 prüfen, 2023–2026 genau einmal
auswerten) und ein Test von mindestens 10 Handelstagen auf dem Paper-Konto.

**Vorschlag:** bestätigen. Bei etwa 20 Trades in 6 Monaten ist ein Urteil kaum
belastbar ([BEREICH-A.md](../BEREICH-A.md), Offen 1). Der Backtest umfasst mehr
als zehn Jahre.

**Folgen:**
- Offen 3 (mehrere Testläufe) fällt weg.
- Der stündliche Dauerbetrieb bleibt als technische Grundlage. Der Pilot fährt
  denselben Lauf, nur mit dem Broker anstelle der Papier-Engine.
- A passt KONZEPT.md und PLAN.md an.

### E2 – Broker

**Beschlossen am 25.12.2026 von A:** Interactive Brokers.

**Geändert am 25.12.:** Bisher stand hier Trading 212, falls drei Prüfungen
bestehen. Ein vierter Punkt kam dazu: Unser Order-Journal braucht eine eigene
Kennung je Order. Geht die Antwort des Brokers verloren, fragt es den Stand
über diese Kennung ab, statt die Order noch einmal zu senden.

**Stand:** Alpaca fällt weg (WEG, Abschnitt 7). Die Tabelle beruht auf den
Dokus der Anbieter vom 25.12. An einem Konto ist nichts getestet.

| | Trading 212 | Interactive Brokers (TWS API) |
|---|---|---|
| Eigene Kennung mitgeben | nein, nur [Ticker, Stückzahl und Handelszeit-Option][t212-order] | ja, [`orderRef`][ib-exec] |
| Kennung wiederfinden | nein, [der Verlauf][t212-verlauf] zeigt nur die ID von Trading 212 | ja, bei offenen und erledigten Orders und bei Ausführungen |
| Order doppelt gesendet | kann laut Doku doppelt ausgeführt werden | `orderRef` verhindert das nicht, davor schützt unser Journal |
| Limit-Orders im echten Handel | [ja][t212-hilfe] | ja |
| Paper-Konto | eigene Demo-Umgebung | nur mit [eröffnetem und eingezahltem echten Konto][ib-konto] (Typ „IBKR Pro“) |
| Anmeldung | API-Schlüssel | TWS oder IB Gateway muss laufen, [etwa einmal pro Woche][ib-login] Anmeldung mit zweitem Faktor |
| Steuer | wird laut Vergleichsportalen abgeführt, offiziell nicht bestätigt | selbst erklären |

**Vorschlag:** Interactive Brokers. Das Journal kann dort bleiben, wie es ist.
Bei Trading 212 müssten wir eine Order ohne Antwort über Ticker, Richtung,
Stückzahl und Uhrzeit suchen. Das ist nur eine Vermutung, und ein Irrtum kann
einen doppelten Kauf bedeuten. Der Pilot soll bei dem Broker laufen, bei dem
später das echte Geld liegt, weil er genau diese Anbindung prüft.

**Was das kostet:**
- Vor dem Piloten muss ein echtes Konto eröffnet und eingezahlt sein. Das
  macht der Kontoinhaber selbst.
- Der PC muss laufen, dazu kommen die wöchentliche Anmeldung und die eigene
  Steuererklärung.
- Erledigte Orders und Ausführungen liefert die API standardmäßig nur
  [vom laufenden Tag][ib-orders]. Steht der PC über Mitternacht still, könnte
  das Journal eine ausgeführte Order für verloren halten. Der Adapter muss
  diesen Fall abfangen.

**Wer trotzdem Trading 212 will:** Dann wird das Journal umgebaut. Offen ist
außerdem, ob die API bei deutschen Konten freigeschaltet ist und ob unsere
Signale dort handelbar sind. API-Orders laufen
[nur in der Hauptwährung des Kontos][t212-api]. Ist das Euro, muss der Pilot
umrechnen, was er heute nicht kann.

Ursprünglich sollten alle entscheiden, weil die Wahl echtes Geld betrifft.

[t212-order]: https://docs.trading212.com/api/orders/placemarketorder.md
[t212-verlauf]: https://docs.trading212.com/api/historical-events/orders_1.md
[t212-hilfe]: https://helpcentre.trading212.com/hc/en-us/articles/14584770928157-Trading-212-API-key
[t212-api]: https://docs.trading212.com/api.md
[ib-exec]: https://interactivebrokers.github.io/tws-api/classIBApi_1_1Execution.html
[ib-konto]: https://www.interactivebrokers.com/campus/ibkr-api-page/webapi-doc/
[ib-login]: https://www.interactivebrokers.com/campus/ibkr-quant-news/keeping-an-ibkr-api-system-running-unattended/
[ib-orders]: https://www.interactivebrokers.com/campus/ibkr-quant-news/order-states-and-partial-fills-on-the-ibkr-api-keeping-your-systems-view-of-each-order-in-step-with-the-account/

## Block 2: Regelwerk vor dem Einfrieren (Frist 15.01.2027)

### E3 – Routine-Regel und Insider ohne Historie

**Gemessen** ([Nachlauf](2026-12-11-nachlauf-signalmenge.md), April bis
September 2026): Von 1.369 Signalen im Segment sind

| Einstufung | Signale |
|---|---|
| Routine | 59 |
| opportunistisch | 123 (knapp 5 pro Woche) |
| nicht einstufbar | 1.187 (87 %) |

Nicht einstufbar heißt: Der Insider hat keine dreijährige Historie.

**Studie:** Cohen, Malloy & Pomorski (2012) stufen nur Insider mit
dreijähriger Historie ein. Opportunistische Käufe bringen im Folgemonat
90 Basispunkte mehr als Insider-Trades insgesamt (t = 4,64), Routinekäufe 14
(t = 0,81). Über Insider ohne Historie sagt die Studie nichts
([Datencheck-Befunde, Abschnitt 3](2026-11-28-datencheck-befunde.md)).

**Wege:**
- **a) wie in der Studie:** nur Insider mit Historie, davon nur die
  opportunistischen. Bleiben knapp 5 Signale pro Woche.
- **b) nur Routinekäufer ausschließen:** Das nimmt 4 % weg. Das
  Haupt-Portfolio kauft dann fast alles, auch die 87 %, für die es keinen
  Beleg gibt.

**Vorschlag: a.** Nur für diese Auswahl gibt es einen Studienbeleg. Mit
Weg b würde der Backtest überwiegend eine Strategie prüfen, die keine Studie
stützt. Der Preis von a: Der Backtest hat weniger Trades, und die Messung wird
ungenauer.

### E4 – Haltedauer

**Stand:** Der Code hält 91 Tage. Keine geprüfte Studie belegt das. Cohen et al.
messen einen Monat. Der Renditezeitraum bei Lakonishok & Lee (2001) ist nicht
gegen den Volltext geprüft (BEREICH-A.md, Offen 1).

**Vorschlag:** 30 Tage, wie in der Studie. Wer 91 Tage behalten will, bringt
bis zur Frist eine Quelle dafür.

### E5 – Plätze und Startkapital

**Rechnung:** Mit Weg a aus E3 bleiben knapp 5 Signale pro Woche. Mit E8
fällt etwa ein Fünftel weg, es bleiben knapp 4. Bei 30 Tagen Haltedauer
(rund 4,3 Wochen) wären im Mittel etwa 16 Positionen gleichzeitig offen.

Beide Richtungen kosten etwas:
- **Zu viele Plätze:** Leere Plätze bleiben Bargeld. Bargeld verdient nichts
  und zählt im Vergleich mit dem ETF gegen das Portfolio.
- **Zu wenige Plätze:** Signale werden abgelehnt, und die Reihenfolge (E6)
  entscheidet, welche gekauft werden.

**Vorschlag:** 15 Plätze, knapp unter dem Mittel. Startkapital 15.000 USD im
Backtest: Dann kostet die feste Gebühr von 1 USD je Order 0,1 % bei 1.000 USD
pro Position, wie in Offen 2 gefordert. Die Höhe der echten Einzahlung ist
davon getrennt (Block 4).

**Gilt nur mit E3 = a.** Mit Weg b sind es rund 50 Signale pro Woche. Dann sind
die Plätze immer voll, und E6 sowie der gestaffelte Einstieg aus der
[Lückenanalyse](https://github.com/zaole05-stack/finance-AI/pull/45)
(Befund 2) werden wichtig.

### E6 – Reihenfolge der Kandidaten

**Stand:** `decide()` sortiert nach `confidence`, dann nach der Zahl der
Signale je Aktie, dann nach dem frühesten Signal. Die Führung bekommt 0,6
statt 0,5 und damit Vorrang. Diesen Vorrang deckt keine Studie (Beschluss 11).

**Vorschlag:** Vorrang der Führung streichen, die übrige Reihenfolge behalten.
Mit E5 entscheidet sie nur, wenn mehr Signale kommen als im Mittel.

### E7 – „Kein freier Platz“

**Stand** (Lückenanalyse, Befund 7a): Im Betrieb ist jede Ablehnung endgültig.
Der Backtest legt dagegen jeden Tag alle Signale der letzten 3 Tage neu vor.
Damit messen beide nicht dieselbe Auswahl.

**Vorschlag:** Der Betrieb lässt „kein freier Platz“ offen, bis das Signal
älter als 3 Tage ist. Der Backtest ist die Messung, also muss der Betrieb ihm
folgen. Den Code ändert A in `core/` und `decision/`.

### E8 – Börsenwert

**Stand** (Lückenanalyse, Befund 7): Im Betrieb kommt der Börsenwert von Yahoo,
im Backtest aus der Aktienzahl der SEC. Bei 21 % der Signale (536 von 2.580)
kann der Backtest ihn nicht berechnen.

**Vorschlag:** Beide nutzen die Rechnung des Backtests. Ist der Börsenwert
unbekannt, wird das Signal in beiden abgelehnt. Das kostet etwa ein Fünftel
der Signale, wenn der Anteil bei den opportunistischen Signalen ähnlich ist.
Das ist nicht gemessen. Dafür messen Backtest und Betrieb dieselbe Strategie.

### E9 – Fenster-Regel

**Stand** ([Backtest-Plan](2026-11-26-insider-backtest.md)): „Bestanden“
verlangt im Mittel mindestens 5 Prozentpunkte Vorsprung je 6-Monats-Fenster,
und das in mindestens 60 % der Fenster. Der zweite Teil ist doppeldeutig.
Gemeint sein können 60 % der Fenster vor dem ETF (`vor-etf`) oder 60 % mit
mindestens 5 Prozentpunkten (`5pp`).

**Vorschlag:** `vor-etf`. Die Höhe des Vorsprungs prüft schon der Mittelwert.
Der Anteil der Fenster soll prüfen, ob der Vorsprung regelmäßig auftritt.
`5pp` würde die Höhe ein zweites Mal verlangen.

**Wichtig:** Die Regel muss vor dem Lauf feststehen. Beide Lesarten zu
rechnen und dann eine zu wählen, wäre Data Snooping.

### E10 – Wenig gehandelte Werte

**Frage** (WEG, „Noch offen“): Wie rechnet der Backtest Käufe in kleinen,
wenig gehandelten Werten ab? Im echten Handel kann eine Order dort weit vom
letzten Kurs ausgeführt werden.

**Vorschlag:** B schlägt bis zur Frist eine Regel mit Quelle vor, etwa eine
Untergrenze für das Handelsvolumen oder einen Aufschlag auf die Slippage. Die
Regel gilt dann in Backtest und Betrieb gleich.

### E11 – Vergleichs-ETF

**Vorschlag:** IWM (iShares Russell 2000). Er ist im Code voreingestellt
(`core/settings.py`), und die Messungen der Lückenanalyse nutzen ihn bereits.

## Block 3: Reviews und Zuständigkeiten (Frist 15.01.2027)

### E12 – Reviews

**Geändert am 25.12.:** Bisher stand hier eine Liste offener PRs mit einer
Reihenfolge zum Mergen. Diese PRs sind inzwischen gemergt.

**Stand 25.12.:** Von #39 bis #75 sind 33 PRs gemergt, keiner davon mit Review.
Regel 3 verlangt eine zweite Person. A führt das Projekt vorerst allein
(Nachtrag oben) und hat ohne sie gemergt. Offen sind nur noch #45
(Lückenanalyse) und diese Vorlage (#60). #43 steckt in #47, #46 ist durch #54
überholt, beide sind geschlossen.

**Frage:** Prüft B die gemergten PRs nachträglich, oder nimmt das Team die
Merges so hin?

**Vorschlag:** B prüft nachträglich die PRs, die laut CODEOWNERS Dateien von B
ändern, in dieser Reihenfolge:

1. Entscheidung 6 aus #54 bestätigen: Bei Lücken in der Historie wartet der
   Scan. Damit ist auch Offen 10 entschieden („wer stuft ein“): der Lauf, nicht
   der Experte.
2. #49, #51, #53 und #55: CIK der meldenden Person, Einstufung als Routine oder
   opportunistisch, Historie im Scan, Lücke vor dem Feed. Sie ändern
   `data/form4.py`, `experts/insider.py` und `data/sec_edgar.py`.
3. #44 und #72: Beide ändern `daily_prices.py`, das A und B gemeinsam gehört.
4. #68: Grenzfall-Tests, darunter `tests/test_backtest_daten_grenzfaelle.py`.
5. #45: Lückenanalyse, noch nicht gemergt.

Findet B einen Fehler, behebt A ihn in einem neuen PR. Die übrigen gemergten
PRs ändern nur Dateien von A. Für sie schlägt A kein nachträgliches Review vor.

### E13 – Auswertung und Dashboard

Offen 7 (Testläufe im Dashboard) und Offen 10 (Beobachtungs-Portfolios in der
Auswertung) dienen dem Papiertest über 6 Monate. Gilt E1, prüft der Pilot nur
die Technik.

**Vorschlag:** beide bis nach dem Piloten verschieben.

## Block 4: nicht vor dem Piloten

Diese Punkte bleiben offen, blockieren den Piloten aber nicht:

- Vor dem ersten echten Euro: Höhe der Einzahlung, Obergrenze pro Position,
  Notgroschen, Verlustgrenze relativ zum ETF (KONZEPT, „Offen“).
  Ausnahme bei Interactive Brokers: Die erste Einzahlung für das Paper-Konto
  ist schon vor dem Piloten nötig (E2).
- LLM-Budget (C): Der Pilot handelt nur Insider-Signale.
- Devisen-Experte (D): läuft getrennt vom Aktien-Testlauf.
- Day Trading: Das Urteil der Latenz-Messung (Stufe 0) kommt etwa Anfang
  Januar. Die nächste Studiensuche für Stufe N ist im März 2027.

## Zeitplan, wenn die Fristen halten

Das ist eine Schätzung von A, keine Zusage. Jede Woche Verzug bei den
Entscheidungen verschiebt alles um eine Woche.

| Bis | Was | Wer |
|---|---|---|
| erledigt am 25.12.2026 | E1 und E2 entschieden | A |
| 15.01.2027 | Regelwerk (E3 bis E11) entschieden und eingefroren | B, alle |
| Anfang Februar | Backtest: Prüfabschnitt, danach einmal der zurückgehaltene Zeitraum | B |
| Anfang Februar | Anbindung an den Broker, parallel: Orders, Abgleich der Bestände, Abschalten bei −25 %, Notfall-Verkauf, tägliche Mail | A |
| frühestens Anfang bis Mitte März | Pilot: mindestens 10 Handelstage, je 5 Käufe und Verkäufe | A |

Der Pilot startet nur, wenn der Backtest „bestanden“ ergibt. Bei „knapp“ oder
„durchgefallen“ wird weiterentwickelt, nicht investiert (WEG, Abschnitt 2).
