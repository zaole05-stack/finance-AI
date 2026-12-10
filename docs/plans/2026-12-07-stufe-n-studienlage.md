# Stufe N: Studienlage zu Nachrichten und Social Media im Minutenbereich

Stand: 2026-12-07 · Stufe N des Day-Trading-Modus
(`docs/WEG-ZUM-ECHTEN-GELD.md`, Abschnitt 8, Hürde 1). Kein Code.

**Frage:** Gibt es einen Studienbeleg, dass eine KI aus Nachrichten oder Social
Media in den ersten Minuten etwas sieht, das der Markt noch nicht eingepreist
hat, und dass das nach 1,0 % Kosten pro Kauf und Verkauf für uns nutzbar ist?
Für uns heißt: Small Caps, kostenlose oder billige Quellen, Ketten aus Abruf,
LLM und Broker in Sekunden bis Minuten, keine Kolokation, nur Kauf (Cash-Konto,
kein Leerverkauf).

## Fazit

**Stufe N verwerfen.** Keine Studie belegt einen Vorteil, der nach 1 % Kosten
für einen Privatanleger ohne Kolokation übrig bleibt. Der stärkste Befund für
die Idee (Lopez-Lira & Tang) zeigt selbst:

1. In den **ersten 15 Minuten nach der Meldung** gibt es keinen messbaren
   Ertrag mehr. Der Rest läuft über Stunden bis zwei Tage nach, im Mittel
   **0,50 %** pro Meldung, also unter der Hälfte unserer Hürde.
2. Schon bei **0,2 % Kosten pro Trade** bricht die Sharpe Ratio ein; die
   Autoren halten die Strategie nur für Marktmacher für nutzbar.
3. Der Effekt **schrumpft mit der Verbreitung von LLMs** (Sharpe 6,5 Ende
   2021 auf 1,2 Anfang 2024).

Das Nachlaufen ist bei Small Caps größer, aber dort sind auch die Spreads größer,
und es ist vor allem nach schlechten Nachrichten stark, die wir ohne
Leerverkauf nicht nutzen können. Social Media liefert noch weniger: Belege gibt
es für den Index-ETF und über Tage, dazu Gegenbelege für Verluste nach
Aufmerksamkeits-Käufen und für Manipulation gerade bei kleinen Werten.

Eine eigene Messung wie in Stufe 0 schlage ich **nicht** vor. Sie bräuchte
bezahlte Nachrichten mit Zeitstempeln auf die Sekunde (RavenPack, Dow Jones)
und Minutenkurse, und die beste Studie sagt das Ergebnis schon voraus: Die
Bewegung, die übrig bleibt, ist kleiner als die Hürde.

**Wiederaufnahme nur, wenn** eine Studie aus einer Fachzeitschrift oder einem
Universitäts-Arbeitspapier einen Ertrag nach mindestens 0,5 % Kosten pro Seite
zeigt, bei Einstieg frühestens 1 Minute nach Veröffentlichung, nur auf der
Kaufseite, mit Zeitraum nach 2023.

**Nebenbefund für den langfristigen Modus:** Nach schlechten Nachrichten laufen
Kurse kleiner Firmen tagelang weiter nach (Lopez-Lira & Tang; Jiang, Li & Wang;
Ke, Kelly & Xiu). Das stützt die Idee aus Abschnitt 8, eine Insider-Position bei
schlechter Nachricht früher zu verkaufen. Ein Verkauf spart dort Verlust und
zahlt nur eine Seite der Kosten. Das ist eine eigene Regel mit eigenem Urteil,
nicht Stufe N.

## Befunde für die Idee

| Studie | Zeitraum, Markt | Einpreisung | Effekt nach Kosten | Übertragbar auf uns? |
|---|---|---|---|---|
| Lopez-Lira & Tang, *Can ChatGPT Forecast Stock Price Movements?*, Arbeitspapier Univ. of Florida, arXiv 2304.07619 (v6) | 10/2021–05/2024, 4.123 US-Aktien, Schlagzeilen über RavenPack, Minuten-VWAP aus TAQ | Anfangsreaktion trifft die Richtung zu 89 % (intraday). Ertrag 1–15 min nach der Meldung nicht signifikant (0,027, t = 1,3; Tabelle 3); 15 min bis Schluss signifikant (0,189, t = 5,1). Nachlaufen 1–2 Handelstage | Intraday-Nachlaufen im Mittel 0,50 % pro Meldung, Trefferquote 54,7 % (Tabelle 8). Laut Anhang (OA7/OA8, nicht im Wortlaut geprüft) Sharpe intraday 2,6 ohne Kosten, 0,8 bei 20 Bp. Die Autoren: nur für Marktmacher nutzbar | **Nein.** 0,50 % brutto < 1 % Hürde. Bei Small Caps größer (Interaktion 0,683, t = 3,3; Tabelle 2), aber vor allem nach schlechten Nachrichten (Leerverkauf). Effekt sinkt über die Zeit |
| Jiang, Li & Wang, *Pervasive underreaction*, *JFE* 141 (2021) | US-Aktien, Firmen-Nachrichten im Tagesverlauf, gematcht mit Hochfrequenz-Kursen (Details nur aus Abstract geprüft) | Kurs läuft mehrere Tage in Richtung der ersten Reaktion weiter, ohne Umkehr; stärker, wenn Anleger abgelenkt sind | Laut Abstract nach Kosten profitabel; Haltedauer Tage | **Nein für Day Trading**, Horizont Tage. Stützt den Nebenbefund |
| Ke, Kelly & Xiu, *Predicting Returns with Text Data*, NBER WP 26186 (2019) | Dow Jones Newswires, US-Aktien | Neue Nachrichten in etwa 4 Tagen eingepreist, alte in 2. Bei kleinen und volatilen Werten Reaktion etwa 4× so groß und doppelt so langsam | Nicht im Detail geprüft | **Nein für Day Trading**, Horizont Tage; Daten bezahlt |
| Renault, *Intraday online investor sentiment*, *J. Banking & Finance* 84 (2017) | StockTwits, S&P-500-ETF | Stimmung der ersten halben Stunde sagt Ertrag der letzten halben Stunde voraus | Keine Kostenrechnung im Abstract | **Nein.** Index-ETF statt Small Caps; Effekt laut Autor von unerfahrenen Händlern getrieben, also Rauschen |

## Gegenbelege

| Studie | Zeitraum, Markt | Befund | Folge für uns |
|---|---|---|---|
| Rogers, Skinner & Zechman, *JAR* 2017 | Form 4, EDGAR | Kurs, Volumen und Spreads reagieren rund 30 s vor der Veröffentlichung auf EDGAR | Wer Dienstleister bezahlt, ist vor uns |
| Busse & Green, *JFE* 2002 | Analystenmeinungen im Fernsehen (CNBC) | Gewinn nur bei Handel innerhalb von 15 s, und auch dann klein | Minuten sind zu spät |
| Chordia, Green & Kottimukkalur, *RFS* 31 (2018) | Makro-Meldungen, SPY 2008–2014, E-mini 2011–2014 | Einpreisung in Sekundenbruchteilen; selbst die schnellsten Händler verdienen wenig, weil sie untereinander konkurrieren | Ohne Kolokation kein Platz in diesem Rennen |
| von Beschwitz, Keim & Massa, *Rev. Asset Pricing Studies* 10 (2020) | US-Aktien, RavenPack | Maschinelle Nachrichten-Auswertung beschleunigt die Reaktion von Kurs und Volumen, senkt die Liquidität | Die KI-Leser sind schon da und schneller; Spread um die Meldung herum steigt |
| Groß-Klußmann & Hautsch, *J. Empirical Finance* 18 (2011) | London Stock Exchange, 20-Sekunden-Daten | Stimmung sagt die Kursrichtung voraus, aber höhere Spreads bei Nachrichten fressen den Gewinn | Kostenhürde ist bei Nachrichten höher als im Durchschnitt |
| Barber, Huang, Odean & Schwarz, *JF* 77 (2022) | Robinhood-Nutzer | Starke Käufe von Privatanlegern nach Aufmerksamkeit: −4,7 % abnormale Rendite über 20 Tage | Kaufen, was gerade in den Nachrichten ist, ist die Verlust-Seite |
| Kogan, Moskowitz & Niessner, *Rev. Finance* 27 (2023) | Seeking Alpha, Motley Fool; SEC-Fall zu bezahlten Fake-Artikeln | Fake-Artikel heben Kurse kleiner, intransparenter Firmen mit viel Privatbesitz vorübergehend | Gerade unser Segment ist am anfälligsten für Täuschung über Social Media |
| Glasserman & Lin, Arbeitspapier Columbia, arXiv 2309.17322 (2023) | GPT-3.5, Schlagzeilen, Aufbau wie Lopez-Lira & Tang | Backtests mit LLMs leiden an Vorauswissen und am Ablenkungs-Effekt durch Firmennamen | Jeder eigene Backtest mit LLM ist verzerrt, solange das Modell den Zeitraum kennt |
| Barber, Lee, Liu & Odean, *J. Financial Markets* 2014 | Taiwan | Weniger als 1 % der Day Trader verlässlich im Gewinn nach Kosten | Ausgangslage für Privatanleger |
| Chague, De-Losso & Giovannetti, Arbeitspapier 2019 | Brasilien | 97 % der Day Trader mit ≥ 300 Tagen verloren | Ausgangslage für Privatanleger |

## Warum die Hürde nicht das Problem ist

Auch mit halber Hürde (0,5 % pro Kauf und Verkauf) bliebe vom mittleren
Intraday-Nachlaufen bei Lopez-Lira & Tang (0,50 %) nichts. Die 1 % kommen aus
`CostModel().slippage_rate` und sind für Small Caps um eine Meldung herum eher
zu niedrig (Groß-Klußmann & Hautsch; von Beschwitz, Keim & Massa).

Dazu kommt die Quelle: Die Studien nutzen RavenPack oder Dow Jones mit
Zeitstempeln auf die Sekunde. Unsere Quellen (GDELT, Yahoo) liegen dahinter.
Lopez-Lira & Tang finden schon ab Minute 1 bis 15 nichts Signifikantes.

## Nicht gezählt

Zwei aktuelle arXiv-Arbeiten wurden gelesen, zählen aber nach den Quellenregeln
nicht, weil keine Universität angegeben ist:

- *LLM Trading Agents Earn Beta, Not Alpha* (arXiv 2611.19530, 11/2026, ein
  Autor, keine Zugehörigkeit): Große US-Werte, kein Alpha; ein Ertrag aus
  Schlagzeilen verschwindet, wenn nach Veröffentlichungszeit statt Kalendertag
  gerechnet wird.
- *Thinking Fast, Trading Late* (arXiv 2611.03985, 11/2026, Firmen und
  unabhängige Forscher): S&P 500, keine vorab festgelegte Strategie übersteht
  Kosten.

Beide zeigen in dieselbe Richtung wie die Gegenbelege oben.

## Prüfstand der Zahlen

- Lopez-Lira & Tang: Tabellen 2, 3, 8 und Einleitung im Wortlaut gelesen
  (arXiv-HTML v6; die Seite nennt widersprüchlich Okt. 2025 und Aug. 2026).
  Kostenzahlen aus dem Online-Anhang nur als Zusammenfassung gelesen.
- Jiang, Li & Wang; Ke, Kelly & Xiu; Renault; Chordia, Green & Kottimukkalur;
  von Beschwitz, Keim & Massa; Groß-Klußmann & Hautsch; Barber, Huang, Odean &
  Schwarz; Kogan, Moskowitz & Niessner; Glasserman & Lin: Abstracts und
  bibliografische Angaben geprüft, nicht der Volltext.
- Rogers, Skinner & Zechman; Busse & Green; Barber, Lee, Liu & Odean; Chague,
  De-Losso & Giovannetti: aus dem Latenz-Plan und Abschnitt 8 übernommen.

## Vorschlag für Abschnitt 8

In der Tabelle der Stufen bei N: „verworfen am 07.12.2026, Begründung in
[Studienlage](plans/2026-12-07-stufe-n-studienlage.md)“. Day Trading hängt
danach nur noch an Stufe 0.
