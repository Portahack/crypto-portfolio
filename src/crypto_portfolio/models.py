from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


ZERO = Decimal("0")


class TransactionKind(StrEnum):
    BUY = "buy"
    SELL = "sell"
    DEPOSIT = "deposit"
    WITHDRAWAL = "withdrawal"
    TRANSFER = "transfer"


@dataclass(frozen=True)
class Asset:
    id: int
    coingecko_id: str
    symbol: str
    name: str
    is_stablecoin: bool = False


@dataclass(frozen=True)
class Platform:
    id: int
    name: str


@dataclass(frozen=True)
class Transaction:
    id: int | None
    kind: TransactionKind
    asset_id: int
    amount: Decimal
    occurred_at: str
    platform_id: int
    quote_asset_id: int | None = None
    quote_amount: Decimal | None = None
    destination_platform_id: int | None = None
    fee_amount: Decimal = ZERO
    fee_asset_id: int | None = None
    cost_basis_usd: Decimal | None = None
    notes: str = ""


@dataclass(frozen=True)
class MarketQuote:
    asset_id: int
    price: Decimal
    change_24h: Decimal | None
    change_7d: Decimal | None
    change_30d: Decimal | None
    provider_updated_at: str
    fetched_at: str
