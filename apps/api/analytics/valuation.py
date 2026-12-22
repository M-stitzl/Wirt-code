"""Bewertung für VAL: DCF, umgekehrter DCF und Vergleich mit ähnlichen Firmen.

Alle Annahmen stehen offen im Ergebnis und nennen ihre Herkunft: `reported` (aus Meldungen
berechnet), `default` (feste Startannahme von uns) oder `user` (vom Nutzer gesetzt).
Raten sind Anteile (0.09 = 9 %), Werte je Aktie in USD.
"""

from collections.abc import Callable
from datetime import date
from statistics import median, quantiles
from typing import Any

YEARS = 10
FULL_GROWTH_YEARS = 5  # danach sinkt das Wachstum gleichmäßig auf das ewige Wachstum
DISCOUNT_RATE = 0.09
TERMINAL_GROWTH = 0.025
MIN_SPREAD = 0.02  # Abstand von Zins und ewigem Wachstum, sonst explodiert der Endwert
GROWTH_RANGE = (-0.05, 0.25)  # Grenzen für das aus der Vergangenheit abgeleitete Wachstum
IMPLIED_RANGE = (-0.5, 1.0)
MIN_PEERS = 3


def _value(period: dict, name: str) -> float | None:
    entry = period["items"].get(name)
    return entry["value"] if entry else None


def _days(earlier: str, later: str) -> int:
    return (date.fromisoformat(later) - date.fromisoformat(earlier)).days


def trailing_year(quarters: list[dict], annual: list[dict], name: str) -> dict[str, Any] | None:
    """Summe der letzten vier Quartale, sonst der letzte Jahreswert."""
    recent = quarters[:4]
    values = [_value(q, name) for q in recent]
    if (
        len(recent) == 4
        and None not in values
        and 250 <= _days(recent[3]["periodEnd"], recent[0]["periodEnd"]) <= 290
    ):
        return {"value": sum(values), "periodEnd": recent[0]["periodEnd"], "basis": "ttm"}
    value = _value(annual[0], name) if annual else None
    if value is None:
        return None
    return {"value": value, "periodEnd": annual[0]["periodEnd"], "basis": "annual"}


def past_growth(annual: list[dict]) -> float | None:
    """Jährliches Umsatzwachstum über bis zu drei Jahre."""
    known = [(p["periodEnd"], _value(p, "revenue")) for p in annual[:4]]
    known = [(end, value) for end, value in known if value and value > 0]
    if len(known) < 2:
        return None
    years = _days(known[-1][0], known[0][0]) / 365.25
    return (known[0][1] / known[-1][1]) ** (1 / years) - 1


def usual_margin(annual: list[dict]) -> float | None:
    """Durchschnittliche Marge des freien Cashflows über bis zu vier Jahre."""
    margins = [
        _value(p, "freeCashFlow") / _value(p, "revenue")
        for p in annual[:4]
        if _value(p, "freeCashFlow") is not None and (_value(p, "revenue") or 0) > 0
    ]
    return sum(margins) / len(margins) if len(margins) >= 3 else None


def share_count(
    quarters: list[dict], cover: float | None, price: float, market_cap: float | None
) -> dict[str, Any] | None:
    """Verwässerte Aktienzahl, geprüft am Börsenwert (Aktienklassen, frische Splits)."""
    diluted = next((v for q in quarters[:4] if (v := _value(q, "sharesDiluted"))), None)
    for value, basis in ((diluted, "diluted"), (cover, "cover")):
        if value and (market_cap is None or abs(value * price / market_cap - 1) <= 0.25):
            return {"value": value, "basis": basis}
    if market_cap:
        return {"value": market_cap / price, "basis": "marketCap"}
    return None


def growth_path(growth: float, terminal: float) -> list[float]:
    steps = YEARS - FULL_GROWTH_YEARS + 1
    fade = [growth + (terminal - growth) * i / steps for i in range(1, steps)]
    return [growth] * FULL_GROWTH_YEARS + fade


def enterprise_value(
    revenue: float, margin: float, growth: float, rate: float, terminal: float
) -> tuple[float, float]:
    """Barwert aller freien Cashflows und davon der Anteil des Endwerts."""
    present, factor = 0.0, 1.0
    for step in growth_path(growth, terminal):
        revenue *= 1 + step
        factor /= 1 + rate
        present += revenue * margin * factor
    end = revenue * margin * (1 + terminal) / (rate - terminal) * factor
    return present + end, end / (present + end)


def solve_growth(target: float, value_at: Callable[[float], float]) -> float | None:
    """Wachstum, bei dem der DCF genau `target` ergibt; None außerhalb sinnvoller Grenzen."""
    low, high = IMPLIED_RANGE
    if not value_at(low) <= target <= value_at(high):
        return None
    for _ in range(60):
        middle = (low + high) / 2
        if value_at(middle) < target:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def discounted_cash_flow(
    assumptions: dict[str, float], net_debt: float, shares: float, price: float
) -> dict[str, Any]:
    revenue, margin = assumptions["revenue"], assumptions["fcfMargin"]
    growth, rate = assumptions["growth"], assumptions["discountRate"]
    terminal = assumptions["terminalGrowth"]

    def per_share(g: float, r: float) -> float:
        total, _ = enterprise_value(revenue, margin, g, r, terminal)
        return max(0.0, (total - net_debt) / shares)

    total, terminal_share = enterprise_value(revenue, margin, growth, rate, terminal)
    rates = [rate - 0.01, rate, rate + 0.01]
    growths = [growth - 0.03, growth, growth + 0.03]
    grid = [[round(per_share(g, r), 2) for g in growths] for r in rates]

    def signed(g: float) -> float:
        return (enterprise_value(revenue, margin, g, rate, terminal)[0] - net_debt) / shares

    implied = solve_growth(price, signed)
    return {
        "perShare": grid[1][1],
        "low": min(map(min, grid)),
        "high": max(map(max, grid)),
        "enterpriseValue": round(total),
        "equityValue": round(total - net_debt),
        # Ein hoher Anteil heißt: Der Wert hängt vor allem an der fernen Zukunft.
        "terminalShare": round(terminal_share, 4),
        "impliedGrowth": None if implied is None else round(implied, 4),
        "sensitivity": {
            "discountRates": [round(r, 4) for r in rates],
            "growthRates": [round(g, 4) for g in growths],
            "perShare": grid,
        },
    }


def peer_range(values: list[float | None]) -> dict[str, float] | None:
    """Mittlere Hälfte der positiven Werte, damit einzelne Ausreißer nicht stören."""
    usable = [v for v in values if v is not None and v > 0]
    if len(usable) < MIN_PEERS:
        return None
    lower, _, upper = quantiles(usable, n=4, method="inclusive")
    return {"low": lower, "mid": median(usable), "high": upper, "count": len(usable)}


def multiple_method(
    name: str, peers: dict[str, dict], key: str, base: float | None, debt: float | None,
    shares: float,
) -> dict[str, Any] | None:
    """Wert je Aktie, wenn die Firma so bewertet wäre wie ihre Vergleichsfirmen."""
    spread = peer_range([m.get(key) for m in peers.values()])
    if spread is None or base is None or base <= 0 or debt is None:
        return None
    return {
        "method": name,
        **{
            k: round(max(0.0, (spread[k] * base - debt) / shares), 2)
            for k in ("low", "mid", "high")
        },
        "multiple": {k: round(spread[k], 2) for k in ("low", "mid", "high")},
        "peerCount": spread["count"],
    }


def value_company(
    *,
    quarters: list[dict],
    annual: list[dict],
    cover_shares: float | None,
    price: float,
    metrics: dict[str, Any],
    peers: dict[str, dict],
    financial: bool,
    chosen: dict[str, float | None],
) -> dict[str, Any]:
    notes: list[str] = []
    cap = metrics.get("marketCapitalization")
    cap = cap * 1e6 if cap else None
    shares = share_count(quarters, cover_shares, price, cap)
    revenue = trailing_year(quarters, annual, "revenue")
    income = trailing_year(quarters, annual, "netIncome")
    cash_flow = trailing_year(quarters, annual, "freeCashFlow")

    newest = next(iter(quarters or annual), None)
    debt = _value(newest, "totalDebt") if newest else None
    cash = _value(newest, "cash") if newest else None
    enterprise = metrics.get("enterpriseValue")
    if financial:
        net_debt = None
    elif debt is not None and cash is not None:
        net_debt = {"value": debt - cash, "source": "sec"}
    elif enterprise and cap:
        net_debt = {"value": enterprise * 1e6 - cap, "source": "finnhub"}
    else:
        net_debt = None

    def assumption(name: str, fallback: float | None, origin: str) -> dict[str, Any]:
        if chosen.get(name) is not None:
            return {"value": chosen[name], "source": "user"}
        return {"value": None if fallback is None else round(fallback, 4), "source": origin}

    measured = past_growth(annual)
    growth = None if measured is None else min(max(measured, GROWTH_RANGE[0]), GROWTH_RANGE[1])
    margin = None
    if revenue and cash_flow and revenue["value"] > 0:
        same_period = revenue["periodEnd"] == cash_flow["periodEnd"]
        if same_period and revenue["basis"] == cash_flow["basis"]:
            margin = cash_flow["value"] / revenue["value"]
    assumptions = {
        "growth": assumption("growth", growth, "reported"),
        "fcfMargin": assumption("fcfMargin", margin, "reported"),
        "discountRate": assumption("discountRate", DISCOUNT_RATE, "default"),
        "terminalGrowth": assumption("terminalGrowth", TERMINAL_GROWTH, "default"),
    }

    dcf, dcf_missing = None, None
    used = {name: entry["value"] for name, entry in assumptions.items()}
    if financial:
        dcf_missing = "Für Banken und Versicherer ist ein DCF auf freien Cashflow nicht sinnvoll."
    elif not shares or not revenue or not net_debt or None in used.values():
        dcf_missing = "Umsatz, Cashflow, Schulden oder Aktienzahl fehlen in den Meldungen."
    elif used["fcfMargin"] <= 0:
        dcf_missing = (
            "Der freie Cashflow ist negativ. Mit einer eigenen fcfMargin lässt sich rechnen; "
            "für Biotech passt eine Bewertung je Wirkstoff (rNPV) besser."
        )
    else:
        dcf = discounted_cash_flow(
            {**used, "revenue": revenue["value"]}, net_debt["value"], shares["value"], price
        )
        if growth != measured and chosen.get("growth") is None:
            notes.append(
                f"Das Umsatzwachstum der letzten Jahre ({measured:.0%}) wurde für den DCF auf "
                f"{growth:.0%} begrenzt."
            )
        usual = usual_margin(annual)
        if chosen.get("fcfMargin") is None and usual and abs(margin / usual - 1) > 0.3:
            notes.append(
                f"Vom Umsatz bleiben derzeit {margin:.0%} als freier Cashflow, im Schnitt der "
                f"letzten Jahre waren es {usual:.0%}. Der DCF schreibt den heutigen Wert fort; "
                "mit fcfMargin lässt sich ein anderer ansetzen."
            )
        if dcf["terminalShare"] > 0.75:
            notes.append("Mehr als drei Viertel des DCF-Werts liegen im Endwert nach Jahr 10.")

    # EBITDA steht nicht in den SEC-Posten; Finnhub nennt Firmenwert und Vielfaches.
    ev_ebitda = metrics.get("evEbitdaTTM")
    ebitda = enterprise * 1e6 / ev_ebitda if enterprise and ev_ebitda else None
    operating = trailing_year(quarters, annual, "operatingIncome")
    if ebitda and operating and operating["value"] < 0:
        ebitda = None  # Finnhub meldet bei Verlustfirmen teils ein positives EBITDA.
        notes.append("Kein EV/EBITDA, weil die Firma operativ Verlust macht.")
    methods: list[dict[str, Any] | None] = []
    if dcf:
        methods.append(
            {"method": "dcf", "low": dcf["low"], "mid": dcf["perShare"], "high": dcf["high"]}
        )
    if shares:
        count = shares["value"]
        bridge = net_debt["value"] if net_debt else None
        methods += [
            multiple_method("pe", peers, "peTTM", income and income["value"], 0.0, count),
            multiple_method(
                "evRevenue", peers, "evRevenueTTM", revenue and revenue["value"], bridge, count
            ),
            multiple_method("evEbitda", peers, "evEbitdaTTM", ebitda, bridge, count),
        ]
    low, high = metrics.get("52WeekLow"), metrics.get("52WeekHigh")
    # Bei Berkshire B nennt Finnhub die Spanne der A-Aktie: Sie muss zum Kurs passen.
    if low and high and low * 0.9 <= price <= high * 1.1:
        # Kein Wertmaß, nur zur Einordnung im Football Field.
        methods.append({"method": "range52Week", "low": low, "mid": None, "high": high})
    if len(peers) < MIN_PEERS:
        notes.append(f"Weniger als {MIN_PEERS} Vergleichsfirmen: keine Bewertung über Multiples.")

    football = [m for m in methods if m]
    for entry in football:
        mid = entry["mid"]
        entry["upside"] = None if mid is None else round(mid / price - 1, 4)
    return {
        "price": price,
        "inputs": {
            "revenue": revenue, "netIncome": income, "freeCashFlow": cash_flow,
            "netDebt": net_debt, "shares": shares,
        },
        "assumptions": assumptions,
        "footballField": football,
        "dcf": dcf,
        "dcfUnavailable": dcf_missing,
        "peers": [
            {
                "symbol": symbol,
                "pe": m.get("peTTM"),
                "evRevenue": m.get("evRevenueTTM"),
                "evEbitda": m.get("evEbitdaTTM"),
            }
            for symbol, m in peers.items()
        ],
        "notes": notes,
    }
