from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import requests

from .config import (
    COINGECKO_API_URL,
    HTTP_TIMEOUT_SECONDS,
    MARKET_CACHE_SECONDS,
    USER_AGENT,
)
from .db import Database
from .models import Asset, MarketQuote


@dataclass(frozen=True)
class MarketResult:
    quotes: dict[int, MarketQuote]
    error: str | None = None
    from_cache: bool = False


class MarketClient:
    def __init__(self, session: requests.Session | None = None) -> None:
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})

    def fetch_quotes(self, assets: list[Asset]) -> list[MarketQuote]:
        if not assets:
            return []
        response = self.session.get(
            f"{COINGECKO_API_URL}/coins/markets",
            params={
                "vs_currency": "usd",
                "ids": ",".join(asset.coingecko_id for asset in assets),
                "price_change_percentage": "24h,7d,30d",
                "precision": "full",
                "per_page": min(len(assets), 250),
            },
            timeout=HTTP_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        payload = response.json()
        by_coingecko_id = {asset.coingecko_id: asset for asset in assets}
        fetched_at = datetime.now(UTC).isoformat(timespec="seconds")
        quotes: list[MarketQuote] = []
        for value in payload:
            asset = by_coingecko_id.get(value.get("id"))
            if asset is None or value.get("current_price") is None:
                continue
            quotes.append(
                MarketQuote(
                    asset_id=asset.id,
                    price=Decimal(str(value["current_price"])),
                    change_24h=_decimal(value.get("price_change_percentage_24h_in_currency")),
                    change_7d=_decimal(value.get("price_change_percentage_7d_in_currency")),
                    change_30d=_decimal(value.get("price_change_percentage_30d_in_currency")),
                    provider_updated_at=str(value.get("last_updated") or fetched_at),
                    fetched_at=fetched_at,
                )
            )
        if not quotes:
            raise ValueError("CoinGecko returned no market data for the tracked assets")
        return quotes

    def search(self, query: str) -> list[dict[str, str]]:
        clean_query = query.strip()
        if len(clean_query) < 2:
            return []
        response = self.session.get(
            f"{COINGECKO_API_URL}/search",
            params={"query": clean_query},
            timeout=HTTP_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        values: list[dict[str, Any]] = response.json().get("coins", [])
        return [
            {
                "id": str(value["id"]),
                "name": str(value["name"]),
                "symbol": str(value["symbol"]).upper(),
                "rank": str(value.get("market_cap_rank") or "—"),
            }
            for value in values[:12]
        ]


class MarketService:
    def __init__(self, database: Database, client: MarketClient | None = None) -> None:
        self.database = database
        self.client = client or MarketClient()

    def quotes(self, assets: list[Asset], force: bool = False) -> MarketResult:
        asset_ids = [asset.id for asset in assets]
        cached = self.database.read_market_quotes(asset_ids)
        if not force and self._cache_is_current(cached, asset_ids):
            return MarketResult(cached, from_cache=True)
        try:
            fresh = self.client.fetch_quotes(assets)
            self.database.upsert_market_quotes(fresh)
            combined = {**cached, **{quote.asset_id: quote for quote in fresh}}
            return MarketResult(combined)
        except Exception as error:
            return MarketResult(cached, error=str(error)[:300], from_cache=True)

    @staticmethod
    def _cache_is_current(cached: dict[int, MarketQuote], asset_ids: list[int]) -> bool:
        if not asset_ids or any(asset_id not in cached for asset_id in asset_ids):
            return False
        now = datetime.now(UTC)
        return all(
            (now - datetime.fromisoformat(cached[asset_id].fetched_at.replace("Z", "+00:00"))).total_seconds()
            < MARKET_CACHE_SECONDS
            for asset_id in asset_ids
        )


def _decimal(value: object) -> Decimal | None:
    return Decimal(str(value)) if value is not None else None
