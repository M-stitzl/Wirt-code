"""Risikogewichteter Barwert (rNPV) je Wirkstoff, für Pharma und Biotech.

Umsatz, Zeitplan und Kosten gibt der Nutzer vor, denn keine freie Quelle kennt sie. Beträge in
USD, Raten als Anteile (0.1 = 10 %).
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

# Wahrscheinlichkeit der Zulassung ab Beginn der jeweiligen Phase, Schnitt aller Krankheiten.
# Quelle: BIO, Informa, QLS: Clinical Development Success Rates 2011-2020, Seite 11.
APPROVAL_CHANCE = {
    "phase1": 0.079, "phase2": 0.151, "phase3": 0.524, "filed": 0.906, "approved": 1.0,
}
DISCOUNT_RATE = 0.10
MARGIN = 0.35
YEARS_TO_PEAK = 5
RETAINED_AFTER_PATENT = 0.4  # Umsatz, der nach Patentablauf je Jahr übrig bleibt
TAIL_YEARS = 10  # danach zählt der Restumsatz nicht mehr


@dataclass(frozen=True)
class Drug:
    name: str
    probability: float
    peak_sales: float
    launch_year: int
    patent_expiry: int
    years_to_peak: int
    margin: float
    development_costs: float


def sales(drug: Drug, year: int) -> float:
    """Umsatz im Erfolgsfall: linearer Anstieg, dann Höchstwert, nach Patentablauf Verfall."""
    if year < drug.launch_year or year > drug.patent_expiry + TAIL_YEARS:
        return 0.0
    ramp = min(1.0, (year - drug.launch_year + 1) / drug.years_to_peak)
    return drug.peak_sales * ramp * RETAINED_AFTER_PATENT ** max(0, year - drug.patent_expiry)


def discount(year: int, today: date, rate: float) -> tuple[float, float]:
    """(Anteil des Jahres, der noch vor uns liegt; Abzinsung auf die Mitte dieses Anteils)."""
    rest = (date(today.year + 1, 1, 1) - today).days / 365.25
    if year == today.year:
        return rest, (1 + rate) ** (-rest / 2)
    return 1.0, (1 + rate) ** -(rest + (year - today.year - 1) + 0.5)


def cost_present_value(drug: Drug, today: date, rate: float) -> float:
    """Entwicklungskosten gleichmäßig bis zum Marktstart. Sie zählen voll, auch wenn der
    Wirkstoff scheitert: das ist vorsichtig gerechnet."""
    years = range(today.year, max(drug.launch_year, today.year + 1))
    weights = {year: discount(year, today, rate) for year in years}
    per_year = drug.development_costs / sum(part for part, _ in weights.values())
    return sum(per_year * part * factor for part, factor in weights.values())


def success_present_value(drug: Drug, today: date, rate: float) -> float:
    years = range(today.year, drug.patent_expiry + TAIL_YEARS + 1)
    return sum(
        sales(drug, year) * drug.margin * part * factor
        for year in years
        for part, factor in [discount(year, today, rate)]
    )


def overhead_present_value(drugs: list[Drug], per_year: float, today: date, rate: float) -> float:
    """Gemeinkosten bis zum letzten Patentablauf."""
    last = max(drug.patent_expiry for drug in drugs)
    return sum(
        per_year * part * factor
        for year in range(today.year, last + 1)
        for part, factor in [discount(year, today, rate)]
    )


def value_pipeline(
    drugs: list[Drug],
    *,
    today: date,
    rate: float,
    overhead: float,
    net_debt: float,
    shares: float,
    price: float,
) -> dict[str, Any]:
    def total(rate_: float, scale: float = 1.0, fixed: dict[str, float] | None = None) -> float:
        """Eigenkapitalwert; `fixed` setzt einzelne Wahrscheinlichkeiten auf 0 oder 1."""
        chances = {d.name: d.probability for d in drugs} | (fixed or {})
        value = sum(
            success_present_value(d, today, rate_) * scale * chances[d.name]
            - cost_present_value(d, today, rate_)
            for d in drugs
        )
        return value - overhead_present_value(drugs, overhead, today, rate_) - net_debt

    def per_share(value: float) -> float:
        return round(max(0.0, value / shares), 2)

    rates, scales = [rate - 0.02, rate, rate + 0.02], [0.8, 1.0, 1.2]
    grid = [[per_share(total(r, s)) for s in scales] for r in rates]
    rows = []
    for drug in drugs:
        success = success_present_value(drug, today, rate)
        cost = cost_present_value(drug, today, rate)
        worth = success * drug.probability - cost
        rows.append(
            {
                "name": drug.name,
                "probability": drug.probability,
                "npvIfApproved": round(success - cost),
                "rnpv": round(worth),
                "rnpvPerShare": round(worth / shares, 2),
                # Aktienwert, sobald feststeht, ob dieser Wirkstoff zugelassen wird.
                "sharePriceIfApproved": per_share(total(rate, fixed={drug.name: 1.0})),
                "sharePriceIfFailed": per_share(total(rate, fixed={drug.name: 0.0})),
                "years": [
                    {
                        "year": year,
                        "sales": round(sales(drug, year)),
                        "riskedSales": round(sales(drug, year) * drug.probability),
                    }
                    for year in range(today.year, drug.patent_expiry + 6)
                ],
            }
        )
    equity = total(rate)
    return {
        "perShare": grid[1][1],
        "low": min(map(min, grid)),
        "high": max(map(max, grid)),
        "upside": round(grid[1][1] / price - 1, 4),
        "equityValue": round(equity),
        "overheadValue": round(-overhead_present_value(drugs, overhead, today, rate)),
        "drugs": rows,
        "sensitivity": {
            "discountRates": [round(r, 4) for r in rates],
            "peakSalesFactors": scales,
            "perShare": grid,
        },
    }
