# Backend (FastAPI)

> **Noch nicht zusammengeführt:** Dieser Stand (`apps/api/app/`) entstand parallel zu `apps/api/main.py`.
> FA und DES gibt es deshalb doppelt, mit unterschiedlichem Antwortformat. Suche, GP, CN und W gibt es nur hier.

Braucht Python 3.13 und eine `.env` im Projektordner (Vorlage: `.env.example`).
Jeder nutzt einen eigenen `FINNHUB_API_KEY`.

Einmalig, in PowerShell aus `apps/api`:

    py -3.13 -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt

Starten:

    .venv\Scripts\python -m uvicorn app.main:app --port 8000

Interaktive Doku: http://localhost:8000/docs

Tests:

    .venv\Scripts\python -m pytest -m "not live"   # ohne Netz
    .venv\Scripts\python -m pytest -m live         # echte Quellen
