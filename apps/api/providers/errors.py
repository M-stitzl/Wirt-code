"""Fehler der Marktdatenquellen, mit dem passenden HTTP-Status für den Browser."""


class MarketError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
