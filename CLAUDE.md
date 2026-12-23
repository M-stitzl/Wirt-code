# Finanzterminal

Lokal laufendes Terminal: Ticker und Befehl eintippen, Enter, Ergebnis im Panel.
Heute: GP, DES, FA, VAL, CN, COMP, PORT, IDEA, BT (Backtest), W. Nicht heute: Login, Hosting, Orderausführung, Optionen, Anleihen.

## Struktur und Zuständigkeit
- `apps/web/`: Next.js, Frontend und Bedienung
- `apps/api/`: FastAPI mit `routers/`, `providers/` (ein Adapter je Quelle), `analytics/`, `tests/`
- `contracts/`: Beispielantworten als JSON, gemeinsame Grundlage für Frontend und Backend

Drei Personen arbeiten parallel. Ändere nur Dateien im Bereich der Person, für die du
arbeitest. Änderungen an `contracts/` vorher mit allen absprechen.

## API-Vertrag
- `GET /api/search?q=apple`
- `GET /api/profile/{symbol}`
- `GET /api/indices` (Kursleiste)
- `GET /api/bars/{symbol}?interval=1d&range=1y`
- `GET /api/intraday/{symbol}?range=1d` (Kurse innerhalb des Tages: 1h, 1d, 5d, 1mo)
- `GET /api/compare?symbols=AAPL,MSFT&range=1y` (COMP)
- `GET /api/portfolio?positions=AAPL:10,MSFT:5&range=1y` (PORT)
- `GET /api/valuation/{symbol}?growth=0.08&discountRate=0.09` (VAL)
- `GET /api/paper?sector=pharma` (Papierdepot: was aus den Ranglisten wurde)
- `GET /api/ideas?sector=pharma` (IDEA, Rangliste mit Begründung)
- `GET /api/backtest/momentum?sector=pharma` (Backtest, Grundlage für IDEA)
- `POST /api/valuation/{symbol}/rnpv` (VAL für Pharma, Wirkstoffe als JSON)
- `GET /api/fundamentals/{symbol}?period=annual` oder `period=quarterly`
- `GET /api/news/{symbol}`
- `GET` und `PUT /api/preferences` (Watchlist und Einstellungen)
- `WS /ws/quotes`, Client sendet `{"subscribe": ["AAPL", "BTC/USD"]}`

Jede REST-Antwort: `{"data": ..., "source": "sec", "asOf": "2026-12-22T21:00:00Z", "delayed": false}`

## Quellen
- Profil: Finnhub, SEC. Kurshistorie: yfinance, Ersatz Twelve Data. News: Finnhub.
- Abschlüsse: SEC EDGAR. Live-Kurse: Finnhub (US-Aktien), Kraken WebSocket v2 (Krypto).
- Limits: Finnhub 60/Minute und 50 Live-Symbole, SEC 10/Sekunde, Twelve Data 8/Minute und 800/Tag.
  Antworten cachen.

## Supabase
- Speichert Watchlist, Stückzahlen für PORT und Einstellungen je Person (`TERMINAL_PROFILE`). Ohne Zugangsdaten läuft alles, nur ohne Speichern.
- Nur das Backend greift zu, mit `SUPABASE_SECRET_KEY`. Neue Tabellen brauchen RLS und ausdrückliche Rechte für `service_role`.
- Papierdepot: `recorder.py` hält je Woche und Sektor die erste Rangliste fest. Einträge nie ändern oder löschen,
  sonst ist die Auswertung wertlos.
- Änderungen an der Datenbank nur als Datei in `supabase/migrations/`. Keine Kursdaten speichern (Lizenz).

## Regeln
- API-Keys nur im Backend aus `.env` lesen. Nie ins Frontend, in Logs oder ins Repo.
  Neue Variablen ohne Wert in `.env.example` ergänzen.
- Das Frontend ruft nur unser Backend auf, nie die Datenquellen direkt.
- Jede angezeigte Zahl hat Quelle und Zeitstempel. Fehlende Daten als fehlend zeigen, nie erfinden.
- Zahlen berechnet immer unser Code; ein Sprachmodell erklärt nur.
- Lightweight Charts verlangt einen sichtbaren Hinweis auf TradingView.
- Nur persönliche Nutzung: Die Gratislizenzen decken keine öffentliche Website ab.

## Starten und prüfen
- Alles zusammen: `start.bat` (Windows) oder `start.command` (Mac), Anleitung in `README.md`. Änderungen
  am Ablauf immer in `start.ps1` und `start.command` nachziehen. Die folgenden Befehle gelten in `apps/api/`.
- Start: `uv run uvicorn main:app --reload --port 8000`, Doku unter http://127.0.0.1:8000/docs
- Unter Windows `127.0.0.1` statt `localhost` verwenden, `localhost` kostet rund 2 Sekunden je Abruf.
- Prüfen: `uv run pytest -q` und `uv run ruff check .`
- Echte Quellen prüfen (Netz und Keys nötig, nicht in der CI): `uv run pytest -q -m live`

## SEC-Daten
- `period=annual` (mit `years`) und `period=quarterly` (mit `quarters`). `asOf=YYYY-MM-DD` liefert den Stand, der an dem Tag
  bekannt war. Backtests und Modelltraining müssen das nutzen, sonst fließt Zukunftswissen ein.
  `knownAsOf` in `data` nennt diesen Stichtag, `asOf` in der Hülle ist der Zeitpunkt des Abrufs.
- `asOf` schließt den ganzen Tag ein, viele Firmen melden aber erst nach Börsenschluss. Wer mit dem
  Schlusskurs von Tag T rechnet, nimmt deshalb `asOf` = T minus 1.
- Gewinn je Aktie und Aktienzahl sind um Splits bereinigt, aber erst ab der ersten Meldung nach dem
  Split. Für ein KGV zu einem früheren Datum müssen Kurs und Gewinn dieselbe Aktienbasis haben.
- Wachstum vergleicht nur Werte aus derselben Meldung. Es kann deshalb vom Verhältnis der gezeigten
  Beträge abweichen, etwa nach Abspaltungen (GE 2022).
- Bei Quartalen und Jahren ist `periodEnd` der Schlüssel, `fiscalYear` nur die Beschriftung.
- `derived: true` markiert berechnete Werte: Rohertrag, freier Cashflow, Schulden sowie Quartale,
  die nur kumuliert gemeldet wurden (vor allem Q4). Gewinn je Aktie wird für Q4 nie berechnet.
- `totalDebt` enthält Leasing nur, wenn die Firma es nicht getrennt meldet (z. B. L3Harris).
  Erkennbar an `CapitalLease` in `tags`.
- Vier Quartale ergeben nicht immer das Jahr: Firmen passen ältere Jahre später an, die Quartale nicht.
- Fehlende oder mehrdeutige Posten sind `null`, zum Beispiel die Schulden von GE. Firmen mit IFRS-Abschluss (z. B. TSM) werden noch nicht unterstützt.
