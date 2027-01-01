# Bereich A – Zwischenstand Betrieb und Datenmodell

Stand: 2027-01-01 (Umsetzungsstand; Beschlüsse vom 2026-12-10 und 2026-12-25) · Verantwortlich: @zaole05-stack · Grundlage: [PLAN.md](PLAN.md)

Dieses Dokument hält fest, was für Bereich A (`core/`, `decision/`, `config/`,
Einstiegspunkt) beschlossen ist, was davon im Code steht und was noch offen ist.
Alles, was andere Bereiche berührt, ist als **Abstimmung nötig** markiert. Das
gilt nach Regel 5 im Plan erst, wenn das Team zugestimmt hat. Bis dahin ist es
ein Vorschlag von A.

**Hinweis zum Stand:** Die PRs zur Umsetzung der Beschlüsse unten (#14–#17,
#22, #23 und #26) sind ohne Review durch eine zweite Person in `main` gemergt,
die meisten am 2026-12-10. Das widerspricht Regel 3 im Plan. B wird gebeten,
sie nachträglich anzusehen. Was dabei auffällt, kommt als eigener PR.

## Stand der Umsetzung

| Beschluss | Im Code | Wo |
|---|---|---|
| 1–3 Testlauf mit eingefrorenen Regeln, Bug-Fix-Protokoll | ja | `core/testrun.py`, `decision/regelwerk.py`, `core/bugfixes.py`, `betrieb.py` |
| 5–6 Betrieb auf dem Laptop, Nachholen „jetzt“ | ja | `betrieb.py lauf`, [BETRIEB.md](BETRIEB.md) |
| 7 Migrationen | ja | `core/storage.py` (`MIGRATIONS`, `PRAGMA user_version`) |
| 8 Backups | ja, OneDrive-Probelauf fehlt | `core/backup.py`, `betrieb.py backup-pruefen` |
| 9–10 Notenschlüssel `confidence`, 0,5 als Standard | nein, Abstimmung offen | `experts/insider.py` setzt weiter 0,6 für die oberste Führung (B) |
| 11 Oberste Führung als eigene Regel | nein | siehe Beschluss 11 |
| 12 `tags` am `Signal` | ja | `core/models.py`. `experts/insider.py` setzt das Handelsmuster, `top_executive` noch nicht |
| 13 Tabelle der Insider-Historie | ja | `insider_trades` (Migration 4), `core/insider_history.py` |
| 14 Historie vor dem Start laden | Befehle da, Laden gehört vor jeden Start | `betrieb.py historie-laden`, `historie-nachladen`, Prüfung mit `startklar` |
| 15 Einstufung routine/opportunistic/unclassified | ja | `core/insider_history.classify_owner`, im Lauf über `betrieb.history_classifier` |
| 16–17 Tag-Filter und Portfolios | ja | `core/testrun.default_portfolios`, `decision/run.py` |

Folge (Stand 2027-01-01): Der Routine-Ausschluss **wirkt im Lauf**. `betrieb lauf`
stuft jedes Insider-Signal beim Scan ein, Haupt- und Schattenportfolio lehnen
`routine` ab, das Kontroll-Portfolio kauft nur diese
(`test_run_sends_routine_buys_only_to_the_control_portfolio`). Voraussetzung ist
die geladene Historie. Fehlen ihr Tage, meldet der Lauf einen Fehler und scannt
erst, wenn sie nachgeladen sind (`history_checked`).

## Beschlossen

### Regeln und Testlauf

1. **Die Regeln stehen vor dem Testlauf fest und bleiben während des Laufs
   unverändert.** Bewertungskriterien kommen aus Studien, nicht aus den eigenen
   Daten. Kriterien an denselben Daten zu suchen, an denen man sie prüft, ist
   Data Snooping.
   *Umgesetzt:* `create_test_run` friert die Einstellungen und die Regeln aus
   dem Code (`decision/regelwerk.code_rules()`) ein. Weichen die Regeln im Code
   später ab, verweigert `run_test_run` die Entscheidung (`CodeRulesChangedError`).
2. **Bug-Fix oder Strategie-Änderung:**
   - Bug-Fix: Der Code tut nicht, was die Regel sagt. Erlaubt, wird aber mit
     Datum und Grund protokolliert.
   - Strategie-Änderung: Die Regel selbst ändert sich. Das beendet den laufenden
     Testlauf und startet einen neuen, die 6 Monate beginnen von vorn.

   *Umgesetzt:* Tabelle `bug_fixes`, Befehle `betrieb bugfix` und
   `betrieb protokoll`. Einträge lassen sich nicht ändern oder löschen.
3. **`Testlauf` wird zentrales Objekt im Datenmodell.** Ein Testlauf hat ID,
   Namen, Besitzer, Start, Ende und ein eingefrorenes Regelwerk (Haltedauer,
   Plätze, Kosten, ETF, erlaubte Tags). Jedes Portfolio, jede Order und jede
   Entscheidung gehört zu genau einem Testlauf. Ein Testlauf enthält das
   Haupt-Portfolio und die Schattenportfolios der Experten. Mehrere Testläufe
   liegen in derselben Datenbank und sind im Dashboard vergleichbar.
   *Umgesetzt:* Tabellen `test_runs` und `run_portfolios`. Das Dashboard zeigt
   Testläufe im eigenen Tab (Offen 7), einen Vergleich nebeneinander noch nicht.
4. **Einzahlungen kommen erst mit echtem Geld.** Im Papiertest gibt es nur das
   Startkapital. Einzahlungen würden die Rendite vom Zeitpunkt abhängig machen
   und eine zeitgewichtete Auswertung sowie identische ETF-Einzahlungen
   erfordern.

### Betrieb

5. **Der Testlauf läuft auf dem Laptop von A.** Verpasstes wird nachgeholt.
6. **Nachholen nach Variante A:** Eine nachgeholte Entscheidung gilt zum
   Zeitpunkt „jetzt“, nicht rückdatiert. So wäre es auch mit echtem Geld.
   Signale, die dabei zu alt geworden sind, fallen weg. Kurse dürfen
   nachträglich aus der Historie geholt werden, denn sie standen zur
   Ausführungszeit fest. Nur die Entscheidung wird nicht rückdatiert.
   *Umgesetzt:* `betrieb lauf`, stündlich über die Windows-Aufgabenplanung
   mit „verpassten Start nachholen“. Anleitung: [BETRIEB.md](BETRIEB.md).
7. **Schema-Änderungen über nummerierte Migrationen** mit `PRAGMA user_version`.
   `connect()` führt die fehlenden Migrationen aus, jede in einer Transaktion.
8. **Backups über `sqlite3`-`conn.backup(...)`**: vor jeder Migration und
   einmal täglich, Ziel ist ein OneDrive-Ordner. Die laufende Datenbank liegt
   **nicht** in OneDrive, sonst drohen Sperrfehler und Konfliktkopien. Der
   geteilte Backup-Ordner dient dem Team zugleich als Lesekopie.

### Signal-Vertrag (`core/models.py`)

9. **`confidence` bekommt einen gemeinsamen Notenschlüssel:** Der Wert ist die
   Wahrscheinlichkeit, dass die Aktie den Vergleichs-ETF über die Haltedauer
   schlägt. Er muss begründet sein, am besten mit einer Studie, und ist nach
   dem Test überprüfbar (Kalibrierung). **Abstimmung nötig** mit B und C.
10. **Bis die Kriterien belegt sind, gilt `confidence = 0,5`** für alle
    Signale, also „keine Information“. Positionen bekommen damit gleich viel
    Geld. Eine Gewichtung nach Potenzial kommt erst, wenn die Werte kalibriert
    sind.
    *Stand im Code:* `experts/insider.py` setzt für die oberste Führung noch
    0,6 (`TOP_EXECUTIVE_CONFIDENCE`), sonst 0,5.
11. **Die Bevorzugung der obersten Führung (CEO, CFO …) wird eine eigene Regel
    im Entscheidungs-Agenten** statt eines höheren `confidence`-Werts.
    **Vorbehalt, inzwischen bestätigt:** Cohen, Malloy & Pomorski (2012) finden
    die besten Informationen bei *nicht leitenden* opportunistischen Insidern
    (geprüft am Arbeitspapier, siehe Offen 1). Die Bevorzugung ist damit nicht
    durch Studien gedeckt.
    *Stand im Code:* Eine eigene Regel gibt es nicht. Die Bevorzugung wirkt
    trotzdem, und zwar über den Umweg aus Beschluss 10: `decide()` reiht
    Kandidaten zuerst nach `confidence`, und 0,6 schlägt 0,5. Ob die
    Bevorzugung bleibt, gehört zu Offen 4.
12. **`Signal` bekommt `tags: frozenset[str]`.** Die erlaubten Tags legt A in
    `core/` fest. Ein unbekannter Tag löst beim Erzeugen des Signals einen
    Fehler aus. Ein Signal trägt höchstens einen der drei Tags zum
    Handelsmuster (Beschluss 15).
    *Umgesetzt in `core/`:* `TAGS` in `core/models.py` mit `top_executive`,
    `routine`, `opportunistic` und `unclassified`.
    **Abstimmung nötig** mit B: `experts/insider.py` setzt künftig den Tag
    statt 0,6. Das steht auch offen im Backtest-Plan von B (Schritt 1).

### Routine-Filter

13. **Insider-Historie als eigene Tabelle in `core/storage.py`**, zunächst nur
    für Insider-Trades. Fonds und Politiker melden andere Daten (Bestände zum
    Quartalsende, Wertspannen). Sie bekommen bei Bedarf eine eigene Tabelle.
    Die Tabelle enthält **alle** Insider-Trades, auch Verkäufe und Käufe unter
    25.000 USD, und erkennt Personen an der Owner-CIK (`rptOwnerCik`), nicht
    am Namen.
    *Umgesetzt:* Tabelle `insider_trades` (Migration 4), Schreiben mit
    `core/insider_history.save_trades`. Nicht zu verwechseln mit der
    gleichnamigen Tabelle der Latenz-Messung in `data/latency.sqlite`.
14. **Die Historie wird vor dem Teststart vollständig geladen** (Weg 1), nicht
    erst bei Bedarf je Signal. Danach ergänzt der laufende Scan sie.
    *Umgesetzt:* `betrieb historie-laden` lädt die Quartalsdatensätze,
    `historie-nachladen` die Tage danach, der Scan ergänzt laufend
    (`betrieb.history_recorder`). Ausgeführt werden muss das Laden vor jedem Start.
15. **Jedes Insider-Kaufsignal bekommt genau einen von drei Tags:**
    `"routine"`, `"opportunistic"` oder `"unclassified"`. Letzterer gilt für
    Insider ohne ausreichende Historie (neue Führungskräfte, junge
    Börsennotierungen, Erstkäufer).
    *Umgesetzt als Funktion:* `core/insider_history.classify_owner` nach der
    Regel von Cohen et al. (Offen 1). Dieselbe Regel nutzt die Latenz-Messung
    (`latency/insider_type.py`), ein Test prüft, dass beide übereinstimmen.
    Im Lauf ruft `betrieb.history_classifier` sie für jedes Signal auf.
16. **Routinekäufe lehnt der Entscheidungs-Agent ab**, nicht der Experte. Er
    speichert den Grund wie bei jedem abgelehnten Signal. So bleiben alle drei
    Gruppen für die Auswertung erhalten.
    *Umsetzung:* als Tag-Filter am Portfolio (`exclude_tags`), nicht als
    feste Regel in `DecisionRules`. Eine feste Regel würde auch das
    Kontroll-Portfolio aus Beschluss 17 leer lassen. Am Filter gescheiterte
    Signale werden mit Grund „Tag-Filter: …“ gespeichert. Auch der Lauf ohne
    Testlauf (`run_decisions`) schließt `routine` aus.
17. **Portfolios werden über Filter definiert** (Experten und Tags), als Teil
    des eingefrorenen Regelwerks eines Testlaufs. Jedes Portfolio ist entweder
    für das Urteil relevant oder dient nur der Beobachtung:

    | Portfolio | Experten | Tags | Zählt für das Urteil? |
    |---|---|---|---|
    | Haupt | alle | ohne `routine` | ja |
    | Schatten Insider | insider | ohne `routine` | ja |
    | Kontrolle Routine | insider | nur `routine` | nein, nur Beobachtung |

    `"unclassified"` läuft im Haupt-Portfolio mit.
    *Umgesetzt:* `core/testrun.default_portfolios`, Spalte
    `counts_for_verdict` in `run_portfolios`. Der Dashboard-Tab „Testläufe“
    kennzeichnet sie, `evaluate` liest die Spalte noch nicht (Offen 10).

## Erledigt seit dem Stand vom 2026-11-26

Diese Punkte standen hier als offen und sind jetzt umgesetzt:

- **Zeitsteuerung (früher Offen 5):** Windows-Aufgabenplanung statt eines
  Schedulers im Python-Prozess. `betrieb lauf` ist idempotent, holt Verpasstes
  nach und schreibt jeden Lauf ins Protokoll (Tabelle `operation_runs`).
- **Protokoll für Bug-Fixes (früher Offen 6):** Tabelle `bug_fixes` mit
  Testlauf, Zeitpunkt, Regel, Grund und Commit. Die Markierung im Verlauf des
  Dashboards fehlt noch (B).
- **Bestehende Datenbanken (früher Offen 9):** Migration 1 nutzt
  `IF NOT EXISTS`. Datenbanken ohne Versionsnummer, etwa `data/demo.sqlite`,
  kommen so ohne Datenverlust auf den aktuellen Stand.
- **Routine-Definition (Teil von früher Offen 10):** aus dem Arbeitspapier
  von Cohen et al. übernommen, siehe Offen 1.

## Offen

Die Punkte sind nach Abhängigkeit geordnet: Was oben steht, entscheidet über
das, was darunter steht. Die Nummern der weggefallenen Punkte (5, 6, 9) bleiben
frei, damit Verweise aus anderen Dokumenten stimmen.

### 1. Haltedauer und Kriterien

**Geprüft:**

- **Cohen, Malloy & Pomorski (2012)**, *Journal of Finance* 67(3), 1009–1043,
  DOI 10.1111/j.1540-6261.2012.01740.x. Geprüft am Arbeitspapier
  ([NBER w16454](https://www.nber.org/papers/w16454)), Einzelheiten in
  [Datencheck-Befunde, Abschnitt 3](plans/2026-11-28-datencheck-befunde.md):
  - Eingestuft wird nur, wer in jedem der drei Vorjahre am offenen Markt
    gehandelt hat (Käufe und Verkäufe). Routine heißt: drei Jahre in Folge im
    selben Kalendermonat. Alle anderen mit dieser Historie sind
    opportunistisch.
  - Eingestuft wird zu Beginn jedes Kalenderjahres, nur mit vergangenen Daten.
  - Opportunistische Käufe bringen im Folgemonat 90 Basispunkte mehr als
    Insider-Trades insgesamt (t = 4,64), Routinekäufe 14 (t = 0,81).
    Zeitraum 1986–2007, **Horizont ein Monat**.
  - Mit der Historie-Bedingung bleibt etwa ein Drittel aller Insider-Trades,
    verschoben zu größeren Firmen.
  - Am besten informiert sind nicht leitende opportunistische Insider.
- **Lakonishok & Lee (2001)**, *Review of Financial Studies* 14(1), 79–111,
  DOI 10.1093/rfs/14.1.79 ([NBER w6656](https://www.nber.org/papers/w6656)):
  Die Vorhersagekraft kommt aus kleinen Firmen, Käufe sagen mehr als Verkäufe.
  Der Renditezeitraum ist **nicht** gegen den Volltext geprüft.

**Folgen:**

- Die **Haltedauer von 91 Tagen** ist durch keine der beiden Studien belegt.
  Cohen et al. messen einen Monat. Offen ist, ob die Haltedauer bleibt,
  begründet wird oder sich ändert. Davon hängen Offen 2 und 3 ab.
- Der **Routine-Filter** ist nach Cohen et al. der wichtigste Filter. Die Regel
  steht im Code (Beschluss 15). Offen ist, wie mit Insidern ohne dreijährige
  Historie umgegangen wird: Das Papier sagt über sie nichts. Die zwei Wege
  stehen in den Datencheck-Befunden, Abschnitt 3. B entscheidet das für den
  Backtest. Live sollte dieselbe Wahl gelten. **Abstimmung nötig** mit B.
- **Kleine Firmen und nur Käufe** sind durch Lakonishok & Lee gedeckt und
  umgesetzt (Börsenwert bis 2 Mrd. USD in `DecisionRules`).
- Die **Bevorzugung der obersten Führung** ist nicht gedeckt (Beschluss 11).

Von der Haltedauer hängen ab:

- **Anzahl Trades.** Käufe in 6 Monaten ≈ Plätze × (182 Tage / Haltedauer).
  Heute (10 Plätze, 91 Tage) sind es höchstens etwa 20 je Portfolio. Mit 20
  Trades lässt sich kaum belastbar zeigen, dass ein Portfolio den ETF schlägt.
- **Testdauer.** Ist die Haltedauer länger als 6 Monate, wird im Test keine
  Position verkauft. Dann muss die Zahl der Plätze steigen, der Test länger
  laufen oder das Urteil auf Buchwerten zum Stichtag beruhen.
- **Bedeutung von `confidence`**, denn sie bezieht sich auf die Haltedauer.

### 2. Plätze und Startkapital – nach Punkt 1

Wenn die Haltedauer lang wird, sind mehr Plätze der Hebel für mehr Trades.
Bei 10.000 Startkapital und 50 Plätzen wären es rund 196 USD je Position. Die
feste Gebühr von 1 USD (`paper_trading/costs.py`) kostet dann für Kauf und
Verkauf zusammen etwa 1 %. Im Papiertest lässt sich das Startkapital einfach erhöhen.
Vorschlag: Plätze so wählen, dass ein Portfolio in 6 Monaten mindestens etwa
50 Käufe erreichen kann, und das Startkapital so, dass die feste Gebühr unter
0,1 % je Order bleibt. An Signalen mangelt es dafür nicht (Offen 4).

Seit dem Beschluss zu Offen 11 ist die Zahl der Trades im Papiertest keine
Messgröße mehr. Plätze und Startkapital gelten jetzt für den Backtest.

### 3. Welche Testläufe es geben soll

**Entfallen** mit dem Beschluss zu Offen 11 vom 2026-12-25. Der Text bleibt zum
Nachlesen stehen.

Das Datenmodell trägt mehrere Testläufe (siehe oben). Offen ist, **was** sich
zwischen ihnen unterscheiden soll. Achtung: Mehrere Regelwerke nebeneinander
zu testen und am Ende das beste zu küren, ist wieder Data Snooping. Bei
20–60 Trades je Lauf sind die Unterschiede größtenteils Zufall. Vorschlag:
Vor dem Start einen Lauf als **Hauptlauf** benennen, der allein nach der
Entscheidungsregel des Konzepts beurteilt wird. Weitere Läufe gelten nur als
Beobachtung. Alle Läufe laufen auf einem Rechner in einer Datenbank, nicht
auf mehreren Laptops: Das ist einfacher, und kein Lauf misst die
Zuverlässigkeit seines Geräts statt der Strategie. **Abstimmung nötig.**

### 4. Signalmenge und Vergabe der Plätze

Früher stand hier der Zweck des EDGAR-Nachlaufs: eine Zählung, ob sich die
Plätze überhaupt füllen. Diese Frage beantwortet schon der Datencheck von B
([Befunde, Abschnitt 1](plans/2026-11-28-datencheck-befunde.md)). Nach den
Insider-Grundregeln gab es 2008 rund 10.200 Signale, 2015 rund 6.500, davon
rund 4.300 mit bekanntem Börsenwert bis 2 Mrd. USD. Das sind etwa 80 Signale
pro Woche im Zielsegment. Noch nicht abgezogen sind der Routine-Filter,
fehlende Kurse und das Höchstalter von 3 Tagen. Selbst wenn davon nur ein
Zehntel übrig bliebe, wären es etwa 8 pro Woche. Bei 10 Plätzen und 91 Tagen
Haltedauer werden im Mittel weniger als 1 Platz pro Woche frei.

Der Backtest-Plan von B schlägt vor, dass der Datencheck die Zählung im
Nachlauf ersetzt (Schritt 0). A übernimmt das.

**Nachtrag 14.12.2026:** Der eigene Nachlauf bleibt trotzdem im Projekt
(`python -m finance_ai.nachlauf`, Entscheidung A). Er war schon gebaut und
liefert, was oben noch nicht abgezogen ist: die Aufteilung in Routine,
opportunistisch und nicht einstufbar, für April bis September 2026. Ergebnis
und Grenzen: [Nachlauf Signalmenge](plans/2026-12-11-nachlauf-signalmenge.md).
Er zählt nur und rechnet keine Rendite. Der Datencheck von B bleibt die
Grundlage für die Frage, ob sich die Plätze füllen.

**Daraus folgt eine neue Frage:** Es gibt viel mehr Kandidaten als freie
Plätze. Welche gekauft werden, entscheidet heute die Reihenfolge in `decide()`:
zuerst `confidence`, dann Zahl der Signale je Aktie, dann das früheste Signal,
zuletzt das Kürzel alphabetisch. Mit `confidence` 0,5 für fast alle Signale
heißt das im Kern: Wer zuerst kommt, wird gekauft. Hinzu kommt der Vorrang der
obersten Führung über 0,6 (Beschluss 11), der nicht durch Studien gedeckt ist.
Die Reihenfolge gehört zum eingefrorenen Regelwerk und muss vor dem Start
begründet sein, am besten mit einer Studie. **Abstimmung nötig** mit B.

### 7. Regeln im Dashboard

Ein Testlauf friert beim Anlegen eine Kopie der Einstellungen und der Regeln im
Code ein. Spätere Änderungen im Dashboard (`core/settings.py`) wirken auf einen
laufenden Testlauf also nicht mehr. Damit ist der Kern dieses Punkts gelöst.

**Umgesetzt am 2027-01-01:** Der Tab „Testläufe“ zeigt je Testlauf die
eingefrorenen Regeln, Abweichungen im Code, die Portfolios mit eingefrorenen
Einstellungen ausgewertet, die letzten Läufe und die Bug-Fixes. Ein Urteil zeigt
er nicht, weil `verdict()` noch der überholten Regel folgt (Offen 11).

Offen bleibt die Übersicht: Sie rechnet mit den aktuellen Einstellungen (ETF,
Startkapital, Kosten, Teststart), nicht mit denen des Testlaufs. Wer im Tab
„Einstellungen“ etwas ändert, ändert also nicht die Entscheidungen, wohl aber
die angezeigte Auswertung des laufenden Tests. Vorschlag: Die Übersicht wertet
einen Testlauf mit seinen eingefrorenen Einstellungen aus. Der Tab
„Einstellungen“ heißt „Vorlage für den nächsten Testlauf“.
**Abstimmung nötig** mit B (`dashboard/`).

### 8. Backup wiederherstellen

Der Test, der ein Backup erzeugt, zurückspielt und den Inhalt vergleicht,
steht in `tests/test_backup.py`. Der Befehl `betrieb backup-pruefen` spielt die
jüngste Kopie in einen Wegwerf-Ordner zurück.

Offen: einmal vor dem Teststart ein echter Probelauf mit der OneDrive-Kopie
(A).

### 10. Routine-Filter: Datenquelle und Auswertung

- **Datenquelle für das Vorab-Laden:** erledigt, `betrieb historie-laden` liest
  die Quartalsdatensätze der SEC mit Owner-CIK in `finance_ai.sqlite`.
- **Owner-CIK im laufenden Scan:** erledigt, `data/form4.py` liest `rptOwnerCik`.
- **Wer stuft ein?** Im Code umgesetzt: Der Experte setzt den Tag, die
  Einstufung reicht ihm `betrieb lauf` als Funktion herein
  (`betrieb.history_classifier`). Der Experte bleibt so ohne Datenbank.
- **Auswertung nach Tags und Beobachtungs-Portfolios:** `run_portfolios`
  speichert, ob ein Portfolio für das Urteil zählt. Der Tab „Testläufe“ zeigt
  beide Arten gekennzeichnet. `evaluation/` und die Übersicht lesen die Spalte
  noch nicht, `evaluate` gibt auch dem Kontroll-Portfolio ein Urteil.
  **Abstimmung nötig** mit B.

### 11. Papiertest über 6 Monate oder Backtest

[WEG-ZUM-ECHTEN-GELD.md](WEG-ZUM-ECHTEN-GELD.md) (PR #24) schlägt vor, den
Papiertest über 6 Monate durch den Backtest mit zurückgehaltenem Zeitraum und
einen kurzen technischen Test auf einem Paper-Konto des Brokers zu ersetzen.
Die Einwandfrist lief bis 2026-12-05 ohne Kommentar ab.

**Beschlossen am 2026-12-25 von A.** A führt das Projekt vorerst allein. Der
Backtest misst die Rendite, der Testlauf auf dem Paper-Konto prüft die Technik.
KONZEPT.md und PLAN.md sind angepasst. Folgen:

- Offen 3 entfällt. Es gibt einen Testlauf für den technischen Test und danach
  einen neuen für das echte Geld.
- Offen 2 richtet sich nicht mehr nach der Zahl der Trades im Papiertest.
- `evaluation/report.py` enthält noch die Entscheidungsregel nach 6 Monaten.
  Sie ist überholt, der Code ist noch nicht angepasst.

### 12. Broker

**Beschlossen am 2026-12-25 von A:** Interactive Brokers über die TWS API. Der
Vergleich mit Trading 212 steht in der Entscheidungsvorlage, Punkt E2
([PR 60](https://github.com/zaole05-stack/finance-AI/pull/60)). Ausschlag gab die eigene Kennung je Order, die unser Journal
braucht und die Trading 212 nicht annimmt.

### Offen auf Konzept-Ebene (Regel 5, gemeinsam)

Vergleichs-ETF, LLM-Budget und die übrigen offenen Punkte aus
[KONZEPT.md](KONZEPT.md) entscheidet das Team gemeinsam. Sie gehören zum
eingefrorenen Regelwerk des Testlaufs und müssen daher vor dem Start feststehen.

## Nächste Schritte für A

Die Umsetzung aus dem Stand vom 2026-11-26 ist bis zum Einstiegsbefehl
erledigt (Migrationen und Backup, Testlauf mit Portfolio-Filtern, `tags`,
Tabelle der Insider-Historie, `betrieb lauf`). Die Zählung im Nachlauf ist
ergänzend gebaut (Offen 4, Nachtrag 14.12.). Es bleibt:

1. **Historie vor dem Start laden (Beschluss 14):** Der Befehl ist da
   (`betrieb historie-laden`). Er gehört vor jeden Start, `startklar` prüft es.
2. **Abstimmung mit B**, gesammelt: Tags statt 0,6 (Beschluss 12), Umgang mit
   Insidern ohne Historie (Offen 1), Reihenfolge der Kandidaten (Offen 4),
   Auswertung der Beobachtungs-Portfolios (Offen 10), Übersicht und Tab
   „Einstellungen“ im Dashboard (Offen 7) und das nachträgliche Review der PRs
   #14–#17, #22, #23 und #26.
3. **Einstufung im Lauf:** erledigt (Beschluss 15).
4. **Regelwerk:** Haltedauer und Plätze festlegen (Offen 1 und 2). Offen 11 und
   der Broker (Offen 12) sind seit dem 25.12.2026 beschlossen.
5. **Vor dem Start:** Probelauf mit der OneDrive-Kopie (Offen 8).
