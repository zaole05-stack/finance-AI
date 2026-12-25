# Technischer Test auf dem Paper-Konto

Paket `finance_ai.pilot`. Es setzt die Orders der Simulation auf einem Konto
beim Broker um und meldet, was dort passiert. Grundlage:
[WEG-ZUM-ECHTEN-GELD.md](WEG-ZUM-ECHTEN-GELD.md), Abschnitte 3 bis 6.

**Es gibt noch keinen Adapter zu einem echten Broker.** Bis dahin sendet der
Pilot nichts, er meldet „Kein Adapter“. Getestet ist alles gegen den
Schein-Broker aus [BROKER.md](BROKER.md).

**Nicht auf die Datenbank der Betriebsprobe loslassen.** Dieser Stand hebt sie
auf Migration 12. Welche Nummern gelten, steht erst fest, wenn alle offenen
PRs mit Migrationen in `main` sind.

## Was nach jedem stündlichen Lauf passiert

Ohne Pilot-Konto ändert sich am Lauf nichts. Sonst, nach Scan und Entscheidung:

1. Käufe verfallen, die bis zum Schluss der nächsten Sitzung nach der
   Entscheidung nicht gesendet wurden.
2. Kontowert und Bargeld lesen. Ohne brauchbaren Wert geht nichts hinaus.
3. Abschaltung (−25 % zur Einzahlung) und Warnstufen (−10 %, −20 % zum
   Höchststand) prüfen.
4. Bestände abgleichen. Eine Abweichung hält das Konto an, bis `fortsetzen`
   kommt. Betrifft sie nur Orders mit unklarem Ausgang, wartet der Lauf bloß.
5. Bei offener Börse senden, Verkäufe zuerst. Verkauft wird, was laut Journal
   beim Broker liegt, nicht die Stückzahl der Simulation.
6. Meldungen und Tagesmail zustellen. Was nicht ankommt, versucht der nächste
   Lauf erneut, drei Tage lang.

Nach Abschaltung oder Halt geht nichts mehr automatisch hinaus, auch kein
Verkauf. Der Notfall-Verkauf geht weiter.

Ein Kauf wartet, wenn der Platz oder das Bargeld fehlt, und verfällt dann. Ein
gescheiterter Verkauf wird nicht wiederholt. Der Bestand bleibt liegen, und
jeden Tag kommt ein Push „Notverkauf nötig“.

## Einrichten

Mail und Push in `.env` eintragen (Namen in `.env.example`), dann:

```
python -m finance_ai.pilot meldung-testen
```

Für `FINANCE_AI_PUSH_URL` gilt dasselbe wie für die Adresse des Wächters: wie
ein Passwort behandeln. Kontowerte gehen damit an den Anbieter der Mail und
des Push-Dienstes.

Konto mit eigenem Testlauf anlegen, hier mit zwei Tagen Haltedauer:

```
python -m finance_ai.pilot konto-anlegen --konto paper --testlauf pilot-1 --name "Technischer Test" --owner a --einzahlung 5000 --haltedauer-tage 2
```

Die allgemeinen Einstellungen bleiben, wie sie sind. Für die Prüfung
„Abschalten“ ein eigenes Konto mit `--abschaltgrenze 0.005` anlegen. Das Konto
`live` lehnt beides ab.

Danach läuft alles über `betrieb lauf --testlauf pilot-1`, siehe
[BETRIEB.md](BETRIEB.md).

## Befehle

| Befehl | Wofür |
|---|---|
| `status --konto paper` | Zustand, Bestand, laufende Orders, was noch fehlt |
| `notverkauf --konto paper --ticker ABC --bestaetigen` | ganzen Bestand sofort verkaufen, nur bei offener Börse |
| `fortsetzen --konto paper` | Halt aufheben, nachdem die Abweichung geklärt ist |
| `fortsetzen --konto paper --bestand-uebernehmen` | dazu den Bestand des Brokers übernehmen (Split, Trade von Hand) |
| `freigeben --konto paper --bestaetigen` | Abschaltung aufheben |
| `einzahlung --konto paper --summe 6000` | Summe aller Einzahlungen neu setzen, Höchststand zieht mit |

Der Notfall-Verkauf ändert die Simulation nicht. Sie hält die Aktie weiter, bis
ihre Haltedauer endet. Ihr Verkauf entfällt dann.

## Grenzen

- Der Handelskalender (`boersenzeiten.py`) reicht bis Ende 2028. Danach sendet
  der Pilot nichts und meldet das.
- Währungen rechnet der Pilot nicht um. Bei einem Euro-Konto mischt sich der
  Wechselkurs in die −25 %, und die Bargeldprüfung vergleicht Euro mit Dollar.
- Ein Notfall-Verkauf in derselben Minute wie der stündliche Lauf kann mit ihm
  kollidieren. Vorher kurz auf die Uhr sehen.
- `HttpPostKanal` sendet einfachen Text per POST. Ob das zum gewählten
  Push-Dienst passt, zeigt `meldung-testen`.

## Was vor dem Start fehlt

- Wahl des Brokers (E2) und sein Adapter in `pilot/adapter.py`. Der Broker muss
  eine eigene Order-ID annehmen und darüber abfragen lassen.
- Anbieter für Mail und Push.
- Die Karenzzeit von 30 Minuten für verschollene Orders am Paper-Konto messen.
