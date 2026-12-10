# 7 · Studien zu unseren Experten

[Zurück zur Übersicht](README.md)

## Insider-Experte

### Seyhun (1986): Insider verdienen, Nachahmer kaum

- **Quelle:** H. Nejat Seyhun, „Insiders' Profits, Costs of Trading, and Market
  Efficiency“, *Journal of Financial Economics* 16(2), 189–212.
  [doi:10.1016/0304-405X(86)90060-7](https://doi.org/10.1016/0304-405X(86)90060-7)
- **Kernaussage:** Nach gemeldeten Insider-Trades gibt es Überrenditen. Wer
  die Trades nach der Veröffentlichung nachahmt, verliert sie nach Handelskosten
  und Verzögerung aber weitgehend.
- **Für uns:** Bestätigt den Small-Cap-Fokus, warnt aber vor den Kosten.

### Lakonishok und Lee (2001): Käufe zählen, Verkäufe kaum

- **Quelle:** Josef Lakonishok, Inmoo Lee, „Are Insider Trades Informative?“,
  *Review of Financial Studies* 14(1), 79–111.
  [doi:10.1093/rfs/14.1.79](https://doi.org/10.1093/rfs/14.1.79)
- **Kernaussage:** Insider-**Käufe** sagen Renditen voraus, Verkäufe kaum
  (verkauft wird oft aus privaten Gründen). Die Vorhersagekraft kommt aus
  kleinen Firmen. Stichprobe: NYSE, AMEX und Nasdaq, 1975 bis 1995.
- **Für uns:** Deckt die Konzentration auf Käufe und kleine Firmen. Den
  Renditezeitraum der Studie haben wir noch nicht im Volltext geprüft (siehe
  [BEREICH-A.md](../BEREICH-A.md), Offen, Punkt 1). Ob eine Verzögerung von
  Minuten oder Stunden schadet, lässt sich daraus nicht ableiten; das misst die
  Latenz-Messung.

### Cohen, Malloy und Pomorski (2012): Routine gegen Gelegenheit

- **Quelle:** Lauren Cohen, Christopher Malloy, Lukasz Pomorski, „Decoding Inside
  Information“, *Journal of Finance* 67(3), 1009–1043.
  [doi:10.1111/j.1540-6261.2012.01740.x](https://doi.org/10.1111/j.1540-6261.2012.01740.x)
  · [NBER-Fassung](https://www.nber.org/papers/w16454)
- **Kernaussage:** Eingestuft wird zu Beginn jedes Kalenderjahres, nur mit
  vergangenen Daten, und nur wer in jedem der drei Vorjahre am offenen Markt
  gehandelt hat. *Routinemäßig* ist, wer in diesen drei Jahren im selben
  Kalendermonat gehandelt hat, alle anderen sind *opportunistisch*. Routine-Trades
  haben keine Vorhersagekraft: Routinekäufe liegen im Folgemonat 14 Basispunkte
  über allen Insider-Trades (t = 0,81), opportunistische Käufe 90 Basispunkte
  (t = 4,64). Zeitraum 1986 bis 2007, Horizont ein Monat.
- **Grenzen:** Nur etwa ein Drittel aller Insider-Trades hat die nötige
  Vorgeschichte, die Stichprobe ist zu größeren Firmen verschoben. Für Insider
  ohne drei Jahre Historie sagt das Paper nichts. Am besten informiert sind
  lokale, *nicht leitende* opportunistische Insider, was gegen eine Bevorzugung
  von CEO und CFO spricht.
- **Für uns:** Umgesetzt in `core/insider_history.py`: Jedes Insider-Signal
  bekommt den Tag `routine`, `opportunistic` oder `unclassified`, und das
  Portfolio filtert Routine über Tags (Beschlüsse 13 bis 17 in
  [BEREICH-A.md](../BEREICH-A.md)). Geprüft am Arbeitspapier, siehe
  [Datencheck, Abschnitt 3](../plans/2026-11-28-datencheck-befunde.md).

## Fonds-Experte

### Wermers (2000): Fondsmanager wählen gute Aktien, verlieren es an Kosten

- **Quelle:** Russ Wermers, „Mutual Fund Performance: An Empirical Decomposition
  into Stock-Picking Talent, Style, Transactions Costs, and Expenses“, *Journal of
  Finance* 55(4), 1655–1695.
  [doi:10.1111/0022-1082.00263](https://doi.org/10.1111/0022-1082.00263)
  · [Fassung des Autors (University of Maryland)](https://terpconnect.umd.edu/~wermers/mutuals.pdf)
- **Kernaussage:** Die von Fonds gehaltenen Aktien schlagen den Markt um etwa
  1,3 % pro Jahr. Die Fonds selbst liegen nach Gebühren, Handelskosten und
  Barreserven trotzdem hinter dem Markt.
- **Für uns:** Genau das Argument für den Fonds-Experten: Wir übernehmen die
  Aktienauswahl, zahlen aber nicht die Fondsgebühren. Gegenargument: die bis zu
  45 Tage Verzögerung der 13F-Daten.

### Agarwal, Jiang, Tang und Yang (2013): Was Hedgefonds verstecken

- **Quelle:** Vikas Agarwal, Wei Jiang, Yuehua Tang, Baozhong Yang, „Uncovering
  Hedge Fund Skill from the Portfolio Holdings They Hide“, *Journal of Finance*
  68(2), 739–783.
  [doi:10.1111/jofi.12012](https://doi.org/10.1111/jofi.12012)
- **Kernaussage:** Hedgefonds dürfen einzelne Positionen in 13F vertraulich
  melden. Genau diese versteckten Positionen bringen Überrenditen.
- **Für uns:** Unangenehme Folgerung: Die wertvollsten Positionen fehlen in den
  öffentlichen 13F-Daten.

## Politik-Experte

Die Forschung widerspricht sich hier. Das ist der unsicherste Experte.

### Ziobrowski u. a. (2004): Senatoren schlagen den Markt

- **Quelle:** Alan J. Ziobrowski, Ping Cheng, James W. Boyd, Brigitte J.
  Ziobrowski, „Abnormal Returns from the Common Stock Investments of the U.S.
  Senate“, *Journal of Financial and Quantitative Analysis* 39(4), 661–676.
  [doi:10.1017/S0022109000003161](https://doi.org/10.1017/S0022109000003161)
  · [Cambridge Core](https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/abnormal-returns-from-the-common-stock-investments-of-the-us-senate/A39406479940758D59E09FDCB8EE9BEC)
- **Kernaussage:** 1993 bis 1998: Die Käufe von Senatoren schlugen den Markt um
  etwa 85 Basispunkte pro Monat.
- **Für uns:** Die Studie, auf die sich die meisten „Politiker-Trading“-Apps
  berufen.

### Eggers und Hainmueller (2013): Kein Informationsvorteil

- **Quelle:** Andrew C. Eggers, Jens Hainmueller, „Capitol Losses: The Mediocre
  Performance of Congressional Stock Portfolios“, *Journal of Politics* 75(2),
  535–551. [doi:10.1017/S0022381613000194](https://doi.org/10.1017/S0022381613000194)
  · [Fassung am MIT](https://www.mit.edu/~jhainm/Paper/CL.pdf)
- **Kernaussage:** Neue Daten für 2004 bis 2008 und eine Nachprüfung der älteren
  Studien: kein Informationsvorteil. Ein Indexfonds hätte im Schnitt mehr
  gebracht.

### Belmont, Sacerdote, Sehgal und Van Hoek (2022): Nach dem STOCK Act

- **Quelle:** „Do Senators and House Members Beat the Stock Market? Evidence from
  the STOCK Act“, *Journal of Public Economics* 207, 104602.
  [doi:10.1016/j.jpubeco.2022.104602](https://doi.org/10.1016/j.jpubeco.2022.104602)
  · [IDEAS/RePEc](https://ideas.repec.org/a/eee/pubeco/v207y2022ics0047272722000044.html)
  · [NBER-Vorfassung](https://www.nber.org/papers/w26975)
- **Kernaussage:** Trades 2012 bis 2020, also genau die Daten, die wir nutzen:
  Die Renditen entsprechen zufälliger Aktienauswahl.
- **Für uns:** Die neueste und zu unseren Daten passendste Studie spricht
  **gegen** den Politik-Experten. Er sollte im Paper Trading besonders kritisch
  bewertet werden.

## Social-Media-Experte

### Antweiler und Frank (2004): Forenbeiträge und Volatilität

- **Quelle:** Werner Antweiler, Murray Z. Frank, „Is All That Talk Just Noise?
  The Information Content of Internet Stock Message Boards“, *Journal of
  Finance* 59(3), 1259–1294.
  [doi:10.1111/j.1540-6261.2004.00662.x](https://doi.org/10.1111/j.1540-6261.2004.00662.x)
- **Kernaussage:** Viele Beiträge sagen Volatilität und Handelsvolumen voraus,
  die Renditen aber kaum.
- **Für uns:** Social Media zeigt eher, *dass* sich etwas bewegt, als *wohin*.

### Tetlock (2007): Pessimismus in den Medien

- **Quelle:** Paul C. Tetlock, „Giving Content to Investor Sentiment: The Role of
  Media in the Stock Market“, *Journal of Finance* 62(3), 1139–1168.
  [doi:10.1111/j.1540-6261.2007.01232.x](https://doi.org/10.1111/j.1540-6261.2007.01232.x)
- **Kernaussage:** Pessimistische Wörter in einer Kolumne des *Wall Street
  Journal* drücken am nächsten Tag die Kurse, die sich danach wieder erholen.
- **Für uns:** Stimmung wirkt, aber kurz und mit Umkehr. Spricht für den
  Kontext-Agenten statt für Kauf-und-Halte-Signale.

### Chen, De, Hu und Hwang (2014): Die Weisheit der Masse

- **Quelle:** Hailiang Chen, Prabuddha De, Yu Hu, Byoung-Hyoun Hwang, „Wisdom of
  Crowds: The Value of Stock Opinions Transmitted Through Social Media“, *Review
  of Financial Studies* 27(5), 1367–1403.
  [doi:10.1093/rfs/hhu001](https://doi.org/10.1093/rfs/hhu001)
- **Kernaussage:** Die Meinung in Artikeln und Kommentaren auf Seeking Alpha sagt
  spätere Renditen und Gewinnüberraschungen voraus.
- **Für uns:** Der beste Beleg für den Signal-Agenten. Er gilt aber für
  ausführliche Analysen und viele Kommentare, nicht für einzelne kurze Posts
  einflussreicher Personen.
