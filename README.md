# Finanzterminal

Ticker und Befehl eintippen, Enter, Ergebnis im Panel. Das Terminal läuft nur lokal.

> **Hinweis (23.12.2026):** Die Veröffentlichung über Vercel wird nicht weiter verfolgt. Das
> Vercel-Projekt ist gelöscht, die Website ist offline. Bitte nicht neu einrichten.

## Starten (Windows)

1. Einmalig in PowerShell installieren:
   ```
   winget install --id astral-sh.uv -e
   winget install --id OpenJS.NodeJS.LTS -e
   ```
2. `start.bat` doppelklicken. Beim ersten Mal wird `.env` angelegt und geöffnet: dort
   `FINNHUB_API_KEY` und `SEC_USER_AGENT` eintragen, speichern und `start.bat` erneut starten.
3. Der Browser öffnet http://127.0.0.1:3000. Oben rechts steht „Backend connected“.

## Starten (Mac)

1. Einmalig im Terminal installieren, mit Homebrew von https://brew.sh:
   ```
   brew install uv node
   ```
2. Das Repo mit `git clone` oder GitHub Desktop holen, nicht als ZIP: Heruntergeladene Skripte
   blockiert macOS.
3. `start.command` im Finder doppelklicken. Weiter wie unter Windows ab Schritt 2.

## Beenden und aktualisieren

Beenden: Strg+C (Mac: Control+C) oder das Fenster schließen.

Beim Start holt das Skript automatisch die neueste Version von `main`. Auf anderen Branches oder mit
eigenen, nicht committeten Änderungen passiert das nicht. Läuft das Terminal schon, zum Aktualisieren
schließen und neu starten.

Jeder nutzt seinen eigenen kostenlosen Key von https://finnhub.io, weil Finnhub das Teilen von Daten
nicht erlaubt. `.env` nie weitergeben oder einchecken.

## Watchlist speichern (freiwillig)

In `.env` eintragen: `TERMINAL_PROFILE` (dein Name, z. B. `stefan`), `SUPABASE_URL` und
`SUPABASE_SECRET_KEY` aus dem Supabase-Dashboard unter Project Settings > API Keys. Danach neu
starten. Der Secret Key öffnet die ganze Datenbank: nie einchecken oder weitergeben.

## Papierdepot (freiwillig)

Mit denselben Supabase-Angaben hält das Terminal jede Woche die Ranglisten aus `IDEA` fest und zeigt später,
was daraus wurde. Einmalig muss eine Person den Inhalt von
`supabase/migrations/20261223120000_idea_snapshots.sql` im Supabase-Dashboard unter SQL Editor ausführen.

Regeln und Aufbau: [CLAUDE.md](CLAUDE.md) · API-Antworten: [contracts/README.md](contracts/README.md)
