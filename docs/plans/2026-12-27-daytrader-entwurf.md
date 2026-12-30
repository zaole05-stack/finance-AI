# Daytrader auf dem Paper-Konto – Entwurf

Stand: 2026-12-27 · Bereich A (@zaole05-stack) · Abgenommen vom
Kontoinhaber am 27.12.2026, mit den vorgeschlagenen Grenzen und Start frühestens
am 06.01.2027.

## Worum es geht

Der Daytrader soll fertig gebaut werden und auf einem Paper-Konto bei Alpaca
handeln. Das kostet nichts und braucht keine Einzahlung. Interactive Brokers
kommt später dazu. Das Paper-Konto liefert die Erfahrung mit der ganzen Kette und
die Entscheidung, ob der Modus weiterverfolgt wird (Entscheidung des
Kontoinhabers vom 27.12.2026).

Das ändert den Beschluss vom 07.12.2026 (`docs/WEG-ZUM-ECHTEN-GELD.md`,
Abschnitt 8): Der eigene Testlauf (Stufe 3) beginnt, bevor das Urteil der
Latenz-Messung (Stufe 0) vorliegt. Die Messung läuft unverändert bis 05.01.2027
weiter und behält ihr eigenes Urteil.

**Geändert am 29.12.2026 (Entscheidung des Kontoinhabers):** Vor dem
endgültigen Urteil der Latenz-Messung gibt es nur Bau und Probeläufe. Der erste
gewertete Lauf beginnt erst danach, frühestens am 06.01.2027, bei OFFEN nach dem
03.02.2027. Das geht den Sätzen oben vor.

## Ziele, Nicht-Ziele, Fehlschläge

**Ziele**

1. Ein Programm, das an jedem Handelstag ohne Eingriff Insider-Kaufsignale
   erkennt, kauft und nach 30 Minuten verkauft, auf dem Paper-Konto.
2. Ein Urteil WEITER, VERWORFEN oder OFFEN, dessen Regeln vor dem ersten Trade
   feststehen.
3. Ohne Geld: kein Abo, keine Einzahlung, kein echtes Konto.

**Nicht-Ziele**

- Echtes Geld. Der neue `AlpacaBroker` kennt nur die Paper-Adresse von Alpaca.
- Interactive Brokers für den Daytrader. Der vorhandene Adapter bleibt beim
  langfristigen Modus und wird hier nicht benutzt.
- Schnellere Quellen und Server in den USA (Stufe 1 und 2). Sie kosten Geld und
  lohnen nur, wenn dieses Urteil WEITER lautet.
- Nachrichten und Social Media (Stufe N). Zurückgestellt am 09.12.2026, nächste
  Studiensuche März 2027.
- Eine KI, die innerhalb des Tages entscheidet. In dieser Fassung entscheiden
  feste Regeln. Grund: Für einen KI-Vorteil in Minuten gibt es keinen
  Studienbeleg (Studienlage Stufe N), und jede Sekunde Rechenzeit verschiebt
  den Einstieg.
- Backtest mit Minutenkursen. Eigener Entwurf, falls gewünscht.

**Fehlschläge, auch wenn es technisch läuft**

- Das Urteil wird nach Sicht auf Zwischenstände geändert oder vorzeitig gefällt.
- Der Daytrader stört die laufende Latenz-Messung.
- Ein Gewinn auf dem Paper-Konto wird als Beleg für echtes Geld gelesen, obwohl
  das Paper-Konto Ausführungen beschönigt (siehe Grenzen).

## Was schon da ist

| Baustein | Ort | Nutzung |
|---|---|---|
| Feed lesen, Käufe erkennen | `finance_ai.latency` (poll, sightings) | Signalquelle. Der Daytrader liest `data/latency.sqlite` nur lesend |
| Minutenkurse nach Börsenschluss | `latency.minute_prices` | Schatten-Bewertung |
| Rechnung Einstieg, Ausstieg, Intervall | `latency.analysis` (`outcome`, `bootstrap_mean_ci`) | wird wiederverwendet, nicht kopiert |
| Broker-Schnittstelle, Order-Journal, Abgleich, Abschaltung | `finance_ai.broker` | Ausführung auf dem Paper-Konto |
| Interactive Brokers, nur Paper | `broker.ibkr` | hier nicht benutzt, bleibt beim langfristigen Modus |
| Handelskalender | `finance_ai.boersenzeiten` | Börse offen, Schluss, verkürzte Tage |
| Kostenmodell | `paper_trading.costs.CostModel` | 0,5 % je Seite in der Schatten-Bewertung |

## Ansätze

| Ansatz | Kurz | Urteil |
|---|---|---|
| 1 Abwarten bis 06.01. | nichts bauen | hält die alte Reihenfolge, bei 45 % Abdeckung droht OFFEN |
| 2 Backtest in Stufen | historische Minutenkurse, Simulation nur bei WEITER | meine Empfehlung, vom Kontoinhaber nicht gewählt |
| 3 Schattenhandel am Feed | simulierte Trades ohne Broker | geht in Ansatz 4 als Schattenmodus auf |
| **4 Alles bauen, Paper-Konto entscheidet** | Order, Positionsgröße, Verlustgrenzen, Urteil | **gewählt am 27.12.2026**: Das Paper-Konto liefert Erfahrung und Entscheidung |
| 5 Längerer Horizont | Verkauf am Schluss oder Folgetag | kein Daytrader mehr |

**Welches Paper-Konto**

| Anbieter | Urteil |
|---|---|
| **Alpaca, Paper Only Account** | **gewählt am 27.12.2026.** Anmeldung nur mit E-Mail-Adresse, keine Einzahlung, Schnittstelle und Echtzeitkurse kostenlos (Alpaca-Dokumentation, „Paper Trading“). Braucht einen neuen Adapter |
| Interactive Brokers, Paper-Konto | Adapter ist da, aber das Konto gibt es erst nach Einzahlung aufs echte Konto. Kommt später dazu |
| TradingView Paper Trading | keine Schnittstelle für ein eigenes Programm |

Ein Nebeneffekt: Der langfristige Modus behält das Paper-Konto bei Interactive
Brokers für sich. Der Adapter dort verlangt ein Konto für sich allein.

## Aufbau

Neues Paket `src/finance_ai/daytrader/`, eigene Datenbank
`data/daytrader.sqlite`. Mit dem langfristigen Modus teilt es weder Datenbank
noch Portfolio noch Konto.

```
SEC-Feed ──> latency poll ──> latency.sqlite ──(nur lesen)──> Daytrader
                                                               │
                              Entscheidung (Regeln) ───────────┤
                              Schattenbuch (immer) ────────────┤
                              Paper-Order über Journal an Alpaca
                                                               │
Yahoo-Minutenkurse nach Schluss ──> Schatten-Bewertung ──> Urteil
```

**Zwei Betriebsarten, ein Rechenkern**

- **Schattenmodus:** Der Daytrader entscheidet live und schreibt jede
  Entscheidung mit Zeitpunkt ins Schattenbuch. Order geht keine hinaus. Nach
  Börsenschluss rechnet die Schatten-Bewertung jeden Trade mit Minutenkursen und
  1,0 % Kosten ab, genau wie die Latenz-Messung.
- **Paper-Modus:** Wie Schattenmodus, zusätzlich geht jede Entscheidung als
  Order über das `OrderJournal` an das Paper-Konto bei Alpaca. Das Schattenbuch
  läuft immer mit. Das ist die normale Betriebsart.

Der Schattenmodus braucht kein Konto und keine Live-Kurse. Er ist der Rückfall,
wenn Alpaca nicht erreichbar ist, und dient zum Probelauf vor dem Start.

### Signalquelle

Der Daytrader fragt die SEC nicht selbst ab. Zwei Poller würden das Limit von
10 Abrufen pro Sekunde reißen. Er liest jede Sekunde neue Zeilen aus
`sightings` (`passes_rules = 1`, kein Fehler), mit einer eigenen, nur lesenden
Verbindung und kurzen Abfragen. `latency.sqlite` läuft im Journal-Modus
`delete`: Ein langer Lesezugriff würde den Poller blockieren.

Nach dem 05.01.2027 läuft der Poller als Feed des Daytraders weiter.

### Kaufregeln

Gekauft wird, wenn alle Bedingungen gelten. Jede Absage wird mit Grund
gespeichert.

1. Die Meldung besteht die Regeln des Insider-Experten (`passes_rules`).
2. Handelsfenster: Die Börse ist laut `boersenzeiten.boerse_offen` offen (ab
   5 Minuten nach Öffnung), und bis zum Börsenschluss bleiben mindestens
   45 Minuten. Angenommen und gesehen am selben Tag. Das Fenster ist enger als
   das der Messung (09:30 bis Schluss − 30 min), weil der Broker-Adapter in
   den ersten und letzten 5 Minuten keine Order sendet.
3. Die Meldung ist frisch: `seen_at` − `accepted_at` ≤ 120 Sekunden, und der
   Daytrader verarbeitet sie höchstens 30 Sekunden nach `seen_at`. Ältere
   Meldungen (Rückstand nach einem Neustart) werden nicht gehandelt.
4. Kein offener Bestand und kein Kauf am selben Tag in dieser Aktie.
5. Heute gab es weniger als 10 Käufe.

Aus jedem Signal, das diese fünf Regeln besteht, entsteht ein Schatten-Trade,
in beiden Betriebsarten gleich. Was nur das Paper-Konto betrifft
(Tagesverlustgrenze, Halt, Abschaltung, kein Kurs für die Stückzahl, Ablehnung
durch den Broker), verhindert nur die Paper-Order. Der Schatten-Trade bleibt,
die fehlende Order wird mit Grund gezählt. So ist der Schatten-Ertrag in beiden
Betriebsarten dieselbe Zahl.

### Positionsgröße und Grenzen (von dir)

Im Projekt gibt es dafür noch keine Werte. Vorschlag:

| Größe | Vorschlag | Grund |
|---|---|---|
| Budget | 5.000 USD | wie das Beispiel in `docs/PILOT.md` |
| Betrag je Kauf | 500 USD, ganze Stück, abgerundet | 10 % des Budgets |
| Käufe pro Tag | höchstens 10 | 10 × 500 = Budget. Jeder Dollar wird höchstens einmal am Tag eingesetzt, wie auf einem Konto ohne Kredit, dessen Verkaufserlös erst am nächsten Tag verfügbar ist |
| Tagesverlustgrenze | 100 USD (2 % des Budgets) | danach an diesem Tag keine Käufe mehr, Verkäufe laufen weiter |
| Abschaltung | 500 USD unter dem Budget (10 %) | danach keine Käufe mehr, bis `freigeben`. Enger als die 25 % des langfristigen Modus, weil hier täglich gehandelt wird |

**Stückzahl im Paper-Modus:** 500 USD geteilt durch den letzten Kurs aus den
Marktdaten von Alpaca, abgerundet. Der Abruf läuft bei der Entscheidung, seine
Dauer wird gespeichert. Das Paper-Konto wird mit 5.000 USD angelegt. Ohne Kurs, bei einem Kurs über 500 USD oder bei einem Kurs, der älter als
60 Sekunden ist, geht keine Order hinaus (beschlossen am 29.12.2026: Die Grenze von 500 USD
gilt am letzten Kurs, und ein alter Kurs sagt nichts über den Preis der Ausführung). Der Schatten-Trade rechnet ohne Stückzahl, als Ertrag auf 500 USD.

**Verlust wird aus den eigenen Ausführungen gerechnet,** nicht aus dem
Kontowert: Das Paper-Konto kann mehr Geld halten als das Budget, dann würde
`abschaltung.check_shutdown` nie auslösen. Tagesverlust ist die Summe der
heute abgeschlossenen Trades nach Gebühren, die Abschaltung nimmt die Summe
seit dem Start. Beide Grenzen gelten nur im Paper-Modus, weil der
Schattenmodus seine Kurse erst nach Schluss bekommt.

### Verkaufsregeln

1. Verkauf 30 Minuten nach dem Kauf, als Market-Order über den ganzen Bestand.
   Im Paper-Modus zählt der Moment, in dem der Broker den Kauf bestätigt
   (auf etwa 20 Sekunden genau), im Schattenbuch der Einstiegskurs.
2. Ist ein Kauf nach der Wartezeit des Adapters (20 Sekunden) nicht ganz
   ausgeführt, wird der Rest storniert. Der Trade läuft mit dem ausgeführten
   Teil weiter. Ohne Ausführung gibt es keinen Paper-Trade.
3. 10 Minuten vor Börsenschluss wird alles verkauft und jede offene Order
   storniert. Kein Bestand über Nacht.
4. Nach einem Neustart: Jeder Bestand, dessen 30 Minuten abgelaufen sind, wird
   sofort verkauft. Liegt noch Bestand vom Vortag, wird er bei Börsenöffnung
   verkauft und als Störung gezählt.
5. Kein Stop-Loss je Position. Er wäre eine andere Strategie als die, die die
   Messung prüft, und Stops sind auf dem Paper-Konto nur simuliert.

**Wenn ein Verkauf nicht durchgeht:**

| Zustand der Order | Was passiert |
|---|---|
| abgelehnt, storniert oder nachweislich nicht gesendet | nach einer Minute neue Order mit neuer ID, solange die Börse offen ist |
| nach 60 Sekunden noch offen | stornieren, nach bestätigter Stornierung neue Order über den Rest |
| Ausgang unklar | nichts neu senden. Der Daytrader hält an und meldet „Notverkauf prüfen“ |

**Neu in der Broker-Schicht:** Das Stornieren gibt es dort noch nicht.
`Broker` und `FakeBroker` bekommen `cancel_order`, der neue `AlpacaBroker`
bringt es mit. `IbkrBroker` bekommt es erst, wenn Interactive Brokers für den
Daytrader dazukommt. Der langfristige Modus ruft es nicht auf.

### Ausführung im Paper-Modus

- Nur über `OrderJournal.send`. Jede Order geht höchstens einmal hinaus, ein
  unklarer Ausgang wird über die Client-Order-ID geklärt, nie neu gesendet.
- Nach jeder Order und beim Start: Bestände abgleichen
  (`broker.abgleich`). Eine Abweichung hält den Daytrader an.
- Der Abgleich wartet auf laufende Orders, wie `pilot/schritt` es tut, damit
  eine noch offene Order nicht als Abweichung gilt.
- Abschaltung und Tagesverlustgrenze rechnet der Daytrader selbst (siehe oben).
- Ist Alpaca nicht erreichbar, läuft der Tag im Schattenmodus weiter und wird
  als gestört gezählt.

**Neuer Adapter `finance_ai.broker.alpaca.AlpacaBroker`**

- Erfüllt die Schnittstelle `Broker` wie `IbkrBroker`: Market-Order, ganze
  Stück, gültig für den Tag, kein Leerverkauf, kein Kredit, keine Order bei
  geschlossener Börse.
- Nur Paper: Die Adresse `https://paper-api.alpaca.markets` steht fest im Code
  und lässt sich nicht einstellen. Es gibt keinen Weg zum echten Konto.
- Schlüssel aus `.env` (`ALPACA_API_KEY`, `ALPACA_SECRET_KEY`). Der
  Kontoinhaber trägt sie selbst ein. Sie werden nie committet und nie
  protokolliert.
- Dieselben Fehlerklassen wie in `broker/api.py`, damit das `OrderJournal`
  unverändert bleibt. Die Client-Order-ID des Journals geht an Alpaca mit.
- Tests ohne Netz gegen aufgezeichnete Antworten. Ein Test am echten
  Paper-Konto nur mit `-m network`.

### Befehle

`python -m finance_ai.daytrader …`

| Befehl | Wofür |
|---|---|
| `startfreigabe --urteil … --bestaetigen` | endgültiges Urteil der Latenz-Messung festhalten. Ohne Freigabe startet kein gewerteter Lauf |
| `lauf [--modus schatten\|paper]` | ein Handelstag, läuft bis nach Börsenschluss |
| `bewerten [--tag …]` | Schatten-Bewertung nach Schluss, nachdem `latency prices` gelaufen ist |
| `status` | Zustand, offene Bestände, Käufe heute, Störungen. Ohne Erträge |
| `urteil` | Bericht mit Urteil. Gesperrt bis zum Enddatum |
| `notverkauf --ticker ABC --bestaetigen` | Bestand sofort verkaufen |
| `freigeben --bestaetigen` | Abschaltung oder Halt aufheben |

Ein Skript `scripts/daytrader-day.ps1` und eine eigene Windows-Aufgabe starten
den Tag, nach dem Muster von `latency-day.ps1`.

## Vorab festgelegtes Urteil

Steht fest, bevor der erste Trade gewertet wird.

**Geändert am 30.12.2026 (Kontoinhaber), vor dem ersten gewerteten Trade:** WEITER
braucht immer mindestens 50 verkaufte Paper-Trades, auch wenn ein Tag im
Schattenmodus lief. Der Bericht vergleicht Paper und Schatten am selben Trade. Der
Start verlangt eine Freigabe mit dem endgültigen Urteil der Latenz-Messung.

| Begriff | Festlegung |
|---|---|
| Zeitraum | 20 Handelstage nach `boersenzeiten`, ab dem ersten Lauf. Das Enddatum wird beim Start berechnet und gespeichert. Es läuft immer nur ein Zeitraum |
| Wechsel der Betriebsart | Der Zeitraum läuft unverändert weiter, die Paper-Bedingung gilt trotzdem. Ein Zeitraum ganz im Schattenmodus kann nur VERWORFEN oder OFFEN ergeben |
| Trade | Ein Schatten-Trade nach den fünf Kaufregeln. Abgesagte Signale zählen nicht, werden aber mit Grund gezählt |
| Schatten-Ertrag | Einstieg: Eröffnung des ersten Minutenbalkens ab dem Zeitpunkt der Entscheidung. Ausstieg: Schluss des letzten Balkens bis 30 Minuten danach. Ertrag = Ausstieg / Einstieg − 1 − 1,0 % Kosten. Liegt ein Balken mehr als 5 Minuten vom Ziel entfernt, zählt der Trade als „ohne Kurs“ und wird berichtet. Das sind die Festlegungen der Messung, nur zählt der Moment der Entscheidung statt `seen_at`, und der Kurs vor der Meldung wird nicht gebraucht |
| Paper-Ertrag | Verkaufserlös / Kaufkosten − 1 aus den Ausführungen des Paper-Kontos, nach dessen Gebühren |
| Unsicherheit | 90-%-Intervall des Mittelwerts aus 10.000 Ziehungen ganzer Handelstage, Seed 0 |
| **WEITER** | mindestens 100 Trades mit Ertrag **und** die untere Grenze des Schatten-Ertrags > 0. Zusätzlich mindestens 50 verkaufte Paper-Trades und die untere Grenze des Paper-Ertrags > 0 |
| **VERWORFEN** | mindestens 100 Trades und die obere Grenze des Schatten-Ertrags < 0 |
| **OFFEN** | alles andere. Einmal um 20 Handelstage verlängern, danach als OFFEN berichten |
| Gestörte Tage | zählen mit, wie sie liefen. Der Bericht nennt das Urteil zusätzlich ohne sie, das ändert das Urteil nicht |
| Vergleich je Trade | Nebenangabe: Paper-Ertrag minus Schatten-Ertrag vor der Kostenpauschale, nur für Trades, die es in beiden gibt. Dazu die Abweichung der Kurse bei Kauf und Verkauf und der Schatten-Ertrag der Trades ohne Paper-Verkauf. Das Paper-Konto simuliert Ausführungen, die Zahl belegt also keine echten Kosten |
| Vergleich mit dem ETF | Nebenangabe: Ertrag des Budgets über den Zeitraum gegen den ETF des Projekts im selben Zeitraum |

Der Schatten-Ertrag ist die Hauptzahl, weil er mit der Messung vergleichbar ist
und die Kosten pauschal ansetzt. Der Paper-Ertrag kann nur zusätzlich
verhindern, dass es WEITER heißt.

**Was WEITER erlaubt:** über Stufe 1 und 2 und über ein echtes Budget zu
entscheiden. Mehr nicht.

**Sperre gegen Zwischenstände:** `status` und die Tagesmeldung zeigen bis zum
Enddatum keine Erträge, nur Zahlen zum Ablauf. `urteil` bricht vor dem Enddatum
ab. Das Dashboard von Alpaca zeigt den Kontostand trotzdem. Dagegen hilft nur das
feste Enddatum.

**Verhältnis zur Latenz-Messung:** Der Schattenmodus rechnet fast dasselbe wie
die Messung, mit Tagesgrenzen und live getroffenen Entscheidungen. Vor dem
06.01.2027 würde sein Zwischenstand das Ergebnis der Messung verraten. Die
Sperre oben verhindert das.

## Grenzen

- **Das Paper-Konto beschönigt.** Alpaca führt Paper-Order zum besten aktuellen
  Marktkurs aus und prüft die Ordergröße nicht gegen die verfügbare Menge.
  Marktwirkung der eigenen Order und Kursrutsch durch Verzögerung fehlen
  ausdrücklich (Alpaca-Dokumentation, „Paper Trading“). Bei kleinen Werten
  bewegt eine echte Order den Kurs. Darum entscheidet der Schatten-Ertrag mit
  pauschalen Kosten, der Paper-Ertrag kann ein WEITER nur verhindern.
- **Kursdaten:** Ein Paper Only Account bekommt nur die Kurse der Börse IEX
  (dieselbe Seite). Dort läuft nur ein kleiner Teil des Handels. Für kleine
  Werte kann der letzte Kurs alt sein. Der Daytrader speichert das Alter des
  Kurses, mit dem er die Stückzahl rechnet.
- **Anderer Broker als für echtes Geld.** Beschlossen ist Interactive Brokers
  (E2). Der Lauf bei Alpaca zeigt, dass der Daytrader läuft. Er zeigt nicht,
  dass der Adapter für Interactive Brokers am echten Gateway läuft.
- **Wenige Signale.** Bisher 58 Kaufsignale in der Handelszeit an 14 Messtagen
  bei 45 % Abdeckung. 100 Trades in 20 Tagen setzen voraus, dass der Rechner
  durchläuft.
- **Ausgangslage:** In Taiwan erzielte weniger als 1 % der Daytrader nach
  Kosten verlässlich Gewinn (Barber, Lee, Liu & Odean, *Journal of Financial
  Markets*, 2014). VERWORFEN ist der wahrscheinliche Ausgang.
- **Regel für Day Trading in den USA:** Die FINRA hat die Mindestsumme von
  25.000 USD für häufige Daytrader durch neue Regeln für Kredit innerhalb des
  Tages ersetzt (FINRA, Regulatory Notice 26-10). Für das Paper-Konto ist das
  ohne Belang. Vor echtem Geld muss geprüft werden, was bei Interactive Brokers
  für ein Konto aus Deutschland gilt.

## Betrieb und Schutz der Messung

- Entwicklung in einem eigenen Worktree von `main` mit eigener `.venv`. Der
  Hauptordner bleibt bis zum Ende der Messung unverändert.
- Der Daytrader schreibt nie in `latency.sqlite` und ruft die SEC nicht ab.
- Der erste gewertete Lauf beginnt erst nach dem endgültigen Urteil der
  Latenz-Messung (Entscheidung des Kontoinhabers vom 29.12.2026), frühestens am
  06.01.2027. Lautet das Urteil am 05.01. OFFEN, wartet er auf das Ende der
  Verlängerung am 03.02.2027. Er läuft direkt im Paper-Modus. Vorher gibt es nur Probeläufe gegen eine Kopie der Datenbank.
  Grund: Das Dashboard von Alpaca zeigt Gewinn und Verlust sofort und würde vor
  dem 06.01. verraten, was der gesperrte Bericht der Messung noch verbirgt.
- Der Rechner muss am Netzteil hängen und angemeldet sein, wie bei der Messung.

## Umsetzung in Schritten

1. Schattenbuch, Kaufregeln, Verkaufsregeln und Tagesgrenzen, gegen
   `FakeBroker` und Fixtures getestet.
2. `lauf` im Schattenmodus, `bewerten`, `status`, Tagesskript und Aufgabe.
3. `urteil` mit Sperre.
4. `cancel_order` in `Broker` und `FakeBroker`, dann `AlpacaBroker`.
5. Paper-Modus mit `OrderJournal`, Abgleich, Verlustgrenzen, `notverkauf`,
   `freigeben`. Getestet gegen `FakeBroker`.
6. Der Kontoinhaber legt das Paper Only Account an und trägt die Schlüssel in
   `.env` ein. Danach ein Probetag am echten Paper-Konto, der nicht zählt.
7. Start des gewerteten Zeitraums, erst nach dem endgültigen Urteil der
   Latenz-Messung, frühestens 06.01.2027.
8. Nachtrag in `docs/WEG-ZUM-ECHTEN-GELD.md` Abschnitt 8 und in
   `docs/daytrader.html`.

Jeder Schritt testgetrieben, `pytest` vor jedem „fertig“, Review vor dem Merge.

## Dem Erbauer überlassen

- Tabellen in `daytrader.sqlite`. `core.storage.connect` legt dort das Schema
  an, das `OrderJournal` braucht, eigene Tabellen kommen dazu. `core/` wird
  nicht geändert.
- Ob `AlpacaBroker` die Bibliothek von Alpaca nutzt oder die Schnittstelle
  direkt über HTTP anspricht. Vor dem Bau gegen die aktuelle Dokumentation
  prüfen.
- Neue Sichtungen über die Accession erkennen, nicht über eine Zeitmarke: Eine
  Zeile entsteht erst nach dem Abruf der Meldung, mit früherem `seen_at`.
- `analysis.bootstrap_mean_ci` und `MAX_STALE` wiederverwenden, nicht
  `analysis.outcome` und nicht `analysis.HOLIDAYS` (endet im Februar 2027).
- Ob die Tagesmeldung die Wege des Pilots (Mail, Push) nutzt oder nur das
  Protokoll.

## Offene Fragen an den Kontoinhaber

1. **Werte in der Tabelle „Positionsgröße und Grenzen“:** bestätigen oder ändern.
2. **Start frühestens am 06.01.2027:** einverstanden? (Grund unter „Betrieb und
   Schutz der Messung“.)

Entschieden am 27.12.2026: Paper-Konto bei Alpaca, Interactive Brokers später.
