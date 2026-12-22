"""Erkennt Aktiensplits in den SEC-Meldungen.

Nach einem Split meldet eine Firma dieselben Zeiträume noch einmal mit neuer Aktienzahl und
neuem Gewinn je Aktie. Aus diesen Doppelmeldungen lesen wir Zeitpunkt und Verhältnis ab.
"""

import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import combinations, pairwise

COMMON_RATIOS = (1.25, 4 / 3, 1.5, 2.5, *(float(n) for n in range(2, 51)), 60.0, 75.0, 80.0, 100.0)


@dataclass(frozen=True)
class Window:
    """Zwischen `last_old` und `first_new` (Meldedaten) hat sich die Aktienbasis geändert."""

    last_old: str
    first_new: str
    ratio: float

    def overlaps(self, other: "Window") -> bool:
        return self.last_old < other.first_new and other.last_old < self.first_new

    def narrowed(self, other: "Window") -> "Window":
        return Window(
            max(self.last_old, other.last_old), min(self.first_new, other.first_new), self.ratio
        )


@dataclass(frozen=True)
class ShareBasis:
    splits: tuple[Window, ...] = ()
    breaks: tuple[Window, ...] = ()
    levels: dict[str, float] = field(default_factory=dict)  # Meldedatum -> Aktienzahl

    def factor(self, filed: str) -> float | None:
        """Umrechnung auf die neueste Aktienbasis, None wenn sie unbekannt ist."""
        if any(filed < b.first_new for b in self.breaks):
            return None
        factor = 1.0
        for split in self.splits:
            if filed <= split.last_old:
                factor *= split.ratio
            elif filed < split.first_new:
                converted = self._is_converted(filed, split)
                if converted is None:
                    return None
                factor *= 1 if converted else split.ratio
        return factor

    def _is_converted(self, filed: str, split: Window) -> bool | None:
        """Meldungen zwischen den beiden Belegen: Das Niveau der Aktienzahl zeigt die Basis."""
        old, now = self.levels.get(split.last_old), self.levels.get(filed)
        if not old or not now:
            return False
        moved = math.log(now / old) / math.log(split.ratio)
        if moved < 0.35:
            return False
        return True if moved > 0.65 else None


def _same(a: float, b: float, tolerance: float = 0.02) -> bool:
    return abs(a / b - 1) <= tolerance


def _common_ratio(ratio: float, tolerance: float = 0.01) -> float | None:
    for candidate in COMMON_RATIOS:
        if _same(ratio, candidate, tolerance):
            return candidate
        if _same(ratio, 1 / candidate, tolerance):
            return 1 / candidate
    return None


def _by_period(rows: Iterable[dict]) -> dict[tuple[str, str], list[dict]]:
    periods: dict[tuple[str, str], dict[str, dict]] = defaultdict(dict)
    for row in sorted(rows, key=lambda r: r["filed"]):
        # Berichtigungen nach einem Split nennen teils noch die alte Aktienbasis.
        if "start" in row and row["val"] and not row["form"].endswith("/A"):
            periods[row["start"], row["end"]][row["accn"]] = row
    return {period: list(reports.values()) for period, reports in periods.items()}


def _eps_change(old: float, new: float) -> tuple[float, float] | None:
    """Wie stark sich die Aktienzahl laut Gewinn je Aktie geändert hat, mit Rundungsfehler."""
    if old * new <= 0:
        return None
    return old / new, 0.01 + 0.005 / abs(old) + 0.005 / abs(new)


def _observe(shares: list[dict], eps: list[dict]) -> tuple[list[Window], list[Window]]:
    eps_periods = _by_period(eps)
    share_periods = _by_period(shares)
    splits, breaks = [], []

    for period, reports in share_periods.items():
        eps_values = {r["accn"]: r["val"] for r in eps_periods.get(period, [])}
        for old, new in pairwise(reports):
            ratio = new["val"] / old["val"]
            if ratio <= 0 or 0.8 < ratio < 1.25 * 0.99 or old["filed"] == new["filed"]:
                continue
            change = None
            if old["accn"] in eps_values and new["accn"] in eps_values:
                change = _eps_change(eps_values[old["accn"]], eps_values[new["accn"]])
            confirmed = False
            if change:
                eps_ratio, error = change
                confirmed = _same(eps_ratio, ratio, error)
                if not confirmed and _same(eps_ratio, 1, error):
                    continue  # Nur die Aktienzahl wurde berichtigt, etwa falsche Einheit.
            exact = _common_ratio(ratio)
            if exact:
                splits.append(Window(old["filed"], new["filed"], exact))
            elif confirmed and change[1] < 0.05 and 0.02 <= ratio <= 50:
                splits.append(Window(old["filed"], new["filed"], ratio))
            else:
                breaks.append(Window(old["filed"], new["filed"], 1.0))

    # Manche Firmen melden die Aktienzahl nicht durchgehend, den Gewinn je Aktie aber schon.
    by_eps: dict[float, list[Window]] = defaultdict(list)
    for period, reports in eps_periods.items():
        known = {r["accn"] for r in share_periods.get(period, [])}
        for old, new in pairwise(reports):
            if {old["accn"], new["accn"]} <= known or old["filed"] == new["filed"]:
                continue
            change = _eps_change(old["val"], new["val"])
            if change and change[1] < 0.03 and not 0.7 < change[0] < 1.45:
                exact = _common_ratio(change[0], change[1])
                if exact:
                    by_eps[exact].append(Window(old["filed"], new["filed"], exact))
    # Ein einzelner Zeitraum kann auch berichtigt sein (Merck nach der Fusion 2009).
    splits += [window for windows in by_eps.values() if len(windows) > 1 for window in windows]
    return splits, breaks


def _merge(windows: list[Window]) -> list[Window]:
    """Ein Split erscheint in vielen Zeiträumen, zwei Splits in einem Jahr auch als Produkt."""
    merged: list[Window] = []
    # Kleine Verhältnisse zuerst, damit ein Produkt aus bereits bekannten Splits erkennbar ist.
    for window in sorted(windows, key=lambda w: (round(abs(math.log(w.ratio)), 2), w.first_new)):
        near = [m for m in merged if m.overlaps(window)]
        same = next((m for m in near if _same(m.ratio, window.ratio)), None)
        if same:
            merged[merged.index(same)] = same.narrowed(window)
            continue
        products = (
            math.prod(m.ratio for m in group)
            for size in range(2, len(near) + 1)
            for group in combinations(near, size)
        )
        if any(_same(product, window.ratio) for product in products):
            continue
        inside = [
            m for m in near if window.last_old <= m.last_old and m.first_new <= window.first_new
        ]
        rest = window.ratio / math.prod(m.ratio for m in inside)
        merged.append(Window(window.last_old, window.first_new, rest))
    return merged


def find_share_basis(pairs: Iterable[tuple[list[dict], list[dict]]]) -> ShareBasis:
    """`pairs`: je Art (verwässert, unverwässert) die Zeilen für Aktienzahl und Gewinn je Aktie."""
    splits: list[Window] = []
    breaks: list[Window] = []
    levels: dict[str, tuple[str, str, float]] = {}
    for shares, eps in pairs:
        if not levels:
            for row in shares:
                if "start" in row and row["val"] > 0:
                    newest = (row["end"], row["start"], row["val"])
                    levels[row["filed"]] = max(levels.get(row["filed"], newest), newest)
        found, unclear = _observe(shares, eps)
        splits += found
        breaks += unclear
    # Fällt ein Split mit einer Fusion zusammen (Sirius XM 2024), ist sein Verhältnis unklar.
    clear = [s for s in splits if not any(s.overlaps(b) for b in breaks)]
    return ShareBasis(
        tuple(_merge(clear)),
        tuple(_merge(breaks)),
        {filed: value for filed, (_, _, value) in levels.items()},
    )
