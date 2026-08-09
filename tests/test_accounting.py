from decimal import Decimal

import pytest

from crypto_portfolio.accounting import LedgerError, LedgerService
from crypto_portfolio.db import Database
from crypto_portfolio.models import Transaction, TransactionKind


def transaction(
    *,
    kind: TransactionKind,
    asset_id: int,
    amount: str,
    occurred_at: str,
    platform_id: int,
    quote_asset_id: int | None = None,
    quote_amount: str | None = None,
    destination_platform_id: int | None = None,
    fee_amount: str = "0",
    fee_asset_id: int | None = None,
    cost_basis_usd: str | None = None,
) -> Transaction:
    return Transaction(
        id=None,
        kind=kind,
        asset_id=asset_id,
        amount=Decimal(amount),
        occurred_at=occurred_at,
        platform_id=platform_id,
        quote_asset_id=quote_asset_id,
        quote_amount=Decimal(quote_amount) if quote_amount is not None else None,
        destination_platform_id=destination_platform_id,
        fee_amount=Decimal(fee_amount),
        fee_asset_id=fee_asset_id,
        cost_basis_usd=Decimal(cost_basis_usd) if cost_basis_usd is not None else None,
    )


def ids(database: Database) -> dict[str, int]:
    return {asset.symbol: asset.id for asset in database.list_assets()}


def test_weighted_average_partial_sale_and_quote_fee(tmp_path) -> None:
    database = Database(tmp_path / "portfolio.db")
    exchange = database.add_platform("Kraken")
    asset = ids(database)
    service = LedgerService(database)

    service.add(
        transaction(
            kind=TransactionKind.DEPOSIT,
            asset_id=asset["USDT"],
            amount="2000",
            occurred_at="2026-01-01T10:00:00",
            platform_id=exchange.id,
        )
    )
    service.add(
        transaction(
            kind=TransactionKind.BUY,
            asset_id=asset["BTC"],
            amount="0.1",
            quote_asset_id=asset["USDT"],
            quote_amount="500",
            occurred_at="2026-01-02T10:00:00",
            platform_id=exchange.id,
        )
    )
    service.add(
        transaction(
            kind=TransactionKind.BUY,
            asset_id=asset["BTC"],
            amount="0.1",
            quote_asset_id=asset["USDT"],
            quote_amount="700",
            occurred_at="2026-01-03T10:00:00",
            platform_id=exchange.id,
        )
    )
    service.add(
        transaction(
            kind=TransactionKind.SELL,
            asset_id=asset["BTC"],
            amount="0.05",
            quote_asset_id=asset["USDT"],
            quote_amount="400",
            fee_amount="2",
            fee_asset_id=asset["USDT"],
            occurred_at="2026-01-04T10:00:00",
            platform_id=exchange.id,
        )
    )

    portfolio = service.portfolio()
    btc = portfolio.holdings[asset["BTC"]]
    assert btc.quantity == Decimal("0.15")
    assert btc.cost_basis == Decimal("900")
    assert btc.average_cost == Decimal("6000")
    assert btc.realized_pnl == Decimal("98")
    assert portfolio.platform_balances[(exchange.id, asset["USDT"])] == Decimal("1198")
    assert portfolio.fees_usd == Decimal("2")


def test_base_coin_buy_fee_raises_average_cost(tmp_path) -> None:
    database = Database(tmp_path / "portfolio.db")
    exchange = database.add_platform("Coinbase")
    asset = ids(database)
    service = LedgerService(database)
    service.add(
        transaction(
            kind=TransactionKind.DEPOSIT,
            asset_id=asset["USDC"],
            amount="1000",
            occurred_at="2026-01-01T00:00:00",
            platform_id=exchange.id,
        )
    )
    service.add(
        transaction(
            kind=TransactionKind.BUY,
            asset_id=asset["BTC"],
            amount="0.01",
            quote_asset_id=asset["USDC"],
            quote_amount="500",
            fee_amount="0.0001",
            fee_asset_id=asset["BTC"],
            occurred_at="2026-01-02T00:00:00",
            platform_id=exchange.id,
        )
    )

    portfolio = service.portfolio()
    btc = portfolio.holdings[asset["BTC"]]
    assert btc.quantity == Decimal("0.0099")
    assert btc.cost_basis == Decimal("500")
    assert btc.average_cost == Decimal("500") / Decimal("0.0099")
    assert portfolio.fees_usd == Decimal("5")


def test_third_asset_fee_is_added_to_purchase_cost(tmp_path) -> None:
    database = Database(tmp_path / "portfolio.db")
    exchange = database.add_platform("Binance")
    bnb = database.add_asset("binancecoin", "BNB", "BNB")
    asset = ids(database)
    service = LedgerService(database)
    service.add(
        transaction(
            kind=TransactionKind.DEPOSIT,
            asset_id=asset["USDT"],
            amount="1000",
            occurred_at="2026-01-01T00:00:00",
            platform_id=exchange.id,
        )
    )
    service.add(
        transaction(
            kind=TransactionKind.DEPOSIT,
            asset_id=bnb.id,
            amount="1",
            cost_basis_usd="300",
            occurred_at="2026-01-01T00:01:00",
            platform_id=exchange.id,
        )
    )
    service.add(
        transaction(
            kind=TransactionKind.BUY,
            asset_id=asset["BTC"],
            amount="0.01",
            quote_asset_id=asset["USDT"],
            quote_amount="500",
            fee_amount="0.1",
            fee_asset_id=bnb.id,
            occurred_at="2026-01-02T00:00:00",
            platform_id=exchange.id,
        )
    )

    portfolio = service.portfolio()
    assert portfolio.holdings[asset["BTC"]].cost_basis == Decimal("530.0")
    assert portfolio.holdings[bnb.id].quantity == Decimal("0.9")
    assert portfolio.fees_usd == Decimal("30.0")


def test_transfer_preserves_basis_and_charges_fee(tmp_path) -> None:
    database = Database(tmp_path / "portfolio.db")
    source = database.add_platform("Exchange")
    destination = database.add_platform("Wallet")
    asset = ids(database)
    service = LedgerService(database)
    service.add(
        transaction(
            kind=TransactionKind.DEPOSIT,
            asset_id=asset["BTC"],
            amount="1",
            cost_basis_usd="50000",
            occurred_at="2026-01-01T00:00:00",
            platform_id=source.id,
        )
    )
    service.add(
        transaction(
            kind=TransactionKind.TRANSFER,
            asset_id=asset["BTC"],
            amount="0.4",
            fee_amount="0.01",
            fee_asset_id=asset["BTC"],
            occurred_at="2026-01-02T00:00:00",
            platform_id=source.id,
            destination_platform_id=destination.id,
        )
    )

    portfolio = service.portfolio()
    assert portfolio.platform_balances[(source.id, asset["BTC"])] == Decimal("0.59")
    assert portfolio.platform_balances[(destination.id, asset["BTC"])] == Decimal("0.4")
    assert portfolio.holdings[asset["BTC"]].quantity == Decimal("0.99")
    assert portfolio.holdings[asset["BTC"]].average_cost == Decimal("50000")
    assert portfolio.holdings[asset["BTC"]].realized_pnl == Decimal("-500.00")


def test_backdated_spend_and_invalid_deletion_are_rejected(tmp_path) -> None:
    database = Database(tmp_path / "portfolio.db")
    exchange = database.add_platform("Kraken")
    asset = ids(database)
    service = LedgerService(database)
    deposit_id = service.add(
        transaction(
            kind=TransactionKind.DEPOSIT,
            asset_id=asset["USDT"],
            amount="1000",
            occurred_at="2026-01-02T00:00:00",
            platform_id=exchange.id,
        )
    )
    service.add(
        transaction(
            kind=TransactionKind.BUY,
            asset_id=asset["BTC"],
            amount="0.01",
            quote_asset_id=asset["USDT"],
            quote_amount="500",
            occurred_at="2026-01-03T00:00:00",
            platform_id=exchange.id,
        )
    )

    with pytest.raises(LedgerError, match="negative"):
        service.add(
            transaction(
                kind=TransactionKind.BUY,
                asset_id=asset["BTC"],
                amount="0.01",
                quote_asset_id=asset["USDT"],
                quote_amount="10",
                occurred_at="2026-01-01T00:00:00",
                platform_id=exchange.id,
            )
        )
    with pytest.raises(LedgerError, match="negative"):
        service.delete(deposit_id)
    assert len(database.list_transactions()) == 2
