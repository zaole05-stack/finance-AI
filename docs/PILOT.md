# Technischer Test auf dem Paper-Konto

Paket `finance_ai.pilot`. Es setzt die Orders der Simulation auf einem Konto
beim Broker um und meldet, was dort passiert. Grundlage:
[WEG-ZUM-ECHTEN-GELD.md](WEG-ZUM-ECHTEN-GELD.md), Abschnitte 3 bis 6.

Der Adapter `ibkr-paper` verbindet das Konto mit dem Paper-Konto bei Interactive
Brokers ([BROKER.md](BROKER.md)). **Er ist noch nie an einem echten Gateway
gelaufen.** Ohne Adapter sendet der Pilot nichts und meldet „Kein Adapter“.

**Nicht auf die Datenbank der Betriebsprobe loslassen.** Er
würde sie auf den neuen Stand der Tabellen heben.

## Was nach jedem stündlichen Lauf passiert

Ohne Pilot-Konto ändert sich am Lauf nichts. Sonst, nach Scan und Entscheidung:

1. Käufe verfallen, die bis zum Schluss der nächsten Sitzung nach der
   Entscheidung nicht gesendet wurden.
2. Kontowert und Bargeld lesen. Ohne brauchbaren Wert geht nichts hinaus.
3. Abschaltung (−25 % zur Einzahlung) und Warnstufen (−10 %, −20 % zum
   Höchststand) prüfen.
4. Bestände abgleichen. Eine Abweichung hält das Konto an, bis `fortsetzen`
   kommt. Betrifft sie nur Aktien mit laufender Order, wartet der Lauf bloß
   und meldet das nach drei Läufen.
   Läuft eine Order länger als einen Tag, kommt täglich ein Push. Kennt der
   Broker sie dann nicht mehr, gilt sie als storniert.
5. Bei offener Börse senden, Verkäufe zuerst. Verkauft wird, was laut Journal
   beim Broker liegt, nicht die Stückzahl der Simulation.
6. Meldungen und Tagesmail zustellen. Was nicht ankommt, versucht der nächste
   Lauf erneut, drei Tage lang. Halt und Abschaltung verfallen nicht, und die
   Tagesmail enthält alles seit der letzten zugestellten.

Nach Abschaltung oder Halt geht nichts mehr automatisch hinaus, auch kein
Verkauf. Der Notfall-Verkauf geht weiter. Orders, die schon beim Broker liegen,
stoppt das nicht. Die Meldung nennt sie, storniert werden sie dort von Hand.

Ein Kauf wartet, wenn der Platz oder das Bargeld fehlt, und verfällt dann. Ein
gescheiterter Verkauf wird nicht wiederholt. Der Bestand bleibt liegen, und
jeden Tag kommt ein Push „Notverkauf nötig“. Dasselbe gilt für jeden Bestand,
der beim Ende des Testlaufs noch beim Broker liegt. Käufe gehen nach dem Ende
nicht mehr hinaus.

## Einrichten

Mail und Push in `.env` eintragen (Namen in `.env.example`), dann:

```
python -m finance_ai.pilot meldung-testen
```

Für `FINANCE_AI_PUSH_URL` gilt dasselbe wie für die Adresse des Wächters: wie
ein Passwort behandeln. Kontowerte gehen damit an den Anbieter der Mail und
des Push-Dienstes.

Interactive Brokers, einmalig:

1. Das Konto eröffnest du selbst. Das Paper-Konto gibt es laut IBKR erst, wenn das
   echte Konto eingezahlt ist, und es hat dessen Basiswährung. Der Adapter
   braucht USD.
2. Das Startguthaben des Paper-Kontos auf die Summe von `--einzahlung` setzen. Mit
   der voreingestellten Million greifen weder die −25 % noch die Bargeldprüfung.
3. IB Gateway installieren, mit dem Paper-Konto anmelden, API-Zugriff nur von
   diesem Rechner erlauben und „Read-Only API“ ausschalten.
4. `python -m pip install -e ".[ibkr]"`
5. `FINANCE_AI_IBKR_ACCOUNT` in `.env` eintragen. Der Port ist 4002, mit TWS
   `FINANCE_AI_IBKR_PORT="7497"`.

Ist das Gateway beim stündlichen Lauf aus, geht nichts hinaus und der Lauf meldet es.

Konto mit eigenem Testlauf anlegen, hier mit zwei Tagen Haltedauer:

```
python -m finance_ai.pilot konto-anlegen --konto paper --adapter ibkr-paper --testlauf pilot-1 --name "Technischer Test" --owner a --einzahlung 5000 --haltedauer-tage 2
```

Die allgemeinen Einstellungen bleiben, wie sie sind. Für die Prüfung
„Abschalten“ ein eigenes Konto mit `--abschaltgrenze 0.005` anlegen. Beides
geht nur für Konten, deren Name mit `paper` beginnt.

Danach läuft alles über `betrieb lauf --testlauf pilot-1`, siehe
[BETRIEB.md](BETRIEB.md).

## Befehle

| Befehl | Wofür |
|---|---|
| `status --konto paper` | Zustand, Bestand, laufende Orders, was noch fehlt |
| `notverkauf --konto paper --ticker ABC --bestaetigen` | ganzen Bestand sofort verkaufen, nur bei offener Börse |
| `fortsetzen --konto paper` | Halt aufheben, nachdem die Abweichung geklärt ist |
| `fortsetzen --konto paper --bestand-uebernehmen --bestaetigen` | dazu den Bestand des Brokers übernehmen (Split, Trade von Hand), nur ohne laufende Order und nur US-Aktien |
| `order-klaeren --konto paper --id … --ausgefuehrt 40 --kurs 12.30 --bestaetigen` | Ausgang einer unklaren Order eintragen, nachdem du in TWS nachgesehen hast. Kam sie nie an: `--nicht-angekommen` statt Stück und Kurs. Die ID zeigt `status` |
| `freigeben --konto paper --bestaetigen` | Abschaltung aufheben |
| `einzahlung --konto paper --summe 6000 --bestaetigen` | Summe aller Einzahlungen neu setzen, der Kontowert wird der neue Höchststand |

**Ein- und Auszahlungen:** erst das Geld bewegen, dann, sobald es beim Broker
gebucht ist, `einzahlung`. Dazwischen sieht eine Auszahlung wie ein Verlust aus:
Ab 10 % kommt eine Warnung, unter der Grenze schaltet das Konto ab und braucht
nach `einzahlung` noch `freigeben`. Der Befehl setzt die Warnstufen zurück, auch
nach echten Verlusten. Die Abschaltgrenze hängt nur an der Einzahlung.

Der Notfall-Verkauf ändert die Simulation nicht. Sie hält die Aktie weiter, bis
ihre Haltedauer endet. Ihr Verkauf entfällt dann. Läuft beim Notfall-Verkauf
noch ein Kauf derselben Aktie, kann sein Rest danach noch ausgeführt werden.

## Grenzen

- Der Handelskalender (`boersenzeiten.py`) reicht bis Ende 2028. Danach sendet
  der Pilot nichts und meldet das.
- Währungen rechnet der Pilot nicht um. `ibkr-paper` lehnt ein Konto ab, das nicht
  in Dollar geführt wird.
- Ein Notfall-Verkauf in derselben Minute wie der stündliche Lauf kann mit ihm
  kollidieren. Vorher kurz auf die Uhr sehen.
- `HttpPostKanal` sendet einfachen Text per POST. Ob das zum gewählten
  Push-Dienst passt, zeigt `meldung-testen`.

## Was vor dem Start fehlt

- Konto bei Interactive Brokers mit Paper-Konto in Dollar, dazu das Gateway.
- Den Adapter am Gateway messen, die Liste steht in [BROKER.md](BROKER.md).
- Anbieter für Mail und Push.
- Die Karenzzeit von 30 Minuten für verschollene Orders am Paper-Konto messen.
