from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Iterator

from .config import DATABASE_PATH
from .models import Asset, MarketQuote, Platform, Transaction, TransactionKind, ZERO


SEED_ASSETS = (
    ("bitcoin", "BTC", "Bitcoin", 0),
    ("tether", "USDT", "Tether", 1),
    ("usd-coin", "USDC", "USD Coin", 1),
)


class Database:
    def __init__(self, path: Path = DATABASE_PATH) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS assets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    coingecko_id TEXT NOT NULL UNIQUE,
                    symbol TEXT NOT NULL,
                    name TEXT NOT NULL,
                    is_stablecoin INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS platforms (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL CHECK(kind IN ('buy', 'sell', 'deposit', 'withdrawal', 'transfer')),
                    asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE RESTRICT,
                    quote_asset_id INTEGER REFERENCES assets(id) ON DELETE RESTRICT,
                    amount TEXT NOT NULL,
                    quote_amount TEXT,
                    occurred_at TEXT NOT NULL,
                    platform_id INTEGER NOT NULL REFERENCES platforms(id) ON DELETE RESTRICT,
                    destination_platform_id INTEGER REFERENCES platforms(id) ON DELETE RESTRICT,
                    fee_amount TEXT NOT NULL DEFAULT '0',
                    fee_asset_id INTEGER REFERENCES assets(id) ON DELETE RESTRICT,
                    cost_basis_usd TEXT,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_transactions_occurred
                    ON transactions(occurred_at, id);

                CREATE TABLE IF NOT EXISTS market_quotes (
                    asset_id INTEGER PRIMARY KEY REFERENCES assets(id) ON DELETE CASCADE,
                    price TEXT NOT NULL,
                    change_24h TEXT,
                    change_7d TEXT,
                    change_30d TEXT,
                    provider_updated_at TEXT NOT NULL,
                    fetched_at TEXT NOT NULL
                );
                """
            )
            connection.executemany(
                """
                INSERT INTO assets(coingecko_id, symbol, name, is_stablecoin)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(coingecko_id) DO NOTHING
                """,
                SEED_ASSETS,
            )

    def list_assets(self) -> list[Asset]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT id, coingecko_id, symbol, name, is_stablecoin FROM assets ORDER BY is_stablecoin, name"
            ).fetchall()
        return [self._asset(row) for row in rows]

    def add_asset(
        self, coingecko_id: str, symbol: str, name: str, is_stablecoin: bool = False
    ) -> Asset:
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO assets(coingecko_id, symbol, name, is_stablecoin)
                VALUES (?, ?, ?, ?)
                """,
                (coingecko_id.strip(), symbol.strip().upper(), name.strip(), int(is_stablecoin)),
            )
            asset_id = int(cursor.lastrowid)
        return Asset(asset_id, coingecko_id.strip(), symbol.strip().upper(), name.strip(), is_stablecoin)

    def list_platforms(self) -> list[Platform]:
        with self.connect() as connection:
            rows = connection.execute("SELECT id, name FROM platforms ORDER BY name").fetchall()
        return [Platform(int(row["id"]), str(row["name"])) for row in rows]

    def add_platform(self, name: str) -> Platform:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Platform name is required")
        with self.connect() as connection:
            cursor = connection.execute("INSERT INTO platforms(name) VALUES (?)", (clean_name,))
            platform_id = int(cursor.lastrowid)
        return Platform(platform_id, clean_name)

    def list_transactions(self) -> list[Transaction]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM transactions ORDER BY occurred_at, id"
            ).fetchall()
        return [self._transaction(row) for row in rows]

    def insert_transaction(self, transaction: Transaction) -> int:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        values = self._transaction_values(transaction)
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO transactions(
                    kind, asset_id, quote_asset_id, amount, quote_amount, occurred_at,
                    platform_id, destination_platform_id, fee_amount, fee_asset_id,
                    cost_basis_usd, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*values, now, now),
            )
            return int(cursor.lastrowid)

    def update_transaction(self, transaction: Transaction) -> None:
        if transaction.id is None:
            raise ValueError("Transaction ID is required")
        now = datetime.now(UTC).isoformat(timespec="seconds")
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE transactions SET
                    kind = ?, asset_id = ?, quote_asset_id = ?, amount = ?, quote_amount = ?,
                    occurred_at = ?, platform_id = ?, destination_platform_id = ?, fee_amount = ?,
                    fee_asset_id = ?, cost_basis_usd = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (*self._transaction_values(transaction), now, transaction.id),
            )
            if cursor.rowcount != 1:
                raise ValueError("Transaction not found")

    def delete_transaction(self, transaction_id: int) -> None:
        with self.connect() as connection:
            cursor = connection.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))
            if cursor.rowcount != 1:
                raise ValueError("Transaction not found")

    def read_market_quotes(self, asset_ids: list[int] | None = None) -> dict[int, MarketQuote]:
        query = "SELECT * FROM market_quotes"
        params: tuple[object, ...] = ()
        if asset_ids:
            placeholders = ",".join("?" for _ in asset_ids)
            query += f" WHERE asset_id IN ({placeholders})"
            params = tuple(asset_ids)
        with self.connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return {int(row["asset_id"]): self._market_quote(row) for row in rows}

    def upsert_market_quotes(self, quotes: list[MarketQuote]) -> None:
        rows = [
            (
                quote.asset_id,
                str(quote.price),
                self._optional_decimal(quote.change_24h),
                self._optional_decimal(quote.change_7d),
                self._optional_decimal(quote.change_30d),
                quote.provider_updated_at,
                quote.fetched_at,
            )
            for quote in quotes
        ]
        with self.connect() as connection:
            connection.executemany(
                """
                INSERT INTO market_quotes(
                    asset_id, price, change_24h, change_7d, change_30d,
                    provider_updated_at, fetched_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(asset_id) DO UPDATE SET
                    price = excluded.price,
                    change_24h = excluded.change_24h,
                    change_7d = excluded.change_7d,
                    change_30d = excluded.change_30d,
                    provider_updated_at = excluded.provider_updated_at,
                    fetched_at = excluded.fetched_at
                """,
                rows,
            )

    @staticmethod
    def _asset(row: sqlite3.Row) -> Asset:
        return Asset(
            id=int(row["id"]),
            coingecko_id=str(row["coingecko_id"]),
            symbol=str(row["symbol"]),
            name=str(row["name"]),
            is_stablecoin=bool(row["is_stablecoin"]),
        )

    @staticmethod
    def _transaction(row: sqlite3.Row) -> Transaction:
        return Transaction(
            id=int(row["id"]),
            kind=TransactionKind(row["kind"]),
            asset_id=int(row["asset_id"]),
            quote_asset_id=int(row["quote_asset_id"]) if row["quote_asset_id"] is not None else None,
            amount=Decimal(row["amount"]),
            quote_amount=Decimal(row["quote_amount"]) if row["quote_amount"] is not None else None,
            occurred_at=str(row["occurred_at"]),
            platform_id=int(row["platform_id"]),
            destination_platform_id=(
                int(row["destination_platform_id"])
                if row["destination_platform_id"] is not None
                else None
            ),
            fee_amount=Decimal(row["fee_amount"] or "0"),
            fee_asset_id=int(row["fee_asset_id"]) if row["fee_asset_id"] is not None else None,
            cost_basis_usd=(
                Decimal(row["cost_basis_usd"]) if row["cost_basis_usd"] is not None else None
            ),
            notes=str(row["notes"]),
        )

    @staticmethod
    def _market_quote(row: sqlite3.Row) -> MarketQuote:
        def optional(name: str) -> Decimal | None:
            return Decimal(row[name]) if row[name] is not None else None

        return MarketQuote(
            asset_id=int(row["asset_id"]),
            price=Decimal(row["price"]),
            change_24h=optional("change_24h"),
            change_7d=optional("change_7d"),
            change_30d=optional("change_30d"),
            provider_updated_at=str(row["provider_updated_at"]),
            fetched_at=str(row["fetched_at"]),
        )

    @staticmethod
    def _optional_decimal(value: Decimal | None) -> str | None:
        return str(value) if value is not None else None

    @classmethod
    def _transaction_values(cls, transaction: Transaction) -> tuple[object, ...]:
        return (
            transaction.kind.value,
            transaction.asset_id,
            transaction.quote_asset_id,
            str(transaction.amount),
            cls._optional_decimal(transaction.quote_amount),
            transaction.occurred_at,
            transaction.platform_id,
            transaction.destination_platform_id,
            str(transaction.fee_amount or ZERO),
            transaction.fee_asset_id,
            cls._optional_decimal(transaction.cost_basis_usd),
            transaction.notes.strip(),
        )
