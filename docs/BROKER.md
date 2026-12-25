# Broker-Schicht

Paket `finance_ai.broker`. Es bereitet den technischen Test auf dem
Paper-Konto vor ([WEG-ZUM-ECHTEN-GELD.md](WEG-ZUM-ECHTEN-GELD.md),
Abschnitte 5 bis 7). In den stündlichen Lauf hängt es das Paket `pilot` ein
([PILOT.md](PILOT.md)). Es gibt nur einen Schein-Broker. Ein echter Anbieter kommt als eigene
Klasse dazu, sobald feststeht, welcher es wird.

## Teile

| Modul | Aufgabe |
|---|---|
| `api.py` | Schnittstelle `Broker`: Kontowert, Bargeld, Bestände, Market-Order aufgeben, Status über die Client-Order-ID abfragen |
| `fake.py` | `FakeBroker` für Tests. Kann ablehnen, die Antwort verlieren, die Order verlieren und teilweise ausführen |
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
ein Broker wie Trading 212 eine wiederholte Order ein zweites Mal ausführt.

Eine Ablehnung ist ein Status (`rejected`), kein Fehler. Eine Exception gibt
es nur, wenn der Ausgang unklar ist (`OutcomeUnknown`).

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

## Noch offen

- Ob Trading 212 eine eigene Client-Order-ID annimmt und darüber abfragen
  lässt, ist ungeprüft. Ohne sie funktioniert das Journal nicht wie
  beschrieben. Das gehört zur Wahl des Brokers (E2 in der
  Entscheidungsvorlage).
- Die Karenzzeit von 30 Minuten ist geschätzt. Sie muss auf dem Paper-Konto
  gemessen werden.
- Splits beim Broker sind im Abgleich nicht berücksichtigt. Ein Split ergibt
  heute eine Abweichung, die von Hand geklärt werden muss
  (`fortsetzen --bestand-uebernehmen`).
