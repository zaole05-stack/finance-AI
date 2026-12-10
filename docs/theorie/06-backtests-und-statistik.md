# 6 · Backtests und Statistik

[Zurück zur Übersicht](README.md)

Für dieses Projekt das wichtigste Kapitel: Es entscheidet, ob ein Ergebnis nach
sechs Monaten Paper Trading etwas bedeutet.

## Harvey, Liu und Zhu (2016): Zu viele Faktoren

- **Quelle:** Campbell R. Harvey, Yan Liu, Heqing Zhu, „… and the Cross-Section
  of Expected Returns“, *Review of Financial Studies* 29(1), 5–68.
  [doi:10.1093/rfs/hhv059](https://doi.org/10.1093/rfs/hhv059)
- **Kernaussage:** Die Forschung hat Hunderte angebliche Renditefaktoren
  gefunden. Weil so viele getestet wurden, sind viele davon Zufallstreffer. Ein
  neuer Faktor sollte einen t-Wert über etwa 3,0 statt der üblichen 2,0
  erreichen.
- **Für uns:** Vier Experten, mehrere Varianten, zwei Ausführungszeitpunkte:
  Auch wir testen viele Hypothesen gleichzeitig. Ein Experte, der knapp vorn
  liegt, kann reines Glück sein.

## Bailey und López de Prado (2014): Deflated Sharpe Ratio

- **Quelle:** David H. Bailey, Marcos López de Prado, „The Deflated Sharpe Ratio:
  Correcting for Selection Bias, Backtest Overfitting and Non-Normality“,
  *Journal of Portfolio Management* 40(5), 94–107.
  [doi:10.3905/jpm.2014.40.5.094](https://doi.org/10.3905/jpm.2014.40.5.094)
  · [SSRN](https://papers.ssrn.com/abstract=2460551)
- **Kernaussage:** Wer viele Strategien testet und die beste auswählt, bekommt
  eine zu hohe Sharpe Ratio. Die Formel korrigiert dafür, wie viele Versuche
  gemacht wurden und wie schief die Renditen verteilt sind.
- **Für uns:** Ließe sich direkt im Auswertungsmodul umsetzen. Small-Cap-Renditen
  sind stark schief verteilt, die Korrektur ist hier also besonders wichtig.

## McLean und Pontiff (2016): Anomalien nach der Veröffentlichung

- **Quelle:** R. David McLean, Jeffrey Pontiff, „Does Academic Research Destroy
  Stock Return Predictability?“, *Journal of Finance* 71(1), 5–32.
  [doi:10.1111/jofi.12365](https://doi.org/10.1111/jofi.12365)
- **Kernaussage:** 97 veröffentlichte Anomalien: Ein Teil der Rendite
  verschwindet schon außerhalb des Untersuchungszeitraums (Hinweis auf
  Überanpassung), ein weiterer Teil nach der Veröffentlichung, weil Investoren
  sie handeln. Zusammen etwa die Hälfte.
- **Für uns:** Die Insider- und Politiker-Studien in Kapitel 7 sind alt und
  bekannt. Man sollte deutlich kleinere Effekte erwarten, als dort stehen.

## Rechenhilfe: Wie lange muss man messen?

Faustregel: Der t-Wert einer Sharpe Ratio ist ungefähr Sharpe (jährlich) ×
√Jahre. Bei 6 Monaten und einer guten jährlichen Sharpe Ratio von 1,0 ergibt
das 1,0 × √0,5 ≈ 0,7, weit unter der Signifikanzschwelle von 2. Sechs Monate
reichen also nicht, um Können von Glück zu trennen. Sie reichen nur, um klar
schlechte Experten auszusortieren. Das sollte bei der Entscheidungsregel im
[Konzept](../KONZEPT.md) bedacht werden.
