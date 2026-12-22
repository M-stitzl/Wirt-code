"""Einstellungen aus der .env im Projektordner. Keys bleiben im Backend."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

FINNHUB_API_KEY = os.getenv("FINNHUB_API_KEY", "")
# Die SEC bittet um einen Kontakt im User-Agent. Wer will, setzt ihn in der .env.
SEC_USER_AGENT = os.getenv("SEC_USER_AGENT") or "finance-terminal/0.1"
WEB_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]
