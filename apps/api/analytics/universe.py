"""Feste Aktienlisten je Sektor für Backtest und IDEA, dazu der passende Sektor-ETF."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Sector:
    name: str
    benchmark: str
    symbols: tuple[str, ...]


SECTORS = {
    "pharma": Sector(
        "Pharma und Biotech",
        "PPH",
        ("LLY", "JNJ", "MRK", "PFE", "ABBV", "BMY", "AMGN", "GILD", "VRTX", "REGN", "BIIB",
         "MRNA", "ZTS", "ALNY", "INCY"),
    ),
    "defense": Sector(
        "Rüstung und Luftfahrt",
        "ITA",
        ("LMT", "RTX", "NOC", "GD", "LHX", "BA", "HII", "LDOS", "BAH", "CACI", "SAIC", "KTOS",
         "AVAV", "TXT", "HWM"),
    ),
    "ai": Sector(
        "KI und Halbleiter",
        "SMH",
        ("NVDA", "AVGO", "AMD", "MU", "MRVL", "QCOM", "INTC", "TXN", "TSM", "ASML", "MSFT",
         "GOOGL", "AMZN", "META", "PLTR"),
    ),
}
