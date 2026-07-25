"""Shared test doubles."""

from __future__ import annotations

from app.market.interface import MarketDataSource


class RecordingMarketDataSource(MarketDataSource):
    """Fake MarketDataSource that records add/remove calls instead of streaming.

    Used to verify callers keep the live data source in sync with the
    persisted watchlist, without needing a real simulator loop.
    """

    def __init__(self) -> None:
        self.tickers: list[str] = []
        self.added: list[str] = []
        self.removed: list[str] = []

    async def start(self, tickers: list[str]) -> None:
        self.tickers = list(tickers)

    async def stop(self) -> None:
        pass

    async def add_ticker(self, ticker: str) -> None:
        self.added.append(ticker)
        if ticker not in self.tickers:
            self.tickers.append(ticker)

    async def remove_ticker(self, ticker: str) -> None:
        self.removed.append(ticker)
        if ticker in self.tickers:
            self.tickers.remove(ticker)

    def get_tickers(self) -> list[str]:
        return list(self.tickers)
