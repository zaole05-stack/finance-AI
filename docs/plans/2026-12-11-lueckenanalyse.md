# Lückenanalyse und Effizienz – Langfrist-Modus (Insider, 91 Tage)

Stand: 2026-12-11 · Bereich A (@zaole05-stack) · geprüft gegen `main` (`b17cfa3`)

**Nachtrag vom 25.12.2026:** Der Text unten ist der Stand vom 11.12. und bleibt
als Messprotokoll stehen. Die Spalte „Stand“ und die Verweise auf Branches
sind überholt. Der heutige Stand je Befund, geprüft gegen `main` (`f049e3c`):

| # | Stand 25.12. |
|---|---|
| 1 | Entschieden: E1 der [Entscheidungsvorlage](2026-12-16-entscheidungsvorlage.md), das Urteil kommt aus dem Backtest. `verdict()` ist unverändert. |
| 2 | Offen. Gehört zu E5 und E6 der Entscheidungsvorlage. |
| 3 | Gebaut und gemergt: Historie laden (#41), vor dem Teststart nachladen (#54), Scan ergänzt die Historie (#53), CIK der meldenden Person (#49), Einstufung (#51), `startklar` prüft alles (#59). Ob nur opportunistische Käufe zählen, ist E3. |
| 4 | Gemergt (#40). |
| 5 | Gemergt: Signal ohne Kurs bleibt offen (#47, enthält #43), Kursspeicher trennt Störung und unbekannten Ticker (#44). Offen: Ein alter Kurs gilt weiter als aktuell. |
| 6 | Gemergt: Lücke vor dem Feed aus den Tagesindizes füllen (#55), gescheiterte Abrufe stehen als Fehler im Protokoll (#58). |
| 7 | Offen, E8 der Entscheidungsvorlage. |
| 7a | Offen, E7 der Entscheidungsvorlage. |
| 8 | Backups gemergt (#39). Nachgeprüft am 01.01.2027: `IncompleteRead` ist behandelt, und `build_signals` zählt Meldungen außerhalb des Zeitraums. Neue Befunde stehen in der [Notiz der Nachtschicht](2027-01-01-nachtschicht.md). |
| E1–E3 | Offen. `ensure` lädt weiter `period="max"`, der Kursspeicher läuft nicht mit WAL. |
| E4 | Gemergt (#39): 7 Tageskopien, davor eine je Woche. |
| E5 | Gemergt: Workflow mit `pytest` bei jedem Pull Request (#52, #62). `ruff` fehlt weiter. |
| P1 | Seither ist kein PR mit Review gemergt. Gehört zu E12 der Entscheidungsvorlage. |
| P2 | Entschieden mit E1. |
| P3 | Broker entschieden (E2, Interactive Brokers). Broker-Schicht (#71), Pilot (#73) und der Adapter für das Paper-Konto (#76, Befunde aus dem Review in #77) sind gemergt. Offen: Am echten Gateway lief der Adapter noch nie, das Paper-Konto fehlt (siehe `docs/BROKER.md`). Stand der Zeile: `main` (`d949472`). |

Was in `docs/BEREICH-A.md` schon als offen steht, wiederholt dieses Papier
nicht. Es verweist darauf und ergänzt Belege. Jeder Befund nennt, ob er
gemessen, im Code nachgelesen oder gerechnet ist. Annahmen sind als solche
markiert.

## Reihenfolge nach Gewicht

| # | Befund | Art | Wer | Stand |
|---|---|---|---|---|
| 1 | Das Urteil nach 6 Monaten ist statistisch nahe am Münzwurf | gerechnet | A + B | offen, Entscheidung |
| 2 | Alle Einstiege fallen vermutlich auf wenige Tage | Code und Zählung, Schluss | A | offen, Regeländerung |
| 3 | Der Routine-Ausschluss wirkt im Betrieb nicht | Code | A + B | Lader und Prüfung beim Anlegen gebaut, Rest offen |
| 4 | Aktiensplits verfälschen den Depotwert | Code + gemessen | A | offen |
| 5 | Vorübergehende Störung wird zur endgültigen Ablehnung | Code + gemessen | A | vier Fälle behoben, nicht gemergt |
| 6 | Der Scan kann an vollen Tagen Meldungen verlieren | gemessen | A + B | offen |
| 7 | Börsenwert im Betrieb und im Backtest aus zwei Quellen | Code | A | offen |
| 7a | Betrieb entscheidet über ein Signal einmal, der Backtest drei Tage lang | Code, Schluss | A + B | offen, Regelfrage |
| 8 | Kleinere Lücken | Code | A, B | offen |
| E1–E5 | Effizienz | Code + gemessen | A, B | offen |
| P1–P3 | Arbeitsweise | gemessen | Team | offen |

## 1. Das Urteil nach 6 Monaten ist nahe am Münzwurf

**Code.** `evaluation/report.py:117` vergleicht nur zwei Zahlen: Depotrendite
und ETF-Rendite. Ab 5 Prozentpunkten Vorsprung heißt es „echtes Geld“, unter
0 „Stopp“ (`GO_LIVE_MARGIN`, Zeile 30). Die Streuung der Trades geht nicht
ein.

**Rechnung.** 10 Plätze, 91 Tage Haltedauer, 182 Tage Testlauf: Das sind
etwa 20 Trades. Der Mehrertrag des Depots streut dann mit σ / √10 · √2, wenn
σ die Streuung des Mehrertrags eines einzelnen Trades über 91 Tage ist.

**σ, grob gemessen.** Im Tageskurs-Speicher (alle Firmen mit Insider-Käufen,
2012–2022, ohne Börsenwert-Grenze, 81.062 Fenster von 63 Handelstagen gegen
IWM) streut der Mehrertrag einer einzelnen Aktie mit 24 %, wenn man die
äußersten 1 % auf jeder Seite kappt. Ohne Kappung ist die Zahl wegen
einzelner Ausreißer unbrauchbar. Das schlechteste Prozent liegt unter −62 %,
das beste über +114 %. Die Messung hängt an keinem Signal und keiner Regel.
Nebenwerte unter 2 Mrd. USD streuen eher stärker. Ich rechne deshalb mit 20,
30 und 40 %. Den genauen Wert für die Strategie liefert der Backtest von B.

**Weitere Annahmen.** Als Größe eines echten
Vorteils nehme ich 5,4 Prozentpunkte in 6 Monaten. Das sind die 90
Basispunkte pro Monat aus Cohen, Malloy & Pomorski (2012), flach auf 6 Monate
hochgerechnet. Das ist großzügig: Die Studie misst nur den Folgemonat, und
sie vergleicht mit allen Insider-Trades, nicht mit einem ETF. Die Trades
gelten als unabhängig. Auch das ist großzügig (siehe Befund 2).

| σ je Trade | Streuung des Depots | „Echtes Geld“ ohne jeden Vorteil | „Stopp“ trotz Vorteil | „Echtes Geld“ mit Vorteil |
|---|---|---|---|---|
| 20 % | 8,9 Punkte | 29 % | 27 % | 52 % |
| 30 % | 13,4 Punkte | 36 % | 34 % | 51 % |
| 40 % | 17,9 Punkte | 39 % | 38 % | 51 % |

Lesart für σ = 30 %: Eine Strategie ohne jeden Vorteil bekommt in gut einem
Drittel der Fälle die Freigabe für echtes Geld. Eine Strategie mit Vorteil
wird in einem Drittel der Fälle gestoppt.

**Wie viele Trades nötig wären.** Für 80 % Entdeckungswahrscheinlichkeit bei
5 % Irrtumsrate (zweiseitig) und einem Vorteil von 2,7 Punkten je 91 Tage:
n = (1,96 + 0,84)² · σ² / 0,027². Das sind 431 Trades bei σ = 20 %, 969 bei
30 % und 1.723 bei 40 %. Der Papiertest liefert 20.

**Folge.** Der Papiertest kann die Frage „schlägt die Strategie den ETF?“
nicht beantworten, egal wie sauber er läuft. Das stützt Offen 11 in
`BEREICH-A.md` (Backtest statt 6 Monate Papiertest). Der Papiertest taugt
als technischer Probelauf, nicht als Beweis.

**Was schon da ist.** Der Backtest-Plan von B hat das richtige Werkzeug:
Kriterium 2 prüft den mittleren Vorsprung je Einzelsignal mit einem
Block-Bootstrap nach Kalendermonat. Dort gibt es genug Signale. Die Zählung
für 2026 findet rund 50 pro Woche im Zielsegment, also etwa 2.600 im Jahr.
Das 10-Plätze-Depot nutzt davon 40 im Jahr.

**Vorschlag.**
- Das Urteil kommt aus dem Backtest. Der Papiertest bekommt in `verdict()`
  nur noch technische Kriterien, oder er weist die Unsicherheit mit aus.
- σ aus dem Backtest ablesen (B) und die Tabelle oben mit dem echten Wert
  neu rechnen, bevor das Team über Offen 11 entscheidet.

Quelle: Cohen, L., Malloy, C., Pomorski, L. (2012). Decoding Inside
Information. *Journal of Finance* 67(3), 1009–1043.

## 2. Alle Einstiege fallen vermutlich auf wenige Tage

**Code.** `decision/agent.py` kauft, solange Plätze frei sind. Eine Grenze
je Tag oder Woche gibt es nicht.

**Gemessen.** Die Zählung für April bis September 2026 findet für das
Haupt-Portfolio im Median 46 Signale pro Woche (Mittel 50,6) aus im Median
34 verschiedenen Aktien (Mittel 36,8). Die schwächste Woche hat 13 Signale
aus 11 Aktien. Jede Woche bringt also mehr Aktien, als Plätze da sind.

**Schluss daraus, nicht gemessen.** Die 10 Plätze sind innerhalb weniger
Tage voll. Nach 91 Tagen werden alle fast gleichzeitig frei und wieder
gefüllt. Tageswerte habe ich nicht ausgewertet. Ablehnungen wegen Kurs über
dem Budget oder Alter über 3 Tagen sind in der Zählung nicht abgezogen.

**Folge.**
- Das Ergebnis hängt an wenigen Markttagen. Die 20 Trades sind keine 20
  unabhängigen Versuche. Die Rechnung in Befund 1 ist deshalb noch zu
  freundlich.
- Welche Aktien gekauft werden, entscheidet die Reihenfolge der Meldungen in
  den ersten Stunden. `BEREICH-A.md` (Offen 4) nennt das schon: „wer zuerst
  kommt“. Dazu rückt die Konfidenz 0,6 Vorstände nach vorn, obwohl Beschluss
  10 und 11 das abschaffen wollen.

**Vorschlag.** Gestaffelter Einstieg, zum Beispiel höchstens ein neuer Kauf
je Handelstag. Dann verteilen sich die Einstiege über zwei Wochen und die
Ausstiege ebenso. Das ist eine Regeländerung. Sie gehört vor das Einfrieren
und in den Backtest von B, sonst misst der Backtest eine andere Strategie
als der Betrieb.

## 3. Der Routine-Ausschluss wirkt im Betrieb nicht

Steht in `BEREICH-A.md` (Beschluss 13–15, Offen 10). Neu seit heute:

- Der Ladebefehl `betrieb historie-laden` ist gebaut (Branch
  `feat/historie-laden`, nicht gemergt). Die Historie 2023q1–2026q3 ist damit
  einmal echt geladen worden, rund 533.000 Zeilen.
- Die Zählung zeigt, wie wenig die Regel greift. Von 1.369 Signalen im
  Zielsegment (April bis September 2026) sind 59 Routine (4 %), 123
  opportunistisch (9 %) und 1.187 nicht einstufbar (87 %). Die Historie
  deckt dabei die drei Vorjahre ab, die die Regel braucht. Der Ausschluss
  nimmt also 4 % der Signale weg. Das Haupt-Portfolio kauft zu neun Zehnteln
  Insider ohne Vorgeschichte. Der Befund aus dem Paper gilt für die
  opportunistischen Käufe. Das sind hier knapp 5 pro Woche. Ob das
  Haupt-Portfolio sie bevorzugen soll, ist eine Regelfrage für das Team und
  für den Backtest.
- Gebaut (Branch `feat/testlauf-historie-pruefen`, `95575d6`, baut auf
  `feat/historie-laden` auf, nicht gemergt): `testlauf-anlegen` bricht ab,
  solange der Historie Quartale der drei Vorjahre fehlen. `--ohne-historie`
  legt den Testlauf trotzdem an. Der Testlauf selbst merkt sich nicht, dass
  er ohne Historie gestartet wurde. Das steht nur in der Ausgabe des Befehls.
- Offen bleibt das Loch am aktuellen Rand. Die SEC veröffentlicht den
  Quartalsdatensatz erst nach Quartalsende. Trades ab Oktober 2026 fehlen
  bis Januar. Der stündliche Scan müsste die Historie selbst fortschreiben.
  Dafür fehlt die CIK des Insiders in `data/form4.py` (Bereich B).
- Der Lader speichert nur Käufe und Verkäufe (Codes P und S). Beschluss 13
  sagt „alle Insider-Trades“. Für die Regel aus dem Paper reichen P und S.
  Das Team sollte den Beschluss entsprechend fassen oder den Lader öffnen
  (`codes=` ist vorhanden).

## 4. Aktiensplits verfälschen den Depotwert

**Code.** `paper_trading/account.py:129` rechnet Stückzahl mal letzter Kurs.
Die Stückzahl steht seit dem Kauf fest. Die Stundenkurse kommen mit
`auto_adjust=True` (`paper_trading/market_data.py:62`). Nach einem Split
liefert Yahoo den neuen Kurs, die Stückzahl bleibt die alte. Außerhalb des
Backtests kennt kein Modul Splits.

**Gemessen.** Im Tageskurs-Speicher des Backtests (`prices_daily.sqlite`,
2012–2022): 798 Splits in 19.995 Ticker-Jahren. Das sind 4 % pro Jahr und
etwa 1 % je 91 Tage Haltedauer. Die Hälfte (400) sind Reverse-Splits.

**Folge.** Bei 20 Trades trifft es mit etwa 18 % Wahrscheinlichkeit
mindestens eine Position (1 − 0,99²⁰). Ein Split 2:1 lässt eine Position
scheinbar um 50 % fallen. Bei 10 Plätzen sind das 5 Punkte Depotrendite, so
viel wie die ganze Schwelle für „echtes Geld“. Ein Reverse-Split 1:10 wirkt
wie +900 %.

**Vorschlag.** Beim Bewerten die Stückzahl mit den Split-Faktoren seit dem
Kauf anpassen. Die Faktoren liefert Yahoo, `paper_trading/daily_prices.py`
liest sie schon. Als Sofortmaßnahme reicht ein Fehler im Protokoll, sobald
für einen gehaltenen Ticker ein Split vorliegt.

## 5. Vorübergehende Störung wird zur endgültigen Ablehnung

Eine Entscheidung in `decisions` ist endgültig. Ein abgelehntes Signal wird
nie wieder geprüft. Das ist richtig für Ablehnungen nach Regel. Es ist
falsch, wenn nur ein Abruf gescheitert ist.

| Fall | Vorher | Stand |
|---|---|---|
| Yahoo ist beim Abruf des Börsenwerts gestört | „Börsenwert unbekannt“, endgültig | behoben, `fix/boersenwert-netzfehler` (`5e8ae8c`, `a2a0fc2`) |
| Yahoo liefert für alle Ticker leere Kurse | jedes Signal der Stunde „kein aktueller Kurs“, endgültig | behoben, gleicher Branch (`b2d87c1`) |
| Yahoo liefert für einen einzelnen Ticker keine Kurse | „kein aktueller Kurs“, endgültig | behoben, `fix/signal-ohne-kurs` (`85fdb09`, `13281ed`), baut auf `fix/boersenwert-netzfehler` auf |
| Yahoo antwortet beim ersten Laden der Tageskurse nicht | Ticker gilt im Kursspeicher für immer als „ohne Kurse“ | behoben in `fix/kursspeicher-leerer-abruf` (`d3508da`), geteilte Datei A + B |
| Nur der Vergleichs-ETF hat keine Kurse | Lauf entscheidet trotzdem | neu: Der Lauf entscheidet in dieser Stunde nichts, auch keine fälligen Verkäufe. Folge von `b2d87c1`, nicht nachgestellt |

**Gemessen** (yfinance 1.8.0): Ein unbekannter Ticker gibt `None` zurück,
eine tote Verbindung wirft `ConnectionError`. Der alte Code machte aus beidem
„unbekannt“. Die Art der Ausnahme trennt Störung und Ticker aber nicht: Bei
TSMWF und CYBN wirft der Abruf jedes Mal, auch wenn Yahoo gesund ist
(`KeyError`, `TypeError`). Eine nachgestellte Antwort mit HTTP 401 wirft
ebenfalls `KeyError`.

**Der Börsenwert-Fix in zwei Schritten.** Die erste Fassung (`5e8ae8c`) hielt
jede Ausnahme für eine Störung. Ein Signal für TSMWF wäre drei Tage offen
geblieben, und bis zu 72 Stundenläufe hätten als gescheitert gegolten. Das
hat das Gegenlesen gefunden. Die zweite Fassung (`a2a0fc2`) fragt nach einer
Ausnahme den Börsenwert von AAPL ab. Antwortet Yahoo dort nicht, ist es eine
Störung und das Signal bleibt offen. Antwortet es, wird der Ticker einmal
nachgefragt und gilt sonst als „Börsenwert unbekannt“, wie auf `main`.
Außerdem schluckt yfinance bei diesem Abruf keine Fehler mehr. Vorher wurde
aus einem gescheiterten Abruf der Aktienzahl still „unbekannt“.

Was bleibt:
- Trifft eine Störung nur einzelne Ticker und AAPL nicht, wird das Signal
  nach zwei Versuchen endgültig abgelehnt.
- AAPL steht fest im Code. Liefert Yahoo dort einmal keinen Wert, gilt jede
  Ausnahme als Störung. Das Signal bleibt dann offen, statt falsch abgelehnt
  zu werden.
- Ein Ticker mit Ausnahme kostet zwei Abrufe mehr.

**Der Fall ohne Kurs** (`85fdb09`, `13281ed`). Ein Signal ohne Kurs bleibt offen, bis es
das Höchstalter von 3 Tagen überschreitet. Dann lautet der Grund „Signal
älter als 3 Tage, bis dahin kein Kurs“. Das kostet höchstens 72 zusätzliche
Kursabrufe je Signal. Mit Börsenwert-Grenze kommt je Stunde ein Abruf des
Börsenwerts dazu. Der Lauf gilt dabei als gelungen. Die Ticker stehen wie
bisher unter „ohne Kurs“ im Protokoll.

Die erste Fassung (`85fdb09`) hatte einen Fehler, den das Gegenlesen fand:
Das Höchstalter hing am jüngsten Signal zum Ticker. Kam alle zwei Tage ein
neues Signal dazu, blieben alle offen. Nachgestellt über 14 Tage: 7 offene
Signale, das älteste 14 Tage alt. Bekam der Ticker dann Kurse, schlug er mit
7 Signalen einen frischen Ticker mit 2. Die zweite Fassung (`13281ed`) lässt
wartende Signale einzeln verfallen. Im selben Lauf bleibt 1 Signal offen.
Das gilt jetzt auch für das Warten auf den Börsenwert.

Was bleibt: „Kein aktueller Kurs“ heißt im Code „gar kein Kurs im Speicher“
(`paper_trading/market_data.py:128`). Ein Kurs von vor fünf Tagen gilt als
aktuell. Nachgestellt mit 9 Tage alten Kursen und leerer Antwort von Yahoo:
Der Lauf kauft zum alten Kurs und gilt als gelungen. Das Warten greift also
nur bei Tickern, die noch nie Kurse hatten. Wie alt ein Kurs sein darf, ist
eine neue Regel und damit eine Entscheidung für das Team.

**Der Kursspeicher.** `DailyPriceStore.ensure` merkt sich jeden Ticker
nach dem ersten Abruf, auch mit 0 Kursen (`paper_trading/daily_prices.py:161`).
yfinance schluckt eine Zeitüberschreitung und gibt eine leere Tabelle zurück.
In der Zählung traf das QTTB: Zeitüberschreitung um 00:14 Uhr, Eintrag mit 0
Kursen. Ein Abruf zwölf Minuten später lieferte Kurse seit 2018. Der Backtest
hätte die Firma still als „ohne Kurs“ geführt. Wie oft das vorkommt: Von
2.337 Tickern, die der Speicher als „ohne Kurse“ führt, habe ich 40 zufällig
neu abgefragt. Keiner hatte Kurse. Der Fehler ist also selten (bei 0 von 40
unter etwa 8 %), aber er ist nicht sichtbar.

Die erste Fassung des Fixes (`477d7cd`) fragte bei einer leeren Antwort nach.
Das Gegenlesen zeigte zwei Schwächen: yfinance beantwortet die Nachfrage bei
HTTP-Fehlern aus seinem Zwischenspeicher, und jeder wirklich unbekannte
Ticker kostete zwei Sekunden. Die jetzige Fassung (`d3508da`) schaltet für
den Abruf das Schlucken der Fehler ab. Yahoos eindeutige Antwort „Ticker gibt
es nicht“ (`YFTickerMissingError`, `YFInvalidPeriodError`, HTTP 404) ergibt
sofort eine leere Liste, ohne Wartezeit. Alles andere wird dreimal
wiederholt und ist dann ein Fehler. Der Speicher merkt sich den Ticker in
dem Fall nicht. Geprüft an 30 zufälligen Tickern ohne Kurse: 29-mal
`YFTzMissingError`, einmal `YFInvalidPeriodError`. Bestehende falsche
Einträge heilt der Fix nicht. Offen bleibt, ob Yahoo bei einer Störung auch
einmal HTTP 404 liefert. Gesehen habe ich das nicht.

**Hinweis.** Nach dem Fix gilt ein Lauf mit gescheitertem Börsenwert-Abruf
als nicht gelungen (Fehlertext im Protokoll). Das ist gewollt, aber eine
Verhaltensänderung. Die eingefrorenen Regeln (`code_rules()`) ändern sich
nicht.

## 6. Der Scan kann an vollen Tagen Meldungen verlieren

**Code.** Der Feed-Abruf liest höchstens 30 Seiten zu 100 Einträgen
(`data/sec_edgar.py:39`). Reicht das nicht bis zum letzten Scan zurück, gibt
es nur eine Warnung im Log (Zeile 278). Das Scan-Fenster rückt trotzdem vor.
Die Tagesindizes springen nur ein, wenn die Lücke größer als ein Tag ist
(`betrieb.py:212`).

**Gemessen am echten Feed** (2026-12-11, 00:10 Uhr): Die Seite ab Eintrag
2.900 enthielt 58 Form 4, 37 Formulare 424B2 und 5 andere. Der Filter
`type=4` der SEC passt also auf alles, was mit „4“ beginnt. Die 3.000
Einträge teilt sich Form 4 mit anderen Formularen. In dieser Nacht reichten
sie etwa 29 Stunden zurück.

**Gemessen an den Quartalsdaten** (2026q2 und q3, 127 Meldetage, 84.693
Form 4 und 4/A): Median 559 Meldungen pro Tag, Maximum 2.151. Im Feed steht
jede Meldung einmal je beteiligter Stelle (Firma und jeder Insider). Damit
gerechnet: Median 1.138 Einträge pro Tag, Maximum 4.410. An 4 von 127 Tagen
über 3.000, an 43 Tagen über 1.500. Die Zählung je beteiligter Stelle ist
aus den Daten abgeleitet, nicht am Feed nachgezählt.

**Folge.** War der Laptop weniger als einen Tag aus und fiel ein voller Tag
in die Lücke, fehlen Meldungen dauerhaft. Der Lauf meldet „gelungen“.

**Vorschlag.**
- `scan_recent` meldet zurück, ob der Feed bis `since` gereicht hat (B).
- Hat er nicht gereicht, liest `edgar_scan` die Tagesindizes der betroffenen
  Tage, auch bei Lücken unter einem Tag (A). Für den laufenden Tag gibt es
  noch keinen Index. Dann schreibt der Lauf einen Fehler ins Protokoll, statt
  zu schweigen.
- Der Kommentar in `betrieb.py:204` („einige hundert Meldungen“) stimmt nicht
  mehr.

## 7. Börsenwert aus zwei Quellen

Im Betrieb kommt der Börsenwert von Yahoo (`fast_info`). Im Backtest rechnet
B ihn aus der Aktienzahl der SEC und dem damaligen, nicht bereinigten Kurs.
An der Grenze von 2 Mrd. USD landen dieselben Firmen je nach Quelle im
Segment oder draußen. Der Backtest misst dann nicht genau die Strategie, die
im Betrieb läuft.

**Gemessen.** Mit der Rechnung des Backtests bleibt der Börsenwert bei 536
von 2.580 Signalen unbekannt (21 %, April bis September 2026). Nach dem Code
(`evaluation/backtest.py:214`) fehlt dann fast immer die Aktienzahl in den
SEC-Daten. Im Betrieb entscheidet über diese Signale Yahoo. Ein Fünftel der
Signale behandeln Backtest und Betrieb also verschieden, noch bevor es um die
Grenze geht.

**Vorschlag.** Im Betrieb dieselbe Rechnung wie im Backtest nutzen
(`data/sec_company.py`), Yahoo nur als Ersatz. Oder umgekehrt festlegen, dass
ein unbekannter Börsenwert in beiden Fällen zur Ablehnung führt. Das Team
muss eine der beiden Fassungen wählen, bevor die Regeln einfrieren.

## 7a. Betrieb entscheidet einmal, der Backtest drei Tage lang

**Code.** Im Betrieb ist jede Ablehnung endgültig, auch „kein freier Platz“
(`core/storage.py:454`: Ein Signal mit Eintrag in `decisions` wird nie wieder
vorgelegt). Der Backtest merkt sich keine Ablehnungen. Er legt `decide()` an
jedem Handelstag alle Signale der letzten 3 Tage neu vor
(`evaluation/measure.py:378`).

**Schluss, nicht gemessen.** Wird ein Platz frei, wählt der Betrieb unter den
Signalen dieser einen Stunde. Der Backtest wählt unter den Signalen von drei
Tagen. Bei gleicher Konfidenz gewinnt dort die Aktie mit den meisten
Signalen, danach das älteste Signal. Der Backtest kauft also häufiger Aktien
mit mehreren Insider-Käufen und ältere Signale. Beide messen damit nicht
dieselbe Auswahl. Wie stark das die Rendite verschiebt, ist offen.

**Vorschlag.** Das Team legt eine Fassung fest, bevor die Regeln einfrieren.
Entweder bleibt „kein freier Platz“ auch im Betrieb offen, bis das Signal zu
alt ist. Oder der Backtest merkt sich Ablehnungen wie der Betrieb.

## 8. Kleinere Lücken

- Das Ende des Testlaufs kommt nicht von selbst. `testlauf-beenden` muss von
  Hand laufen. Ein vergessenes Ende verlängert den Testlauf still.
- `counts_for_verdict` wird gespeichert (`core/testrun.py:49`), aber von
  keiner Auswertung gelesen. Schatten- und Kontrolldepot sind damit nur über
  ihren Namen vom Hauptdepot zu unterscheiden (Bereich B).
- `EdgarClient` wiederholt einen abgebrochenen Download
  (`IncompleteRead`) nicht (Bereich B).
- `build_signals` im Backtest lässt Meldungen nach dem 2026-09-30 still weg
  (Bereich B).
- Backups haben keine Aufbewahrungsregel (siehe E4).

## Effizienz

### E1. Kursabruf je Stunde

`download_recent_prices` lädt jede Stunde für jeden verfolgten Ticker die
Stundenkurse der letzten 7 Tage neu, einen Abruf je Ticker
(`decision/run.py:116`). Neu ist davon jeweils eine Stunde.

**Vorschlag.** Nur ab dem letzten gespeicherten Balken laden, mit einem Tag
Überlappung. Mehrere Ticker in einem Abruf bündeln. Weniger Abrufe heißt
auch: seltener leere Antworten von Yahoo, also seltener Befund 5.

### E2. Tageskurse immer in voller Länge

`DailyPriceStore.ensure` lädt für jeden Ticker die ganze Kursgeschichte
(`period="max"`). Der Speicher ist 1,4 GB groß. Die Zählung für zwei Quartale
brauchte 27 Minuten und lud dabei 720 Ticker neu in voller Länge, obwohl sie
ein halbes Jahr Kurse braucht.

Der Speicher läuft im Journal-Modus `delete`. Ein langer Leser sperrt den
Schreiber. Das habe ich heute Nacht selbst ausgelöst: Eine Auswertung von 17
Sekunden ließ zwei Kursabrufe der laufenden Zählung scheitern (NTB, CNTB).

**Vorschlag.** `ensure` bekommt einen Zeitraum. Der Speicher wechselt auf
WAL. Geteilte Datei von A und B.

### E3. Drei Leser für denselben SEC-Datensatz

`data/sec_insider_datasets.py` (B, Backtest), `latency/insider_history.py`
(Latenz-Messung, mit eigenem Download ohne den gemeinsamen `EdgarClient`)
und `data/sec_insider_history.py` (Historie, Branch `feat/historie-laden`)
lesen dieselben Quartals-Zips. Drei Parser heißen drei Stellen für
denselben Fehler.

**Vorschlag.** Ein Parser, drei dünne Abnehmer. Sinnvoll erst nach dem
Ende der Latenz-Messung, weil deren Code bis dahin eingefroren ist.

### E4. Backups wachsen ohne Grenze

`core/backup.py` schreibt täglich eine volle Kopie und löscht nie. Heute ist
die Datenbank klein. Mit der Historie aus Befund 3 wächst sie um 123 MB.
182 Tage ergeben dann rund 22 GB im OneDrive-Ordner.

**Vorschlag.** Zwei Schritte, beide vor dem Mergen von `feat/historie-laden`
zu entscheiden:
- Die Historie in eine eigene Datei legen. Sie ist aus den SEC-Daten jederzeit
  neu ladbar und braucht kein Backup.
- Aufbewahrung: 7 Tageskopien, danach eine je Woche.

### E5. Kein automatischer Testlauf bei Pull Requests

Es gibt kein `.github/workflows`. `ruff` steht nicht in den
Entwicklungs-Abhängigkeiten (`pyproject.toml`: nur `pytest`). Die Tests
laufen in etwa 65 Sekunden (gut 500 Tests ohne Netz).

**Vorschlag.** Ein Workflow, der bei jedem Pull Request `pytest` ohne
Netz-Tests startet. Das nimmt der zweiten Person beim Review die Frage ab,
ob die Tests laufen.

## Arbeitsweise

- **P1.** Regel 3 im Plan verlangt ein Review durch die zweite Person.
  Keiner der 31 gemergten Pull Requests trägt in GitHub ein Review (Abfrage
  vom 2026-12-11). Entweder findet das Review woanders statt, dann sollte es
  sichtbar werden. Oder die Regel gilt nicht, dann sollte der Plan das sagen.
  Für `evaluation/` und `decision/` ist ein ungeprüfter Fehler teuer: Er
  verfälscht das Urteil.
- **P2.** `WEG-ZUM-ECHTEN-GELD.md` und `KONZEPT.md`/`PLAN.md` beschreiben
  zwei verschiedene Wege zum Urteil (Offen 11). Befund 1 liefert die Zahlen
  für die Entscheidung.
- **P3.** Alles, was vom Broker abhängt, wartet auf Issue #25.

## Vorgeschlagene Reihenfolge

1. Entscheidung im Team zu Befund 1 und P2. Davon hängt ab, wofür der
   Papiertest noch da ist.
2. Vor dem Einfrieren der Regeln: Befund 2 (gestaffelter Einstieg), Befund 7
   (eine Quelle für den Börsenwert), Befund 7a (einmal oder drei Tage lang
   entscheiden), Beschluss 9–11.
3. Vor dem Start des Betriebs: Befund 6 (Scan-Lücke, braucht zuerst die
   Rückmeldung aus `scan_recent` in Bereich B), Befund 4 (Splits), E4
   (Backups). Befund 3 (Historie erzwingen) und der letzte Fall aus Befund 5
   sind gebaut und warten auf das Review.
4. Ohne Termin: E1–E3, E5.

## Womit gemessen wurde

- Form 4 pro Tag: `data/raw/2026q2_form345.zip`, `2026q3_form345.zip`.
- Feed: zwei Seiten von `getcurrent` (Start 0 und 2.900), nur gezählt.
- Splits: `data/prices_daily.sqlite`, Spalte `split`, 2012–2022.
- Streuung σ: derselbe Speicher, `adj_close`, nicht überlappende Fenster von
  63 Handelstagen, IWM einmal von Yahoo geladen.
- yfinance: je ein Abruf mit unbekanntem Ticker und mit toter Verbindung.
  Börsenwert live für AAPL, IWM, TSMWF, CYBN, ZZZZQQ, AAI, QTTB. Antworten
  mit HTTP 500, 503 und 401 nachgestellt, ohne Netz.
- Zählung: `python -m finance_ai.nachlauf` für 2026q2 und q3, Branch
  `feat/nachlauf-signalmenge`. Ergebnis in
  `docs/plans/2026-12-11-nachlauf-signalmenge.md` auf diesem Branch. Reine
  Zählung, keine Rendite.
- Kursspeicher: 40 zufällige von 2.337 Tickern mit 0 Kursen neu abgefragt,
  dazu IWM als Kontrolle.
- Reviews: `gh pr list --state merged`.
- Tests auf `fix/boersenwert-netzfehler`: 536 bestanden, 7 abgewählt
  (Netz-Tests). Auf `fix/kursspeicher-leerer-abruf`: 528 bestanden,
  8 abgewählt.
- Zwei unabhängige Gegenlesen der Branches durch Subagenten. Ihre Befunde
  sind in Befund 2 und 5 und in den Branches eingearbeitet.
