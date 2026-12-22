# Frontend

Oberfläche des Terminals (Next.js). FA und DES (`app/company/`) zeigen echte Daten, sobald
das Backend auf Port 8000 läuft. Alles andere sind Beispieldaten am Anfang von `app/page.tsx`.

- Start: `npm ci`, dann `npm run dev`, danach http://127.0.0.1:3000 öffnen
- Prüfen: `npm run lint` und `npm run build`
- Vercel: Die `vercel.json` im Hauptordner baut `apps/web`. „Root Directory“ in Vercel leer lassen.
  Dort erscheinen nur Beispieldaten, weil das Backend nur lokal läuft.
- `vercel dev --local` bricht unter Windows ohne Entwicklermodus mit `EPERM … symlink` ab;
  `npm run dev` genügt.
