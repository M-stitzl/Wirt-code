# Beispielantworten

Antworten im echten Format, damit das Frontend ohne laufendes Backend arbeiten kann.

**Kurse, Marktkennzahlen und News sind erfunden**, weil Yahoo und Finnhub nur persönliche Nutzung
erlauben und dieses Repo öffentlich ist. Bitte keine echten Kursdaten einchecken. Die
Abschlusszahlen und Meldungen der SEC sind echt. `bars.AAPL.json` und die Zeitreihen in `portfolio.json` sind auf 60 Tage gekürzt.

| Befehl | Aufruf | Parameter |
|---|---|---|
| Kursleiste | `GET /api/indices` | |
| Suche | `GET /api/search` | `q` |
| DES | `GET /api/profile/{symbol}` | |
| GP | `GET /api/bars/{symbol}` | `interval` 1d, 1wk · `range` 1mo, 3mo, 6mo, 1y, 2y, 5y |
| GP | `GET /api/intraday/{symbol}` | `range` 1h (1 Min.), 1d (5 Min.), 5d (15 Min.), 1mo (1 Std.) |
| COMP | `GET /api/compare` | `symbols` 1-6, mit Komma getrennt · `range` wie GP · `benchmark` true, false |
| PORT | `GET /api/portfolio` | `positions` 1-20 als `AAPL:10,BTC/USD:0.5` (Stückzahl mit Punkt) · `range` wie GP |
| VAL | `GET /api/valuation/{symbol}` | `growth` · `fcfMargin` · `discountRate` · `terminalGrowth` · `netDebt` · `peers` bis 8, mit Komma |
| IDEA | `GET /api/ideas?sector=pharma` | `sector`: pharma, defense, ai |
| Papierdepot | `GET /api/paper?sector=pharma` | `sector`: pharma, defense, ai |
| Backtest | `GET /api/backtest/momentum?sector=pharma` | `sector`: pharma, defense, ai · `lookback` 1-12 Monate (6) · `top` 2-8 (5) · `hold` 1-6 Monate (2) · `costBps` (10) |
| VAL Pharma | `POST /api/valuation/{symbol}/rnpv` | JSON, siehe `request` in `rnpv.MRNA.json` |
| FA | `GET /api/fundamentals/{symbol}` | `period` annual, quarterly · `years` 1-15 · `quarters` 1-40 · `asOf` |
| CN | `GET /api/news/{symbol}` | `limit` 1-200 |
| W | `WS /ws/quotes` | siehe `ws-quotes.json` |
| Speichern | `GET` und `PUT /api/preferences` | siehe `preferences.json`; `PUT` sendet nur den Inhalt von `data` |

- Fehler kommen als `{"detail": ...}`. Bei Status 422 ist `detail` eine Liste, sonst ein Text.
- Speichern: `data` ist `null`, solange nichts gespeichert ist. Fehlt der Zugang in `.env`, kommt 503.
- Speichern: `positions` sind die Stückzahlen für PORT (höchstens 20), ohne Angabe leer. Kurse werden nie gespeichert.
- Jedes Feld kann `null` sein. Dann einen Strich zeigen, keine 0.
- Browser-Zugriff ist nur von `http://localhost:3000` und `http://127.0.0.1:3000` erlaubt.
- DES: `market` enthält Kurs und Kennzahlen mit eigener Quelle und eigenem Zeitstempel. Ist Finnhub
  nicht erreichbar, ist `market` `null`. `changePercent` und `dividendYieldPercent` sind Prozentwerte.
- FA: Kennzahlen unter `ratios` sind Anteile (0.45 = 45 %). Wachstum vergleicht mit dem gleichen
  Zeitraum im Vorjahr. `returnOnEquity` ist bei Quartalen `null`.
- FA: `knownAsOf` ist der Stichtag aus `asOf`, ohne Angabe `null`. Unbekannte Parameter ergeben 422.
- Kursleiste: immer dieselben fünf Einträge in fester Reihenfolge. Fällt einer aus, sind seine Werte
  `null`. Werte werden 60 Sekunden gecacht, öfter abfragen bringt nichts. `asOf` je Eintrag beachten.
- GP, `intraday`: wie `bars`, aber `time` ist der Beginn der Kerze mit Uhrzeit in UTC und es gibt keine `sma`-Felder.
  Bei Aktien zählen Handelstage, bei Krypto Stunden. Yahoo liefert das verzögert.
- GP: Kurse sind um Splits und Dividenden bereinigt. Krypto als `BTC/USD`.
- COMP: Alle Renditen sind Anteile (0.12 = 12 %) und enthalten Dividenden, auch beim Vergleichsindex
  `SPX`. Deshalb weicht er von der Kursleiste ab. `returns[i]` gehört zu `dates[i]`.
- COMP: Verglichen wird ab dem ersten Tag, an dem alle einen Kurs haben. `limitedBy` nennt den Wert,
  der den Zeitraum verkürzt, etwa nach einem Börsengang. Nicht ladbare Werte stehen in `missing`.
- COMP: `annualizedReturn` ist unter einem Jahr `null`. `volatility` ist aufs Jahr hochgerechnet,
  `excessReturn` ist der Abstand zum Index.
- PORT: Dieser Aufruf speichert nichts, das Frontend schickt die Positionen jedes Mal mit. Alles in USD.
  Lässt sich eine Position nicht laden, kommt ein Fehler, weil der Depotwert sonst falsch wäre.
- PORT: `performance` und `values` zeigen, wie sich die heutigen Stückzahlen entwickelt hätten, wenn man
  sie die ganze Zeit gehalten hätte. Das ist nicht die echte Rendite, denn Kaufdaten kennen wir nicht.
- PORT: `risk` rechnet mit der heutigen Gewichtung. `var95.amount` = 100 heißt: An 95 von 100 Tagen
  lag der Tagesverlust unter 100 $. `expectedShortfall95` ist der mittlere Verlust an den übrigen
  Tagen. Werte sind `null`, wenn zu wenige Tage vorliegen (`var99` braucht rund ein Jahr).
- VAL: Alle Parameter sind freiwillig. `assumptions` zeigt jede Annahme mit Herkunft: `reported` (aus
  Meldungen berechnet), `default` (feste Startannahme: 9 % Zins, 2,5 % ewiges Wachstum) oder `user`.
  Raten sind Anteile (0.09 = 9 %). Unbekannte Parameter ergeben 422.
- VAL: `footballField` enthält je Methode `low`, `mid`, `high` in $ je Aktie. `method` ist `dcf`, `pe`,
  `evRevenue`, `evEbitda` oder `range52Week` (nur Einordnung, ohne `mid`). Methoden ohne Daten fehlen.
- VAL: Ist `dcf` `null`, steht der Grund in `dcfUnavailable`. `dcf.impliedGrowth` ist das Wachstum, das
  der aktuelle Kurs voraussetzt. In `sensitivity.perShare[i][j]` ist i der Zins und j das Wachstum.
- VAL: `notes` bitte immer anzeigen. `netDebt` enthält kein Leasing; `debtAsOf` nennt den
  Stand der Schulden. Fehlen sie in den Meldungen, lässt sich `netDebt` als Parameter angeben. Wertpapiere stehen getrennt unter
  `securities` und zählen nur im DCF, weil Finnhub sie auch bei den Vergleichsfirmen weglässt.
- IDEA: `score` (0-100) ist die Gesamtnote aus fünf Bausteinen (`scores`), gewichtet nach `weights`. Jeder
  Baustein ist ein Rang innerhalb der Liste, keine Prognose. Fehlt einer (`null`), zählen die übrigen
  anteilig; unter 60 % `coverage` bleiben `score` und `rank` `null`.
- IDEA: `approved` ist bis auf Weiteres immer `false`. Bitte sichtbar als „nicht belegt“ zeigen, zusammen mit
  `limitations`. `counterarguments` immer neben `reasons` stellen.
- IDEA: `probability` und `expectedReturn` bleiben `null`, bis die Rangliste sich bewährt hat (Projektplan).
  `breakEvenProbability` sagt, wie wahrscheinlich der gute gegenüber dem schlechten Fall sein müsste, damit
  sich die Aktie rechnerisch lohnt; `null`, wenn der Kurs nicht zwischen beiden Fällen liegt.
- IDEA: `catalyst.confirmed` ist `false`, wenn Yahoo den Termin nur schätzt. `refutedBy` nennt messbare Punkte,
  an denen ein Argument wegfällt; leer, wenn es keins gibt.
- IDEA: Der erste Abruf je Sektor dauert einige Sekunden, bitte Ladeanzeige zeigen.
- Papierdepot: Das Backend hält von selbst je Woche und Sektor eine Rangliste fest, sobald das Terminal eine
  Minute läuft. `top` ist die Rendite der besten fünf nach Kosten, `wholeList` die aller Aktien mit Rang,
  `benchmark` die des ETF.
- Papierdepot: `status` ist `waiting` (noch kein Kauf, alle Renditen `null`), `running` oder `finished` (nach
  40 Handelstagen). `summary` zählt nur `finished`; solange `enough` `false` ist, bitte „noch zu wenig Daten“
  zeigen. `rankCorrelation` geht von -1 bis 1: über 0 liefen höher benotete Aktien besser.
- Papierdepot: Ohne Supabase-Zugang kommt Status 503 mit einer Erklärung in `detail`.
- IDEA: `pricesUntil` ist der letzte Handelstag, der in die Rangliste einging.
- Backtest: Jeden Monat werden die `top` Aktien mit der höchsten Rendite der letzten `lookback` Monate
  gekauft und `hold` Monate gehalten. Signal zum Monatsende, Kauf am nächsten Handelstag, Kosten je
  gehandeltem Dollar `costBps` (10 = 0,1 %). Bis zu 10 Jahre Historie.
- Backtest: `equalWeight` ist die ganze Aktienliste zu gleichen Teilen. Dieser Vergleich zählt mehr als der
  mit dem ETF, weil die Liste von heute stammt und bekannte Gewinner enthält.
- Backtest: `approved` ist nur wahr, wenn alle `checks` bestehen. `significant` heißt `tStat` ab 2: Der
  Vorsprung ist dann vermutlich kein Zufall. `ranking` bitte nur zusammen mit `approved` und
  `limitations` zeigen, nie als Kaufempfehlung.
- VAL Pharma: Pflicht je Wirkstoff sind `name`, `phase` (phase1, phase2, phase3, filed, approved),
  `peakSales`, `launchYear` und `patentExpiry`. Freiwillig: `probability`, `yearsToPeak` (5), `margin`
  (0.35, nach Steuern) und `developmentCosts` (gesamt bis Marktstart). Für die Firma: `discountRate`
  (0.1), `overheadPerYear` (0) und `netDebt` (ersetzt den gemeldeten Wert, negativ = mehr Geld als
  Schulden). Bereits verkaufte Mittel als `approved` mit ihrem Startjahr eintragen.
- VAL Pharma: `sharePriceIfApproved` und `sharePriceIfFailed` zeigen den Aktienwert, sobald über diesen
  einen Wirkstoff entschieden ist. `cashRunway.years` sagt, wie lange das Geld beim jetzigen Verbrauch reicht.
- VAL: Ein Abruf braucht rund 11 von 60 Finnhub-Abrufen pro Minute, danach gilt der Cache. Deshalb nicht
  bei jedem Tastendruck neu laden.
- W: `change` und `changePercent` sind kurz `null`, wenn ein neuer Handelstag beginnt und der
  Schlusskurs vom Vortag noch lädt. Kurse vor und nach der Börsenzeit sind enthalten.
- W: `{"subscribe": [...]}` oder `{"unsubscribe": [...]}` senden. Antworten haben `type` `quote` oder
  `error`. Höchstens 50 Aktien gleichzeitig.
