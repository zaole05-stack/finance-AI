# Broker-Schicht

Paket `finance_ai.broker`. Es bereitet den technischen Test auf dem
Paper-Konto vor ([WEG-ZUM-ECHTEN-GELD.md](WEG-ZUM-ECHTEN-GELD.md),
Abschnitte 5 bis 7). In den stündlichen Lauf hängt es das Paket `pilot` ein
([PILOT.md](PILOT.md)). Der echte Anbieter ist Interactive Brokers, vorerst nur mit
dem Paper-Konto.

## Teile

| Modul | Aufgabe |
|---|---|
| `api.py` | Schnittstelle `Broker`: Kontowert, Bargeld, Bestände, Market-Order aufgeben, Status über die Client-Order-ID abfragen |
| `fake.py` | `FakeBroker` für Tests. Kann ablehnen, nicht senden, die Antwort verlieren, die Order verlieren und teilweise ausführen |
| `ibkr.py` | `IbkrBroker`: Interactive Brokers über IB Gateway oder TWS |
| `alpaca.py` | `AlpacaBroker`: Alpaca über HTTP, für den Daytrader |
| `journal.py` | `OrderJournal`: jede Order höchstens einmal zum Broker |
| `abgleich.py` | Bestände beim Broker gegen die aus dem Journal |
| `abschaltung.py` | Kaufsperre ab −25 % zur Einzahlung |

Die Tabellen `broker_orders` und `broker_shutdown` legt Migration 11 in
`core/storage.py` an.

## Order-Journal

Die Client-Order-ID ist `Order.id`. `send` arbeitet in drei Schritten:

1. Die Absicht mit dem Status `pending` speichern und abschließen.
2. Die Order senden.
3. Die Antwort des Brokers speichern.

Bricht Schritt 2 oder 3 ab, bleibt `pending` stehen. Der nächste Lauf sendet
dann nicht neu, sondern fragt den Status über die ID ab. Das ist nötig, weil
ein Broker eine wiederholte Order ein zweites Mal ausführen kann.

Eine Ablehnung ist ein Status (`rejected`), kein Fehler, und endgültig. Eine
Exception gibt es in zwei Fällen:

- `OutcomeUnknown`: Der Ausgang ist unklar, `pending` bleibt stehen.
- `NotSent`: Die Order ging sicher nicht hinaus, etwa bei einer Störung vor dem
  Senden oder kurz vor Börsenschluss. Das Journal löscht die Absicht wieder, der
  Lauf sendet nichts mehr, und der nächste versucht es erneut.

Kennt der Broker die ID nicht, wartet das Journal die Karenzzeit
`OrderJournal.LOST_AFTER` ab, gerechnet ab dem Speichern (vorläufig
30 Minuten). Danach gilt die Order als `lost` und wird unter dieser ID nie
nachgesendet. Soll trotzdem gehandelt werden, braucht es eine neue Order mit
neuer ID.

## Bestandsabgleich

`reconcile_journal` klärt erst die offenen Orders beim Broker und vergleicht
dann die Stückzahlen je Ticker, ohne Toleranz. Der erwartete Bestand kommt aus
allen Ausführungen im Journal, auch aus teilweisen. Das Ergebnis ist nur dann
`ok`, wenn es keine Abweichung und keine Order mit unbekanntem Ausgang gibt.
Anhalten und Push übernimmt der Pilot-Schritt, nicht der Abgleich.

## Abschaltung

`check_shutdown` vergleicht den Kontowert, den der Broker meldet, mit der
Einzahlung. Liegt er `max_loss` oder mehr darunter (Standard 25 %), wird die
Abschaltung gespeichert. Ab dann lehnt `OrderJournal.send` jeden neuen Kauf
mit `TradingHalted` ab. Verkäufe stoppt der Pilot-Schritt, damit der
Notfall-Verkauf von Hand möglich bleibt. Die Abschaltung bleibt bestehen, auch wenn sich das
Konto erholt. Aufheben kann sie nur der Kontoinhaber mit `release_shutdown`.

## Interactive Brokers

**Am echten Gateway ist der Adapter noch nie gelaufen.** Getestet ist er gegen
ein Schein-Gateway mit den Datentypen von `ib_async`. Einrichten:
[PILOT.md](PILOT.md).

- **Nur Paper.** Das Konto muss mit `DU` beginnen, das einzige am Gateway sein
  und in der `.env` stehen. Die Ports 4001 und 7496 sind gesperrt. Dass
  Paper-Konten mit `DU` beginnen, stammt nicht aus einer offiziellen Seite. Stimmt
  es nicht, lehnt der Adapter ab, statt zu handeln.
- **Order.** Market, nur für den Tag, nur ganze Stück, `Order.id` steht im Feld
  `orderRef`. Vor dem Senden prüft der Adapter mit der Uhr von IBKR, ob die Börse
  offen ist. Sonst läge die Order bis zur nächsten Eröffnung.
- **Kein Leerverkauf, kein Kredit.** Ein Verkauf geht nur bis zum freien Bestand.
  Eigene Käufe zieht der Adapter sofort vom Bargeld ab, zu Beginn eines Laufs auch
  alle Käufe der letzten 15 Minuten. IBKR meldet neues Bargeld erst verzögert. Ist
  es schon da, wartet ein Kauf höchstens bis zum nächsten Lauf.
- **Aktiengattungen** stehen in der Schreibweise von Yahoo, also `BRK-B`. `BRK.B`
  lehnt der Adapter ab, dafür gibt es ohnehin keinen Kurs.
- **Ausgeführt** ist, was in den Ausführungen steht. Eine Korrektur ersetzt das
  Original. Ein Status zählt nur als endgültig, wenn er dazu passt.
- **Unklar bleibt unklar.** Ohne Beleg vom Server gilt eine Order als `pending`.
  Nach Mitternacht (New York oder Ortszeit) zeigt das Gateway womöglich keine
  früheren Ausführungen mehr. Dann gilt nur noch die volle Ausführung, alles
  andere ist ein Fehler (`NotProvable`). Solche Orders klärt `order-klaeren` von
  Hand. Die tägliche Meldung „läuft seit über einem Tag“ nennt den Befehl mit der
  ID. Ist das Gateway nicht erreichbar, bricht `order-klaeren` ab.
- **Nur Dollar.** Bei anderer Basiswährung oder Bargeld in fremder Währung bricht
  der Adapter ab.
- **Andere Wertpapiere** im Konto meldet er als `FREMD:…`. Das hält das Konto an,
  bis sie beim Broker aufgelöst sind. `fortsetzen --bestand-uebernehmen` lehnt
  sie ab.

## Alpaca Paper

**Am echten Paper-Konto ist der Adapter noch nie gelaufen.** Getestet ist er gegen
einen Schein-Transport mit Antworten nach der Doku (docs.alpaca.markets/us/reference,
gelesen am 28.12.2026). Den ersten Kontakt prüft der Kontoinhaber mit
`.venv\Scripts\python -m pytest tests/test_broker_alpaca.py -m network`. Der Test
liest nur Kontowert und Bestand.

- **Nur Paper.** `https://paper-api.alpaca.markets` steht fest im Code und ist nicht
  einstellbar. Kurse kommen von `https://data.alpaca.markets`, dort gibt es keine Orders.
- **Schlüssel.** `ALPACA_API_KEY` und `ALPACA_SECRET_KEY` trägt der Kontoinhaber selbst
  in `.env` ein, und zwar die des Paper-Kontos. Sie stehen in keiner Meldung.
  Umleitungen befolgt der Adapter nicht, sonst gingen die Schlüssel mit.
- **Order.** Market, nur für den Tag, nur ganze Stück, `Order.id` ist die
  `client_order_id`. Bei geschlossener Börse geht nichts hinaus (`NotSent`).
- **Kein Leerverkauf, kein Kredit.** Ein Verkauf geht nur bis zum Bestand, ein Kauf nur
  mit Kurs und bis zum Bargeld. Geprüft wird mit dem letzten Handel an der Börse IEX,
  der Ausführungskurs kann höher liegen. Kennt die Kurs-API den Ticker nicht (400 oder
  404), wird der Kauf endgültig abgelehnt. Offene Orders zählt der Adapter nicht mit.
- **Unklar bleibt unklar.** Zeitüberschreitung, 5xx oder eine unlesbare Antwort nach dem
  Senden ergibt `OutcomeUnknown`. Nur 429 und eine nie aufgebaute Verbindung gelten als
  nicht gesendet. Ein unbekannter Status ist ein Fehler.
- **Ablehnung.** 403 ist endgültig. Nach 422 fragt der Adapter die Order über ihre ID ab,
  denn es kann sie schon geben: Gefunden zählt ihr Stand, unbekannt heißt abgelehnt,
  und ohne Antwort bleibt der Ausgang unklar (`OutcomeUnknown`).
- **Storno.** Nach dem Stornieren liest der Adapter den Stand neu. Er kann noch offen
  sein (`pending_cancel`).
- **Andere Wertpapiere** im Konto meldet er als `FREMD:…`.

## Daytrader auf dem Paper-Konto

`python -m finance_ai.daytrader lauf --modus paper` schickt die Orders des Daytraders über
das Journal (Konto `daytrader-paper`) an Alpaca. Ohne `--modus paper` läuft nur das
Schattenbuch, auch im Tagesskript `scripts/daytrader-day.ps1`. Ein gewerteter Lauf (ohne
`--probe`) braucht vorher die `startfreigabe`. Im Schattenmodus verkauft das
Programm nichts: Wer mit offenen Positionen zurückwechselt, verkauft sie vorher mit
`notverkauf`.

Jede Sekunde klärt der Lauf offene Orders und verkauft, was fällig ist. Den Bestand gleicht er
alle 5 Sekunden ab, jede Sekunde nur, solange eine Order läuft oder eine Abweichung neu ist.
Alpaca begrenzt die Zahl der Abfragen.

- Verkauft wird 30 Minuten nach dem Kauf, ab 10 Minuten vor Börsenschluss alles. Die letzten
  Verkäufe gehen 5 Minuten vor Schluss hinaus. Was dann nicht verkauft ist, bleibt über Nacht
  liegen.
- Ein Bestand vom Vortag geht 5 Minuten nach der Eröffnung hinaus und steht als Störung
  „Bestand über Nacht“ im `status`.
- Ein gescheiterter Verkauf geht nach einer Minute mit neuer ID neu hinaus, beim Räumen nach
  5 Sekunden. Ein Verkauf, der 60 Sekunden offen ist, wird storniert. Erst wenn das Storno
  bestätigt ist, geht der Rest neu hinaus.
- Solange der Ausgang eines Verkaufs in ABC unbekannt ist, kauft der Lauf ABC nicht
  (`verkauf_ungeklaert` im `status`). Solange noch Bestand in ABC offen ist, etwa vom Vortag,
  oder ein Kauf in ABC noch nicht verbucht ist, kauft er auch nicht nach (`bestand_offen`).
- Jede Runde entscheidet erst alle neuen Meldungen und kauft dann. Ist eine Meldung älter als
  30 Sekunden, bis sie an der Reihe ist, entfällt nur der Paper-Kauf (`nicht_frisch` unter „Kein
  Paper-Trade“). Meldungen, die während der Käufe eintreffen, werden sofort entschieden, aber
  erst nach dem nächsten Schritt gekauft: Fällige Verkäufe und die Verlustgrenzen gehen vor.
- Endet der Lauf, bevor alle entschiedenen Käufe an der Reihe waren, holt der nächste Start im
  Paper-Modus sie nach. Sind sie bis dahin zu alt, steht der Grund im `status`. Tage, die im
  Schattenmodus begannen, bleiben ohne Order. Vor dem ersten Kauf nach einem Start läuft ein
  Schritt, damit Verluste aus der Zwischenzeit zählen. Gelingt der
  Schritt nicht und läuft noch ein Verkauf, entfällt der Paper-Kauf (`broker_nicht_erreichbar`),
  und der nächste Kauf versucht es erneut.
- Ist der letzte Kurs von Alpaca älter als 60 Sekunden, kauft der Lauf nicht (`kurs_zu_alt` im
  `status`). Die 500 USD je Kauf gelten am letzten Kurs, die Order geht zum Marktpreis hinaus.
  Vor dem Senden prüft der Adapter beides noch einmal, am selben Kurs, aus dem die Stückzahl
  stammt. Ein zweiter Kurs ließe Käufe bevorzugt dann ausfallen, wenn der Preis steigt.
  Der Kurs kommt von der Börse IEX; bei wenig gehandelten Aktien kann ihr letzter Handel länger
  zurückliegen, dann fällt der Paper-Kauf aus. Der Schatten-Trade läuft trotzdem.
  Liegt der Kurs mehr als 5 Sekunden in der Zukunft, kauft der Lauf auch nicht
  (`kurs_aus_zukunft`): Dann geht die Uhr des Rechners nach.
- Meldet Alpaca einen Fehler, fällt der Schritt aus und der Tag gilt als gestört. Der Text steht
  als Störung im `status` und im Protokoll: 401 heißt falsche Schlüssel, 429 Abfragegrenze.
- Alpaca erlaubt 200 Abfragen je Minute und Konto. Der Lauf zählt mit und setzt Schritte aus,
  bevor er die Grenze erreicht. Bei vielen hängenden Orders dauern Storno und Neuverkauf darum
  länger, bei zehn etwa eine Minute je Runde. Nach einem 429 endet der
  Schritt, und 20 Sekunden lang geht keine Abfrage hinaus, auch kein Kauf. Was Alpaca vor dem
  Fehler gemeldet hat, wird noch verbucht und zählt für die Verlustgrenzen. Nach der Pause läuft
  vor dem ersten Kauf ein Schritt, sobald genug Abfragen frei sind. Bis dahin gilt für Käufe
  dasselbe wie nach einem Start. `notverkauf` und
  `ausbuchen` machen keine Pause: Ein 429 zu einer Order in einem anderen Ticker hält sie nicht auf.

| Sperre | Auslöser | Wirkung |
|---|---|---|
| `abschaltung` | 500 USD Verlust seit dem Start oder der letzten Freigabe nach einer Abschaltung | keine Käufe |
| `halt`: „Bestand weicht ab: ABC“ | Bestand bei Alpaca passt seit 10 Sekunden nicht zum Journal | keine Käufe |
| `halt`: „Notverkauf prüfen: ABC“ | Ausgang eines Verkaufs ist seit über 15 Sekunden unbekannt | keine Käufe, kein automatischer Verkauf von ABC, auch nicht beim Räumen |
| `halt`: „Bestand fehlt: ABC“ | Ein Verkauf ist fällig, aber Alpaca hält seit 10 Sekunden weniger ABC, als die offenen Trades brauchen, und keine Order in ABC läuft | keine Käufe. ABC wird nicht verkauft, solange der Bestand fehlt, auch nicht versuchsweise |

„Bestand weicht ab“ meldet jeden Unterschied, auch zu viel Bestand, und lässt Verkäufe laufen.
„Bestand fehlt“ kommt dazu, wenn deshalb ein fälliger Verkauf nicht hinausgehen kann. Beide
können nebeneinander stehen. „Bestand fehlt“ steht auch als Störung im `status`.

Alle anderen Verkäufe laufen trotz Sperre weiter. Der Tagesverlust (100 USD) ist keine Sperre,
er stoppt Käufe nur bis zum nächsten Tag. Verluste aus Teilverkäufen zählen sofort anteilig mit.

Beide Verlustgrenzen stoppen nur neue Käufe, sie begrenzen den Verlust nicht. Zehn offene
Positionen können an einem Tag mehr verlieren, denn einen Stop-Loss gibt es nicht.

Von Hand (ohne `--bestaetigen` sagen die Befehle nur, was sie täten):

- `notverkauf --ticker ABC --bestaetigen` storniert die offenen Orders in ABC und verkauft den
  ganzen Bestand laut Alpaca, auch bei gesetzter Sperre. Ist der Ausgang einer Order unbekannt,
  sendet der Befehl nichts, sonst ginge der Verkauf womöglich doppelt hinaus. Kennt Alpaca die
  Order nicht, gilt sie nach 30 Minuten als verloren, dann geht es. Exitcode 0 heißt: Der
  Verkauf ging hinaus, oder es gibt keinen Bestand. Exitcode 2: Mindestens eine Order ging
  nicht hinaus, wurde abgelehnt oder ist ungeklärt.
- `ausbuchen --ticker ABC --bestaetigen` schließt die offenen Trades in ABC, deren Bestand bei
  Alpaca fehlt, etwa nach einem Verkauf im Dashboard, einem Reverse-Split oder einem Delisting.
  Der Befehl sendet keine Order und lässt sich nicht rückgängig machen. Er weigert sich, solange
  eine Order in ABC läuft oder gerade hinausgeht, und in den ersten 10 Sekunden nach dem Kauf,
  weil die Bestandsliste von Alpaca einer Ausführung nachhinken kann. Reicht der Bestand noch
  für einen der Trades, weigert er sich auch, dann ist `notverkauf` richtig. Hält Alpaca nur noch einen Teil, erst `notverkauf`, dann `ausbuchen`. Danach hebt
  `freigeben` den Halt auf. Exitcode 0 heißt: ausgebucht, oder es gibt keinen offenen Trade.
  Exitcode 2: abgelehnt.
- `freigeben --bestaetigen` hebt alle Sperren auf. War die Abschaltung gesetzt, zählt der
  Verlust bis zur nächsten ab dann neu, nach einem bloßen Halt zählt er weiter. Vorher die
  Ursache klären: Besteht sie weiter, steht die Sperre gleich wieder.

Ein ausgebuchter Trade hat keinen Erlös. Er zählt nicht als Verkauf, nicht für die
Verlustgrenzen und nicht im Paper-Ertrag, und er sperrt das `urteil` nicht. Der wirkliche Verlust
kann darum höher sein als der gezählte. `status` und der Bericht nennen die Zahl der ausgebuchten
Trades, am Tag des Ausbuchens steht eine Störung.

Bestand, den der Daytrader nicht selbst gekauft hat, besser im Dashboard von Alpaca verkaufen.
Auch `notverkauf` geht: Verkauft er alles, hebt danach `freigeben` den Halt „Bestand weicht ab“
auf. Bleibt ein Teil übrig, hält der Abgleich weiter an. Umgekehrt gilt für eigene Käufe: nur mit `notverkauf` verkaufen, nie im Dashboard.
Ist es doch passiert, hilft `ausbuchen`.

Ein Probelauf mit `--probe --modus paper` handelt auf demselben Paper-Konto, schreibt sein
Journal aber in die Kopie der Datenbank. Der gewertete Lauf kennt diese Orders nicht und hielte
wegen des fremden Bestands an. Vor dem ersten gewerteten Lauf muss das Konto
darum leer sein: keine Positionen, keine offenen Orders.

## Noch offen

Auf dem Paper-Konto zu messen:

- Welche Fehlernummern eine Ablehnung trägt, und ob `Inactive` je vorübergehend ist.
- Ob offene Orders und Ausführungen einen Neustart des Gateways überstehen, und
  ob `lastNDays` dort mehr als den heutigen Tag liefert.
- Wie lange nach dem Senden `reqAllOpenOrders` die Order zeigt (Karenzzeit).
- Nach wie vielen Minuten Kontowert und Bargeld nachziehen.
- Welche Basiswährung das Konto hat, und ob sie sich auf USD stellen lässt.

Außerdem:

- Die Karenzzeit von 30 Minuten ist geschätzt. Sie muss auf dem Paper-Konto
  gemessen werden.
- Splits beim Broker sind im Abgleich nicht berücksichtigt. Ein Split ergibt
  heute eine Abweichung, die von Hand geklärt werden muss
  (`fortsetzen --bestand-uebernehmen`).
