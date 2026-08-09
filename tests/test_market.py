from datetime import UTC, datetime
from decimal import Decimal

from crypto_portfolio.db import Database
from crypto_portfolio.market import MarketClient, MarketService
from crypto_portfolio.models import Asset, MarketQuote


class Response:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self.payload


class Session:
    def __init__(self, payload):
        self.payload = payload
        self.headers = {}
        self.calls = 0

    def get(self, *args, **kwargs):
        self.calls += 1
        return Response(self.payload)


def test_market_client_parses_price_performance() -> None:
    session = Session(
        [
            {
                "id": "bitcoin",
                "current_price": 75000.25,
                "price_change_percentage_24h_in_currency": -1.25,
                "price_change_percentage_7d_in_currency": 3.5,
                "price_change_percentage_30d_in_currency": 10,
                "last_updated": "2026-07-29T12:00:00Z",
            }
        ]
    )
    quote = MarketClient(session).fetch_quotes([Asset(1, "bitcoin", "BTC", "Bitcoin")])[0]

    assert quote.price == Decimal("75000.25")
    assert quote.change_24h == Decimal("-1.25")
    assert quote.change_7d == Decimal("3.5")
    assert quote.change_30d == Decimal("10")


def test_market_service_uses_fresh_cache_without_request(tmp_path) -> None:
    database = Database(tmp_path / "portfolio.db")
    btc = next(asset for asset in database.list_assets() if asset.symbol == "BTC")
    now = datetime.now(UTC).isoformat(timespec="seconds")
    database.upsert_market_quotes(
        [MarketQuote(btc.id, Decimal("70000"), None, None, None, now, now)]
    )
    session = Session([])

    result = MarketService(database, MarketClient(session)).quotes([btc])

    assert result.from_cache is True
    assert result.quotes[btc.id].price == Decimal("70000")
    assert session.calls == 0


def test_market_service_falls_back_to_saved_quote_on_error(tmp_path) -> None:
    database = Database(tmp_path / "portfolio.db")
    btc = next(asset for asset in database.list_assets() if asset.symbol == "BTC")
    database.upsert_market_quotes(
        [
            MarketQuote(
                btc.id,
                Decimal("68000"),
                None,
                None,
                None,
                "2020-01-01T00:00:00+00:00",
                "2020-01-01T00:00:00+00:00",
            )
        ]
    )
    session = Session([])

    result = MarketService(database, MarketClient(session)).quotes([btc])

    assert result.error == "CoinGecko returned no market data for the tracked assets"
    assert result.quotes[btc.id].price == Decimal("68000")
    assert result.from_cache is True
