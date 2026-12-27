# Faktoren und Strategien über 100–200 Jahre: Was hielt out-of-sample?

Begriffe, die hier streng getrennt werden:
- **In-sample (IS):** Zeitraum der Originalstudie.
- **Pre-sample / „neue Stichprobe“:** Daten *vor* der Originalstudie (historische Rückverlängerung). Das ist out-of-sample im statistischen Sinn, aber **nicht** nach der Publikation. Baltussen et al. 2021, Hurst et al. 2017 und Geczy & Samonov 2016 liefern vor allem diese Art Evidenz.
- **Post-Publication:** Zeitraum nach Veröffentlichung. Hier misst McLean & Pontiff 2016 den Zerfall, der aus Arbitrage kommt.

## 1. Welche Faktoren sind über 100+ Jahre und über Länder robust, welche fragil oder zerfallen?

### Takeaway
Auf Ebene von **Märkten** (Länderindizes, Anleihen, Rohstoffe, Währungen) sind Trend, Momentum, Carry und Saisonalität über 217 Jahre robust, ohne nennenswerten Zerfall gegenüber der Pre-Sample-Evidenz. Dagegen verlieren Anomalien bei **Einzelaktien** im Schnitt 26 % außerhalb der Stichprobe und 58 % nach der Publikation. Der Size-Effekt ist der schwächste der bekannten Faktoren. Die Aktienrisikoprämie selbst ist über 145 Jahre und 16 Länder robust.

### Cited Findings
**Aktienrisikoprämie (die Grundlage)**
- 16 Industrieländer, 1870–2015, ganze Stichprobe: reale Aktienrendite 6,88 % p.a. (arithmetisch) bzw. 4,66 % (geometrisch). Überrendite über Bills 5,85 % arithmetisch bzw. 3,77 % geometrisch, Standardabweichung 21,3 %. Reale Rendite von Anleihen 2,53 %, von Bills 1,03 %, von Wohnimmobilien 7,06 % (arithmetisch) — [Jordà et al., NBER WP 24112 / QJE 2019](https://www.nber.org/system/files/working_papers/w24112/w24112.pdf)
- Teilstichprobe nach 1950 (ohne die Weltkriege): Überrendite von Aktien über Bills 7,42 % arithmetisch bzw. 4,79 % geometrisch. Der hohe Nachkriegswert ist also nicht repräsentativ für 145 Jahre — [Jordà et al., NBER WP 24112](https://www.nber.org/system/files/working_papers/w24112/w24112.pdf)
- Veröffentlichte Fassung: [QJE 134(3), 1225–1298](https://academic.oup.com/qje/article-abstract/134/3/1225/5435538)
- Dimson/Marsh/Staunton (Yearbook 2025, ab 1900): globale Aktien real 3,5 % p.a., Aktienprämie gegenüber Cash 4,3 %. Achtung, Quelle ist eine Pressemitteilung von UBS, abgedruckt bei Paperjam, nicht das Yearbook selbst — [Paperjam/UBS-Pressemitteilung](https://en.paperjam.lu/article/global-investment-returns-yearbook-2025)

**Rendite-Prognostizierbarkeit (Dividendenrendite)**
- Niederlande, England und USA über vier Jahrhunderte: Das Dividend-to-Price-Verhältnis ist stationär und sagt in allen vier Jahrhunderten Renditen voraus, **außer nach 1945**. Vor 1945 sagte es auch das Dividendenwachstum voraus; dass Discount-Rate-News dominieren, ist ein junges Phänomen — [Golez & Koudijs, Abstract (Stanford GSB WP; JFE 127(2) 2018)](https://econpapers.repec.org/RePEc:ecl:stabus:3259)

**Globale Faktorprämien 1800–2016 (Baltussen, Swinkels & van Vliet, JFE 2021)**
- Untersucht 24 Faktor-Assetklassen-Kombinationen (Trend, Momentum, Value, Carry, Saisonalität und BAB, jeweils in Aktienindizes, Staatsanleihen, Rohstoffen und Währungen). Ausdrücklich **Aktienindizes, keine Einzelaktien** — [EUR-Volltext](https://pure.eur.nl/files/37393580/1_s2.0_S0304405X21003007_main.pdf)
- Replikation über die Originalperioden mit einheitlicher Methode: durchschnittliche Sharpe Ratio 0,41. Nur 11 von 24 Prämien sind auf dem 5-%-Niveau signifikant, nur 6 bei t > 3,00. Die Evidenz aus der Literatur nennen die Autoren „ambiguous“, also nicht eindeutig — [EUR-Volltext](https://pure.eur.nl/files/37393580/1_s2.0_S0304405X21003007_main.pdf)
- **Pre-Sample (neue Daten vor den Originalstudien):** durchschnittliche Sharpe Ratio 0,40. 18 von 24 t-Werten liegen über 1,96, 17 über 3,00. Zerfall gegenüber IS nur von 0,41 auf 0,40. Signifikanten Zerfall zeigen nur BAB in Anleihen und BAB in Rohstoffen; schwach sind Währungs-Value und BAB außerhalb von Aktien — [EUR-Volltext](https://pure.eur.nl/files/37393580/1_s2.0_S0304405X21003007_main.pdf)
- Am stärksten über Pre-Sample und ganze Stichprobe: Trend, Momentum, Carry und Saisonalität, mit Sharpe Ratio über 0,20 und t deutlich über 3 in allen vier Assetklassen (Ausnahme Rohstoff-Carry, t = 2,94). Über die ganze Stichprobe haben 20 (17) der 24 Prämien t > 1,96 (3,00) — [EUR-Volltext](https://pure.eur.nl/files/37393580/1_s2.0_S0304405X21003007_main.pdf)
- Sharpe Ratios einzelner Faktoren im Replikationsfenster (Fig. 1, Panel B), z. B. Value-Aktienindizes 0,20 (in der Originalstudie 0,62), Carry-Aktien 1,02, Trend-Rohstoffe 0,88, Momentum-Aktien 0,72, BAB-Aktien 0,34 — [EUR-Volltext](https://pure.eur.nl/files/37393580/1_s2.0_S0304405X21003007_main.pdf)
- Trend verdrängt Momentum; sonst erklären sich die Faktoren nicht gegenseitig — [Robeco-Studienfassung](https://www.institutional-investment.de/uploads/media/Robeco_Study_Global-Factor-Premiums.pdf)
- Methodik gegen p-Hacking: Bayesianisierte p-Werte nach Harvey (2017), Prior Odds 4:1, dazu ein neues Maß, die „break-even prior odds“. Ergebnis: Um die Pre-Sample-Evidenz zu verwerfen, müsste man „extremely skeptical“ sein — [EUR-Volltext](https://pure.eur.nl/files/37393580/1_s2.0_S0304405X21003007_main.pdf)
- Hyperinflationsphasen sind ausgeschlossen (monatliche Inflation über 50 %, z. B. Deutschland 1920–1926, Frankreich/Italien/Japan nach dem Zweiten Weltkrieg). Das Ergebnis gilt also *nicht* für Hyperinflation — [EUR-Volltext](https://pure.eur.nl/files/37393580/1_s2.0_S0304405X21003007_main.pdf)

**Momentum über zwei Jahrhunderte**
- US-Wertpapiere 1801–1926 (vor den CRSP-Daten): Momentum-Gewinne bleiben positiv und statistisch signifikant, in-sample wie out-of-sample getestet. Das Markt-Beta von Momentum hängt von Vorzeichen und Dauer des vorangehenden Marktzustands ab. An Wendepunkten ist das Beta der neuen Marktrichtung entgegengesetzt. Eine dynamisch gehedgte Variante schlägt die ungehedgte signifikant — [Geczy & Samonov, FAJ 72(5) 2016, SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2292544)
- Multi-Asset-Momentum seit 1800: im Schnitt 0,45 % pro Monat Long-Short-Spread (t = 10,2), signifikant in allen Assetklassen außer Rohstoff-*Spot*-Preisen, wo der Effekt signifikant umgekehrt ist (Mean Reversion) — [Geczy & Samonov, „Two Centuries of Multi-Asset Momentum“, Working Paper (Kopie)](https://smallake.kr/wp-content/uploads/2018/05/SSRN-id2607730.pdf)

**Low-Beta / BAB**
- High-Beta-Assets haben niedriges Alpha, und zwar in US-Aktien, 20 internationalen Aktienmärkten, Treasuries, Unternehmensanleihen und Futures. Der BAB-Faktor (Long gehebelte Low-Beta-Assets, Short High-Beta) liefert signifikant positive risikoadjustierte Renditen (IS) — [Frazzini & Pedersen, JFE 111(1) 2014, CBS](https://research.cbs.dk/da/publications/betting-against-beta/)
- Pre-Sample 1800–2016: BAB ist in Aktienindizes vorhanden, außerhalb von Aktien schwach, mit signifikantem Zerfall in Anleihen und Rohstoffen — [Baltussen et al. 2021](https://pure.eur.nl/files/37393580/1_s2.0_S0304405X21003007_main.pdf)

**Size**
- Size ist „one of the weakest“ Faktoren, deutlich schwächer als Value, Momentum, Profitabilität und Quality/Low-Vol. Der Effekt hat bald nach Entdeckung und Publikation nachgelassen. Die Prämie kommt größtenteils aus Microcaps, und die Handelskosten fressen sie in der Long-Short-Umsetzung weitgehend auf. Fazit der Autoren: „neither strong empirical evidence nor robust theoretical support“; ein Size-Effekt ergibt sich nur bedingt, wenn man auf Qualität kontrolliert — [Alquist, Israel & Moskowitz, JPM 2018 (PDF der Autoren)](https://spinup-000d1a-wp-offload-media.s3.amazonaws.com/faculty/wp-content/uploads/sites/3/2021/08/Fact-Fiction-and-the-Size-Effect.pdf); [SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3177539)

**Zerfall nach Publikation und Data Mining (Einzelaktien)**
- Untersucht werden 82 Charakteristika aus der Literatur (Working Paper). Portfolio-Renditen sind **26 % niedriger out-of-sample** (nach Ende der Stichprobe, vor Publikation) und **58 % niedriger nach Publikation**. Die Autoren schätzen daraus 32 Prozentpunkte (58 − 26), die auf Handel nach der Publikation zurückgehen — [McLean & Pontiff, JF 71(1) 2016, JSTOR](https://www.jstor.org/stable/43869094); [Working Paper, LSE FMG](https://www.fmg.ac.uk/sites/default/files/2020-08/Jeffrey-Pontiff.pdf)
- Am stärksten sinken die Renditen nach der Publikation bei Portfolios, die am billigsten zu arbitrieren sind. Bei Aktien mit hoher idiosynkratischer Volatilität oder geringer Liquidität bleibt mehr übrig. Nach der Publikation steigen in den Charakteristik-Portfolios Volumen und Short Interest — [McLean & Pontiff WP](https://www.fmg.ac.uk/sites/default/files/2020-08/Jeffrey-Pontiff.pdf)
- Hunderte Faktoren werden getestet. Ein neu entdeckter Faktor braucht deshalb **t > 3,0** statt t > 2,0, und „most claimed research findings in financial economics are likely false“ — [Harvey, Liu & Zhu, NBER WP 20592 (RFS 2016)](https://www.nber.org/papers/w20592)
- Werden Small- und Microcaps heruntergewichtet, haben 64 % (85 %) von rund 450 Anomalien t < 2 (t < 3). Zitiert nach Hou, Xue & Zhang (2020) in [Baltussen et al. 2021](https://pure.eur.nl/files/37393580/1_s2.0_S0304405X21003007_main.pdf)

### Inferences
- Wie robust ein Faktor ist, hängt von der Ebene ab: Über 200 Jahre überleben die Prämien auf **Marktebene** (Trend, Momentum, Carry, Saisonalität) fast ohne Zerfall. Die Evidenz für **Einzelaktien-Anomalien** ist viel fragiler: −58 % nach Publikation, und ein Großteil verschwindet, wenn Microcaps herausgefiltert werden. Value und Momentum über Länderindizes zu beobachten heißt also nicht, dass dieselben Signale in US-Small-Caps nach Kosten funktionieren.
- Value bei Aktien(-Indizes) ist der Fall, in dem die Rückverlängerung den Effekt am deutlichsten verkleinert: Sharpe Ratio 0,62 in der Originalstudie, 0,20 im Replikationsfenster nach Baltussen et al. Gegenüber Momentum und Trend ist Value der schwächere Kandidat.
- Prognostizierbarkeit über die Dividendenrendite ist langfristig robust, nach 1945 aber nicht mehr. Bewertungssignale wie D/P oder CAPE eignen sich deshalb eher für langfristige Erwartungen als für Market-Timing.

### Gaps
- Fama & French 1992 (JF) und 2015 (JFE, 5-Faktor-Modell): keine Primärquelle abgerufen, keine Zahlen zitierbar.
- Asness, Moskowitz & Pedersen 2013 „Value and Momentum Everywhere“ (JF): Abstract und Zahlen nicht abgerufen. Nur der SSRN-Link aus der Referenzliste ist bekannt: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2174501
- CAPE (Campbell/Shiller) über lange Stichproben: keine Primärquelle abgerufen.
- HML vor und nach der Publikation 1992 (wie groß ist der Rückgang?): nur in Blogs gefunden, daher nicht verwendet.
- McLean & Pontiff, Zahl der Charakteristika in der JF-Endfassung: abgerufen ist nur das Working Paper mit 82.

## 2. Wie tief und wie lang sind die schlimmsten Drawdowns? Wie lange kann eine solide Strategie falsch aussehen?

### Takeaway
Auch Faktoren, die über 200 Jahre robust sind, hatten Phasen von 5 bis 14 Jahren mit Verlust oder kaum Ertrag: Value (HML) 2007 bis 2020 mit −55 %, Momentum 1932–1939 und 2009–2013, Trend in den 1910er- und 2010er-Jahren schwach. Große Drawdowns waren vor 1950 häufiger. Wer nur Daten ab 1950 betrachtet, unterschätzt das Risiko.

### Cited Findings
- **Value:** HML liegt seit 2007 hinter Growth, mit einem Drawdown von **55 % bis Mitte 2020**. Die Autoren führen das auf zwei Ursachen zurück: Book-to-Price erfasst immaterielle Werte nicht, und die Bewertungsspanne zwischen Value und Growth ist eingebrochen. Die Spanne erklärt „the entire drawdown, with room to spare“; die relative Bewertung fiel vom obersten Quartil (2007) auf das unterste Perzentil (Juni 2020). Ein Value-Maß mit kapitalisierten immateriellen Werten (iHML) schneidet deutlich besser ab — [Arnott, Harvey, Kalesnik & Linnainmaa, FAJ 77(1) 2021, SSRN](https://papers.ssrn.com/sol3/Delivery.cfm?abstractid=3488748)
- Gegenposition zur These, Crowding sei schuld: Value-Spreads haben sich ausgeweitet, Crowding ist daher als Erklärung für den Drawdown unwahrscheinlich — [Israel, Laursen & Richardson, „Is (Systematic) Value Investing Dead?“, JPM 47(2) 2021 (AQR-PDF)](https://images.aqr.com/-/media/AQR/Documents/Journal-Articles/AQR-JPMQuant21IsValueInvestingDead.pdf) (die Aussage stammt aus einem Sekundärzitat, das PDF selbst wurde nicht geprüft)
- **Momentum:** „Momentum crashes“ sind seltene, anhaltende Serien negativer Renditen. Sie treten in „panic states“ auf, also nach Marktrückgängen bei hoher Volatilität, und fallen mit Markt-Rebounds zusammen. Sie sind teilweise prognostizierbar. Die zwei größten anhaltenden Drawdowns liegen von **Juni 1932 bis Dezember 1939** und von **März 2009 bis März 2013** — [Daniel & Moskowitz, JFE 122(2) 2016, Columbia](https://business.columbia.edu/faculty/research/momentum-crashes); [ScienceDirect](https://www.sciencedirect.com/science/article/pii/S0304405X16301490)
- Momentum-Beta an Wendepunkten: Am Anfang eines neuen Marktzustands steht das Beta gegen die neue Richtung, was dort Verluste verursacht — [Geczy & Samonov 2016](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2292544)
- Extreme Momentum-Verluste sind „more frequent before the second half of the 20th century“. Nur ab 1950 gemessen wird das Risiko der Prämien also unterschätzt. Den 20 besten Momentum-Monaten gehen im Schnitt +12 % Marktrendite voraus, den 20 schlechtesten 0 % — [Geczy & Samonov, Multi-Asset WP](https://smallake.kr/wp-content/uploads/2018/05/SSRN-id2607730.pdf)
- **Trend (Time-Series Momentum), netto nach 2/20-Gebühren und Kosten, nach Dekaden:** Sharpe Ratio 0,27 (1880er), 0,34 (1900er), **0,13 (1910–1919)**, 0,56 (1960er), **1,70 (1970er)**, 0,61 (2000er), **0,41 (2010–2016)**. In jeder Dekade positiv, aber in einzelnen Dekaden kaum über null — [Hurst, Ooi & Pedersen, JPM 44(1) 2017, AQR-PDF](https://www.aqr.com/-/media/AQR/Documents/Insights/Journal-Article/AQR-JPM-Fall-2017.pdf)
- Ganze Periode 1880–2016: 18,0 % Überrendite brutto, 11,0 % nach Kosten, **7,3 % nach 2/20-Gebühren und Kosten**, Volatilität 9,7 %, **Sharpe Ratio netto 0,76**. Korrelation zu US-Aktien −0,01, zu 10-jährigen US-Anleihen −0,03 — [Hurst et al. 2017](https://www.aqr.com/-/media/AQR/Documents/Insights/Journal-Article/AQR-JPM-Fall-2017.pdf)
- Stressphasen für Trend sind „sharp reversals across multiple markets“ — [Hurst et al. 2017](https://www.aqr.com/-/media/AQR/Documents/Insights/Journal-Article/AQR-JPM-Fall-2017.pdf)

### Inferences
- Faustregel aus den Daten: Eine Strategie mit einer Sharpe Ratio von etwa 0,4 kann 5 bis 14 Jahre hinter ihrer Benchmark liegen, ohne dass das gegen sie spricht (Value 2007–2020, Momentum 1932–1939). Ein Kill-Kriterium wie „drei Jahre unter dem ETF, also abschalten“ würde robuste Prämien systematisch zu früh abschalten. Dasselbe Kriterium hätte allerdings auch echte Zerfälle à la McLean & Pontiff erkannt. Wer beides auseinanderhalten will, muss auf Ursachen schauen (Bewertungsspanne, Crowding), nicht nur auf die Rendite.
- Ein Backtest, der erst 2005 oder 2010 beginnt, enthält keinen Crash wie 1932 oder 1987 und keinen Stagflations-Drawdown. Die Risiko-Schätzung ist dann nach unten verzerrt.

### Gaps
- Maximaler Drawdown von Trend 1880–2016 (Exhibit 7 bzw. Stressphasen): nicht als Zahl extrahiert.
- BAB-Drawdowns (z. B. 2020) und Carry-Crashes (FX 2008): keine Primärquelle abgerufen.
- Value-Erholung nach 2020: nur Blogquellen gefunden, nicht verwendet.

## 3. Welche Strategien funktionierten in Krisen und Inflation?

### Takeaway
Trend-Following ist die am besten belegte „Krisen-Alpha“-Strategie: positiv in 8 der 10 größten 60/40-Drawdowns seit 1880, mit der höchsten Sharpe Ratio in der Inflationsdekade 1970 und laut einer 95-Jahre-Studie der zuverlässigste Schutz bei Inflationsschocks. Ausnahme sind schnelle Crashs wie 1987. BAB leidet, wenn Finanzierungsbedingungen enger werden; Carry-Drawdowns häufen sich in globalen Rezessionen. Insgesamt hängen die globalen Faktoren über 217 Jahre kaum vom Makrozustand ab.

### Cited Findings
- Trend war in **8 von 10** der größten Drawdowns eines 60/40-Portfolios (1880–2016) positiv, teils deutlich. „Smile“: besonders stark in extremen Auf- *und* Abwärtsjahren der Aktienmärkte — [Hurst et al. 2017](https://www.aqr.com/-/media/AQR/Documents/Insights/Journal-Article/AQR-JPM-Fall-2017.pdf)
- Mechanismus und Grenze: Die 10 größten 60/40-Drawdowns dauerten vom Hoch bis zum Tief im Schnitt etwa **15 Monate**. In so langsamen Bärenmärkten kann sich Trend short positionieren. In sehr schnellen Crashs wie **1987** funktioniert das nicht — [Hurst et al. 2017](https://www.aqr.com/-/media/AQR/Documents/Insights/Journal-Article/AQR-JPM-Fall-2017.pdf)
- Untersuchte Regime: Rezession/Boom, Krieg/Frieden, hohe/niedrige Zinsen, Volatilität und Inflation. Trend war in den meisten gut; am stärksten wirkte die Korrelation zwischen den Märkten (am besten bei niedriger Korrelation). Werden 20 % eines 60/40-Portfolios in Trend umgeschichtet, sinken maximaler Drawdown und Volatilität, und die Rendite steigt (Simulation) — [Hurst et al. 2017](https://www.aqr.com/-/media/AQR/Documents/Insights/Journal-Article/AQR-JPM-Fall-2017.pdf)
- Trend-Daten von 1880 bis 1984 sind out-of-sample relativ zu Moskowitz, Ooi & Pedersen (2012) — [Hurst et al. 2017](https://www.aqr.com/-/media/AQR/Documents/Insights/Journal-Article/AQR-JPM-Fall-2017.pdf)
- **Inflation (USA, UK, Japan, 95 Jahre):** Unerwartete Inflation schadet Anleihen und Aktien, am meisten die lokale Inflation. Rohstoffe sind in Inflationsschüben positiv, aber uneinheitlich. Unter den dynamischen Strategien bietet **Trend-Following den zuverlässigsten Schutz** bei Inflationsschocks; aktive Aktien-Faktorstrategien hedgen „some degree“ — [Neville, Draaisma, Funnell, Harvey & van Hemert, JPM 2021, SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3813202) (Harvey ist Professor an der Duke University, die übrigen Autoren sind bei Man Group)
- **Globale Faktoren in guten und schlechten Zuständen (1800–2016):** Die Stichprobe enthält 43 Bärenmarktjahre und 74 Rezessionsjahre. Die Faktoren zeigen „basically no relation to market, downside, or macroeconomic risks“. Beispiele (annualisiert, Rezession vs. Expansion): Trend-Aktien 8,30 % vs. 9,66 %, Trend-Rohstoffe 8,88 % vs. 4,98 %; Trend-Anleihen im Bärenmarkt 8,54 % vs. 5,79 % im Bullenmarkt — [Baltussen et al. 2021, Tabelle zu guten und schlechten Zuständen](https://pure.eur.nl/files/37393580/1_s2.0_S0304405X21003007_main.pdf)
- Carry-Drawdowns treten eher in globalen Rezessionen auf (Koijen et al. 2018, zitiert in [Baltussen et al. 2021](https://pure.eur.nl/files/37393580/1_s2.0_S0304405X21003007_main.pdf))
- BAB: „When funding constraints tighten, the return of the BAB factor is low“, also gerade in Liquiditätskrisen — [Frazzini & Pedersen 2014](https://research.cbs.dk/da/publications/betting-against-beta/)
- Momentum crasht in Panikphasen nach Rückgängen, wenn der Markt wieder anzieht (1932, 2009) — [Daniel & Moskowitz 2016](https://business.columbia.edu/faculty/research/momentum-crashes)
- Aktien in Kriegen und Inflation: Ohne die Weltkriege (Teilstichprobe nach 1950) liegt die Aktien-Überrendite deutlich höher (7,42 % vs. 5,85 % arithmetisch). Die Kriegsjahre drücken die Langfrist-Prämie also erheblich — [Jordà et al.](https://www.nber.org/system/files/working_papers/w24112/w24112.pdf)

### Inferences
- Für ein reines Long-Aktien-System (Small Caps) ist der einzige gut belegte Krisenschutz eine **Trend- oder Regimeschicht** auf Marktebene, z. B. das Exposure reduzieren, wenn der 12-Monats-Trend des Index negativ ist. Sie hilft in langsamen Bärenmärkten (2000–2002, 2008, 2022), nicht in Crashs wie 1987 oder März 2020.
- Momentum-Signale in Einzelaktien sind genau nach Markttiefs gefährlich, wenn die Verlierer am stärksten steigen. Kombiniert man Insider-Käufe mit Momentum, verschärft das Panikphasen.

### Gaps
- Konkrete Renditen von Trend 2022, also nach dem Ende der Stichprobe von Hurst et al. (2016): nicht aus Primärquelle belegt.
- Neville et al.: konkrete Zahlen zu einzelnen Faktoren in Inflationsregimen (Value, Momentum, Quality) nicht aus dem Volltext extrahiert, nur aus dem Abstract.

## 4. Was folgt für eine Insider-Buying-Strategie auf US-Small-Caps? Gibt es Langfrist-Evidenz, und wie verhielt sie sich über Regime?

### Takeaway
Belastbare Evidenz gibt es nur ab etwa 1975, als SEC-Daten verfügbar wurden; Belege über 100 Jahre existieren nicht. Innerhalb dieser 50 Jahre ist der Befund konsistent: Informativ sind **Käufe** (nicht Verkäufe), vor allem in **kleinen Firmen**, und nur **opportunistische** statt Routine-Trades (82 bp pro Monat, value-weighted). Gegen eine naive Umsetzung sprechen drei Befunde: der Zerfall nach Publikation (McLean & Pontiff), schnellere Preisanpassung seit SOX und eine Studie, nach der der Effekt bei realistischen Dollarbeträgen und Illiquidität verschwindet. Dazu kommt: Der Size-Effekt allein trägt nichts.

### Cited Findings
- NYSE, AMEX und Nasdaq, 1975–1995: Wenn Insider handeln oder ihre Trades melden, bewegt sich der Markt kaum. Insider sind aggregiert **Contrarians**, sagen Marktbewegungen aber besser voraus als einfache Contrarian-Strategien. Ihre Vorhersagekraft im Querschnitt beruht auf **kleineren Firmen**. Die Information steckt in den **Käufen**; Verkäufe haben keine Vorhersagekraft — [Lakonishok & Lee, RFS 14(1) 2001, SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=253079)
- Über die Hälfte aller Insider-Trades sind vorhersagbare „Routine“-Trades ohne Information. Die übrigen „opportunistischen“ Trades tragen die gesamte Vorhersagekraft: **82 bp pro Monat abnormale Rendite (value-weighted)**, Routine-Trades etwa null. Opportunistische Trades sagen auch künftige Firmennachrichten voraus. Klassifiziert wird nach dem Zeitpunkt im Jahr und danach, ob der Insider in der Vergangenheit ähnlich gehandelt hat — [Cohen, Malloy & Pomorski, JF 67 2012, HBS](https://www.hbs.edu/faculty/Pages/item.aspx?num=37200); [NBER Digest](https://www.nber.org/digest/apr11/decoding-inside-information)
- Opportunistische Insider handeln weniger, wenn die SEC mehr Pressemitteilungen zu Insider-Fällen veröffentlicht. Sie reagieren also auf Durchsetzungsrisiko — [NBER Digest](https://www.nber.org/digest/apr11/decoding-inside-information)
- Nach dem Sarbanes-Oxley Act (2002) sind abnormale Renditen und Volumen **rund um die Meldung** von Insider-Käufen signifikant größer als vorher. Die Information wird also schneller eingepreist, und für einen langsamen Nachläufer bleibt weniger Drift — [„Information Content of Insider Trades Before and After the Sarbanes-Oxley Act“, ResearchGate-Abstract](https://www.researchgate.net/publication/228238781_Information_Content_of_Insider_Trades_Before_and_After_the_Sarbanes-Oxley_Act) (Autor und Journal über diese Quelle nicht verifiziert)
- Umsetzung nach Veröffentlichung (Kauf zum VWAP 30 Minuten nach dem Filing): Die abnormalen prozentualen Renditen sind positiv, aber kleiner als in früheren Studien. Sie **verschwinden oder werden negativ**, sobald der handelbare Dollarbetrag pro Signal realistisch begrenzt wird. Außerdem sind die Renditen negativ mit der Liquidität korreliert — [„Insider filings as trading signals — Does it pay to be fast?“, Finance Research Letters 2024, ScienceDirect](https://www.sciencedirect.com/science/article/pii/S1544612324015435)
- Seit der XBRL-Einführung sinkt die Profitabilität von Insider-*Verkäufen* um etwa 5,3 % pro Jahr — [Huang et al. 2026, ScienceDirect (Snippet)](https://www.sciencedirect.com/science/article/pii/S089083892600123X) (nur das Snippet gelesen)
- Size allein: schwach, konzentriert in Microcaps, durch Handelskosten weitgehend aufgezehrt; nur bedingt vorhanden, wenn man auf Qualität kontrolliert — [Alquist, Israel & Moskowitz 2018](https://spinup-000d1a-wp-offload-media.s3.amazonaws.com/faculty/wp-content/uploads/sites/3/2021/08/Fact-Fiction-and-the-Size-Effect.pdf)
- Anomalien bleiben nach der Publikation am ehesten dort erhalten, wo Arbitrage teuer ist (hohe idiosynkratische Volatilität, Illiquidität) — [McLean & Pontiff WP](https://www.fmg.ac.uk/sites/default/files/2020-08/Jeffrey-Pontiff.pdf)
- Die Hürde für einen neuen Faktor liegt bei t > 3 — [Harvey, Liu & Zhu](https://www.nber.org/papers/w20592)

### Inferences
- **Signaldesign:** nur Open-Market-*Käufe* (Form 4, Code P), Routine-Insider herausfiltern (gleicher Kalendermonat in Vorjahren, nach Cohen et al.), Verkäufe ignorieren. Das ist der robusteste Kern der Literatur.
- **Erwartung kalibrieren:** Die 82 bp pro Monat sind ein In-Sample-Wert vor Kosten und aus der Zeit vor SOX bzw. vor der Publikation. Nach McLean & Pontiff wären grob 40–50 % davon realistischer (−58 % im Schnitt). Hinzu kommen Small-Cap-Handelskosten, die laut FRL 2024 den Ertrag ganz aufzehren können. Ein Ziel von „schlägt den ETF“ ist plausibel, aber unsicher; eine Sharpe Ratio um 0,3–0,5 netto wäre bereits ein gutes Ergebnis. Das ist eine Ableitung, keine belegte Zahl.
- **Spannungsfeld Illiquidität:** Der Effekt ist dort am größten, wo Arbitrage teuer ist (Small Caps, illiquide Titel). Genau dort ist er aber schwer umzusetzen. Eine Paper-/Pilotphase sollte daher reale Fill-Preise (VWAP nach dem Filing) und Positionsgrößen relativ zum ADV messen, nicht Schlusskurse.
- **Regime:** Insider sind aggregiert Contrarians (Lakonishok & Lee). Nach Marktrückgängen dürften Kauf-Cluster also zunehmen, und das ist genau die Panikphase, in der Momentum crasht. Nach der Logik von Lakonishok & Lee wäre die aggregierte Insider-Kaufquote eher ein *Markt*-Timing-Indikator als ein Risiko. Belege speziell für 2008 oder 2020 fehlen (siehe Gaps).
- **Bewertung des Backtests:** Wird über Parameter optimiert (Haltedauer, Mindestbetrag, Cluster-Größe), sollte die Hürde t > 3 bzw. ein Bayes-Test wie bei Baltussen et al. gelten. Für einen 1- bis 2-Jahres-Piloten folgt außerdem: Statistisch ist in dieser Zeit fast nichts zu entscheiden. Ein Faktor mit einer Sharpe Ratio von 0,4 braucht grob 25 Jahre für t ≈ 2 (t ≈ SR·√Jahre). Das ist eine Rechnung, keine Quelle.

### Gaps
- **Keine Evidenz über 100 Jahre für Insider-Signale:** Systematische US-Insider-Daten beginnen erst mit den SEC-Meldungen ab etwa 1975 (Stichprobe bei Lakonishok & Lee: 1975–1995). Eine Studie zu Insider-Trading vor 1934 (vor dem Securities Exchange Act) wurde nicht gefunden.
- Seyhun 1986 (JFE 16, 189–212): nur die bibliografische Angabe gefunden, keine Zahlen (Stichprobe, abnormale Rendite, Kosten) aus Primärquelle.
- Insider-Signale getrennt nach Regime (Rezession, Krise 2008, Covid 2020, Inflation 2022): keine Primärquelle gefunden.
- Ob Insider-Käufe in der Liste von McLean & Pontiff enthalten sind und wie stark genau dieses Signal nach der Publikation zerfiel: nicht verifiziert.
- Autoren und Journal der SOX-Studie (vermutlich Brochet, The Accounting Review 2010) und Autoren der FRL-2024-Studie: über die abgerufenen Seiten nicht bestätigt.
- Jeng, Metrick & Zeckhauser (2003, REStat) zur Performance von Insider-Käufen: nicht abgerufen.
