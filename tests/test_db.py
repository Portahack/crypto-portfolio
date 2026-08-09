from decimal import Decimal

from crypto_portfolio.db import Database
from crypto_portfolio.models import Transaction, TransactionKind


def test_database_seeds_assets_and_preserves_exact_decimals(tmp_path) -> None:
    database = Database(tmp_path / "portfolio.db")
    assets = {asset.symbol: asset for asset in database.list_assets()}
    platform = database.add_platform("Cold Wallet")
    original = Transaction(
        id=None,
        kind=TransactionKind.DEPOSIT,
        asset_id=assets["BTC"].id,
        amount=Decimal("0.123456789123456789"),
        occurred_at="2026-01-01T12:30:00",
        platform_id=platform.id,
        cost_basis_usd=Decimal("4321.123456789"),
    )

    transaction_id = database.insert_transaction(original)
    stored = database.list_transactions()[0]

    assert {"BTC", "USDT", "USDC"}.issubset(assets)
    assert stored.id == transaction_id
    assert stored.amount == Decimal("0.123456789123456789")
    assert stored.cost_basis_usd == Decimal("4321.123456789")


def test_database_updates_and_deletes_transaction(tmp_path) -> None:
    database = Database(tmp_path / "portfolio.db")
    usdt = next(asset for asset in database.list_assets() if asset.symbol == "USDT")
    platform = database.add_platform("Exchange")
    transaction_id = database.insert_transaction(
        Transaction(
            id=None,
            kind=TransactionKind.DEPOSIT,
            asset_id=usdt.id,
            amount=Decimal("100"),
            occurred_at="2026-01-01T00:00:00",
            platform_id=platform.id,
        )
    )
    stored = database.list_transactions()[0]
    database.update_transaction(Transaction(**{**stored.__dict__, "amount": Decimal("125")}))
    assert database.list_transactions()[0].amount == Decimal("125")
    database.delete_transaction(transaction_id)
    assert database.list_transactions() == []
