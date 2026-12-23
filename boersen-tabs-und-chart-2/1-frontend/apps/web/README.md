# Frontend

Oberfläche des Terminals (Next.js). Lokal zeigt sie echte Daten, sobald das Backend auf Port 8000
läuft; oben rechts steht dann „Backend connected“. Ohne Backend melden die Panels den Fehler, FA und
DES zeigen gekennzeichnete Beispielwerte. Öffentlich (Vercel) sind alle Daten erfunden („Sample data“).

- `app/page.tsx`: Seite, Suche und Tabs · `app/company/`: FA und DES
- `components/`: Chart, News, Markets, Einschätzung · `lib/api.ts`: Abrufe und Live-Kurse
- `components/chart-panel.tsx`: Zeiträume und Live-Ansicht · `lib/exchanges.ts`: Börsen-Tabs
- `lib/demo.ts`: Beispieldaten

Die Befehle GP, DES, FA, CN und W gehen im Suchfeld, z. B. `AAPL FA` (Taste `/`). Live, 1D, 1W und
stündliche Kurse in 1M brauchen `GET /api/intraday/{symbol}`. Fehlt der Endpunkt, sagt die Seite das.

- Start: `npm ci`, dann `npm run dev`, danach http://127.0.0.1:3000 öffnen
- Prüfen: `npm run lint` und `npm run build`
- Vercel: Die `vercel.json` im Hauptordner baut `apps/web`. „Root Directory“ in Vercel leer lassen.
  Dort erscheinen nur Beispieldaten, weil das Backend nur lokal läuft.
- `vercel dev --local` bricht unter Windows ohne Entwicklermodus mit `EPERM … symlink` ab;
  `npm run dev` genügt.
