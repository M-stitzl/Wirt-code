# API-Vertrag

> **Noch nicht zusammengeführt:** Dieser Stand (`apps/api/app/`) entstand parallel zu `apps/api/main.py`.
> FA und DES gibt es deshalb doppelt, mit unterschiedlichem Antwortformat. Suche, GP, CN und W gibt es nur hier.
> Beispiele aus `main.py`: `fundamentals.AAPL.json`, `profile.AAPL.json`. Alle anderen gehören zu `app/`.

Basis: `http://localhost:8000`. Erlaubt sind Browser-Aufrufe von `http://localhost:3000`.
Die JSON-Dateien hier sind Beispielantworten; das Frontend kann damit ohne Backend arbeiten.
`bars.json` ist auf 60 Kerzen gekürzt, `news.json` enthält einen Platzhalter.

| Befehl | Aufruf | Parameter |
|---|---|---|
| Suche | `GET /api/search?q=apple` | |
| DES | `GET /api/profile/{symbol}` | |
| GP | `GET /api/bars/{symbol}` | `interval` 1d, 1wk · `range` 1mo, 3mo, 6mo, 1y, 2y, 5y |
| FA | `GET /api/fundamentals/{symbol}` | `period` annual, quarterly · `limit` 1-20 |
| CN | `GET /api/news/{symbol}` | `limit` 1-200 |
| W | `WS /ws/quotes` | siehe `ws-quotes.json` |

- Erfolg: `{"data", "source", "asOf", "delayed"}`. Fehler: `{"error": "Text"}` mit passendem HTTP-Status.
- Jedes Feld kann `null` sein, wenn die Quelle nichts liefert. Dann einen Strich zeigen, keine 0.
- Krypto als `BTC/USD`, nur für GP und W.
- `changePercent` und `dividendYield` sind Prozentwerte (1.5 = 1,5 %), `grossMargin`,
  `operatingMargin` und `netMargin` sind Anteile (0.45 = 45 %).
- GP: Kurse sind um Splits und Dividenden bereinigt. `sma20/50/200` zählen Kerzen, bei 1wk also Wochen.
- FA: neueste Periode zuerst, Beträge in USD. `grossProfitDerived: true` heißt: von uns aus Umsatz
  minus Herstellungskosten berechnet. Quartale ohne eigene Meldung (Q4, Cashflow) sind Differenzen
  kumulierter Werte; `epsDiluted` ist dort `null`.
- W: `{"subscribe": [...]}` und `{"unsubscribe": [...]}` senden. Es kommen `type: "quote"` und
  `type: "error"`. Höchstens 50 Aktien gleichzeitig. Nach Börsenschluss kommt der letzte Kurs.
