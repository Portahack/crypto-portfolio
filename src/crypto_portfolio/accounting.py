from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .db import Database
from .models import Asset, Platform, Transaction, TransactionKind, ZERO


class LedgerError(ValueError):
    pass


@dataclass
class Holding:
    asset_id: int
    quantity: Decimal = ZERO
    cost_basis: Decimal = ZERO
    realized_pnl: Decimal = ZERO

    @property
    def average_cost(self) -> Decimal:
        return self.cost_basis / self.quantity if self.quantity else ZERO


@dataclass
class Portfolio:
    holdings: dict[int, Holding]
    platform_balances: dict[tuple[int, int], Decimal]
    fees_usd: Decimal = ZERO

    @property
    def realized_pnl(self) -> Decimal:
        return sum((holding.realized_pnl for holding in self.holdings.values()), ZERO)


@dataclass
class _Ledger:
    assets: dict[int, Asset]
    platforms: dict[int, Platform]
    holdings: dict[int, Holding] = field(default_factory=dict)
    balances: dict[tuple[int, int], Decimal] = field(default_factory=dict)
    fees_usd: Decimal = ZERO

    def holding(self, asset_id: int) -> Holding:
        if asset_id not in self.holdings:
            self.holdings[asset_id] = Holding(asset_id)
        return self.holdings[asset_id]

    def change_balance(
        self, platform_id: int, asset_id: int, change: Decimal, transaction: Transaction
    ) -> None:
        key = (platform_id, asset_id)
        value = self.balances.get(key, ZERO) + change
        if value < ZERO:
            asset = self.assets[asset_id]
            platform = self.platforms[platform_id]
            raise LedgerError(
                f"Transaction {transaction.id or 'new'} would make {asset.symbol} negative "
                f"on {platform.name} ({value.normalize()})"
            )
        self.balances[key] = value

    def add_inventory(self, asset_id: int, quantity: Decimal, cost: Decimal) -> None:
        asset = self.assets[asset_id]
        holding = self.holding(asset_id)
        holding.quantity += quantity
        holding.cost_basis += quantity if asset.is_stablecoin else cost

    def remove_inventory(self, asset_id: int, quantity: Decimal, transaction: Transaction) -> Decimal:
        holding = self.holding(asset_id)
        if quantity < ZERO or holding.quantity < quantity:
            asset = self.assets[asset_id]
            raise LedgerError(
                f"Transaction {transaction.id or 'new'} exceeds the total {asset.symbol} inventory"
            )
        if quantity == ZERO:
            return ZERO
        removed_cost = quantity if self.assets[asset_id].is_stablecoin else holding.average_cost * quantity
        holding.quantity -= quantity
        holding.cost_basis -= removed_cost
        if holding.quantity == ZERO:
            holding.cost_basis = ZERO
        return removed_cost


def calculate_portfolio(
    transactions: list[Transaction], assets: list[Asset], platforms: list[Platform]
) -> Portfolio:
    ledger = _Ledger(
        assets={asset.id: asset for asset in assets},
        platforms={platform.id: platform for platform in platforms},
    )
    ordered = sorted(transactions, key=lambda item: (item.occurred_at, item.id or 0))
    for transaction in ordered:
        _validate_references(transaction, ledger)
        if transaction.kind == TransactionKind.BUY:
            _apply_buy(transaction, ledger)
        elif transaction.kind == TransactionKind.SELL:
            _apply_sell(transaction, ledger)
        elif transaction.kind == TransactionKind.DEPOSIT:
            _apply_deposit(transaction, ledger)
        elif transaction.kind == TransactionKind.WITHDRAWAL:
            _apply_withdrawal(transaction, ledger)
        elif transaction.kind == TransactionKind.TRANSFER:
            _apply_transfer(transaction, ledger)
    clean_balances = {key: value for key, value in ledger.balances.items() if value != ZERO}
    return Portfolio(ledger.holdings, clean_balances, ledger.fees_usd)


def _validate_references(transaction: Transaction, ledger: _Ledger) -> None:
    if transaction.asset_id not in ledger.assets:
        raise LedgerError("Unknown transaction asset")
    if transaction.platform_id not in ledger.platforms:
        raise LedgerError("Unknown transaction platform")
    if transaction.amount <= ZERO:
        raise LedgerError("Transaction amount must be greater than zero")
    if transaction.fee_amount < ZERO:
        raise LedgerError("Commission cannot be negative")
    if transaction.fee_amount > ZERO and transaction.fee_asset_id not in ledger.assets:
        raise LedgerError("Commission currency is required")
    if transaction.fee_amount == ZERO and transaction.fee_asset_id is not None:
        raise LedgerError("Enter a commission amount or clear its currency")


def _validate_trade(transaction: Transaction, ledger: _Ledger) -> tuple[int, Decimal]:
    if transaction.quote_asset_id not in ledger.assets:
        raise LedgerError("USDT or USDC quote currency is required")
    quote = ledger.assets[transaction.quote_asset_id]
    if not quote.is_stablecoin:
        raise LedgerError("Trades must be quoted in USDT or USDC")
    if transaction.quote_asset_id == transaction.asset_id:
        raise LedgerError("Coin and quote currency must be different")
    if transaction.quote_amount is None or transaction.quote_amount <= ZERO:
        raise LedgerError("Trade value must be greater than zero")
    if transaction.destination_platform_id is not None:
        raise LedgerError("Trades cannot have a destination platform")
    return transaction.quote_asset_id, transaction.quote_amount


def _apply_buy(transaction: Transaction, ledger: _Ledger) -> None:
    quote_id, quote_amount = _validate_trade(transaction, ledger)
    base_quantity = transaction.amount
    acquisition_cost = quote_amount
    quote_outflow = quote_amount

    if transaction.fee_amount:
        if transaction.fee_asset_id == transaction.asset_id:
            if transaction.fee_amount >= base_quantity:
                raise LedgerError("Coin commission must be smaller than the purchased amount")
            base_quantity -= transaction.fee_amount
            ledger.fees_usd += quote_amount / transaction.amount * transaction.fee_amount
        elif transaction.fee_asset_id == quote_id:
            quote_outflow += transaction.fee_amount
            acquisition_cost += transaction.fee_amount
            ledger.fees_usd += transaction.fee_amount
        else:
            fee_cost = _consume_fee(transaction, ledger)
            acquisition_cost += fee_cost

    ledger.change_balance(transaction.platform_id, quote_id, -quote_outflow, transaction)
    ledger.remove_inventory(quote_id, quote_outflow, transaction)
    ledger.change_balance(transaction.platform_id, transaction.asset_id, base_quantity, transaction)
    ledger.add_inventory(transaction.asset_id, base_quantity, acquisition_cost)


def _apply_sell(transaction: Transaction, ledger: _Ledger) -> None:
    quote_id, quote_amount = _validate_trade(transaction, ledger)
    base_outflow = transaction.amount
    quote_inflow = quote_amount
    economic_proceeds = quote_amount

    if transaction.fee_amount:
        if transaction.fee_asset_id == transaction.asset_id:
            base_outflow += transaction.fee_amount
            ledger.fees_usd += quote_amount / transaction.amount * transaction.fee_amount
        elif transaction.fee_asset_id == quote_id:
            if transaction.fee_amount > quote_amount:
                raise LedgerError("Commission cannot exceed sale proceeds")
            quote_inflow -= transaction.fee_amount
            economic_proceeds -= transaction.fee_amount
            ledger.fees_usd += transaction.fee_amount
        else:
            economic_proceeds -= _consume_fee(transaction, ledger)

    ledger.change_balance(transaction.platform_id, transaction.asset_id, -base_outflow, transaction)
    removed_cost = ledger.remove_inventory(transaction.asset_id, base_outflow, transaction)
    ledger.change_balance(transaction.platform_id, quote_id, quote_inflow, transaction)
    ledger.add_inventory(quote_id, quote_inflow, quote_inflow)
    ledger.holding(transaction.asset_id).realized_pnl += economic_proceeds - removed_cost


def _apply_deposit(transaction: Transaction, ledger: _Ledger) -> None:
    if transaction.quote_asset_id is not None or transaction.quote_amount is not None:
        raise LedgerError("Deposits do not use a quote currency")
    if transaction.destination_platform_id is not None:
        raise LedgerError("Use the platform field as the deposit destination")
    if transaction.fee_amount:
        raise LedgerError("Enter deposits as the net amount received; deposit commission is not separate")
    asset = ledger.assets[transaction.asset_id]
    if not asset.is_stablecoin and transaction.cost_basis_usd is None:
        raise LedgerError("A USD cost basis is required for non-stablecoin deposits")
    cost = transaction.amount if asset.is_stablecoin else transaction.cost_basis_usd or ZERO
    if cost < ZERO:
        raise LedgerError("Deposit cost basis cannot be negative")
    ledger.change_balance(transaction.platform_id, transaction.asset_id, transaction.amount, transaction)
    ledger.add_inventory(transaction.asset_id, transaction.amount, cost)


def _apply_withdrawal(transaction: Transaction, ledger: _Ledger) -> None:
    _validate_non_trade(transaction)
    ledger.change_balance(transaction.platform_id, transaction.asset_id, -transaction.amount, transaction)
    ledger.remove_inventory(transaction.asset_id, transaction.amount, transaction)
    if transaction.fee_amount:
        fee_cost = _consume_fee(transaction, ledger)
        ledger.holding(transaction.fee_asset_id).realized_pnl -= fee_cost  # type: ignore[arg-type]


def _apply_transfer(transaction: Transaction, ledger: _Ledger) -> None:
    _validate_non_trade(transaction, allow_destination=True)
    destination = transaction.destination_platform_id
    if destination not in ledger.platforms:
        raise LedgerError("Transfer destination is required")
    if destination == transaction.platform_id:
        raise LedgerError("Transfer source and destination must be different")
    ledger.change_balance(transaction.platform_id, transaction.asset_id, -transaction.amount, transaction)
    ledger.change_balance(destination, transaction.asset_id, transaction.amount, transaction)
    if transaction.fee_amount:
        fee_cost = _consume_fee(transaction, ledger)
        ledger.holding(transaction.fee_asset_id).realized_pnl -= fee_cost  # type: ignore[arg-type]


def _validate_non_trade(transaction: Transaction, allow_destination: bool = False) -> None:
    if transaction.quote_asset_id is not None or transaction.quote_amount is not None:
        raise LedgerError("This transaction type does not use a quote currency")
    if transaction.cost_basis_usd is not None:
        raise LedgerError("This transaction type does not use a cost basis")
    if not allow_destination and transaction.destination_platform_id is not None:
        raise LedgerError("This transaction type cannot have a destination platform")


def _consume_fee(transaction: Transaction, ledger: _Ledger) -> Decimal:
    fee_asset_id = transaction.fee_asset_id
    if fee_asset_id is None or transaction.fee_amount <= ZERO:
        return ZERO
    ledger.change_balance(transaction.platform_id, fee_asset_id, -transaction.fee_amount, transaction)
    fee_cost = ledger.remove_inventory(fee_asset_id, transaction.fee_amount, transaction)
    ledger.fees_usd += fee_cost
    return fee_cost


class LedgerService:
    def __init__(self, database: Database) -> None:
        self.database = database

    def portfolio(self) -> Portfolio:
        return calculate_portfolio(
            self.database.list_transactions(),
            self.database.list_assets(),
            self.database.list_platforms(),
        )

    def add(self, transaction: Transaction) -> int:
        existing = self.database.list_transactions()
        next_id = max((item.id or 0 for item in existing), default=0) + 1
        candidate = Transaction(**{**transaction.__dict__, "id": next_id})
        self._validate(existing + [candidate])
        return self.database.insert_transaction(transaction)

    def update(self, transaction: Transaction) -> None:
        if transaction.id is None:
            raise LedgerError("Transaction ID is required")
        existing = self.database.list_transactions()
        if not any(item.id == transaction.id for item in existing):
            raise LedgerError("Transaction not found")
        candidates = [transaction if item.id == transaction.id else item for item in existing]
        self._validate(candidates)
        self.database.update_transaction(transaction)

    def delete(self, transaction_id: int) -> None:
        existing = self.database.list_transactions()
        if not any(item.id == transaction_id for item in existing):
            raise LedgerError("Transaction not found")
        self._validate([item for item in existing if item.id != transaction_id])
        self.database.delete_transaction(transaction_id)

    def _validate(self, transactions: list[Transaction]) -> None:
        calculate_portfolio(
            transactions,
            self.database.list_assets(),
            self.database.list_platforms(),
        )
