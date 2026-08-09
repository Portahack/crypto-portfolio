from __future__ import annotations

import sqlite3
from datetime import datetime
from decimal import Decimal

import pandas as pd
import streamlit as st

from crypto_portfolio.accounting import LedgerError, LedgerService
from crypto_portfolio.market import MarketClient, MarketService
from crypto_portfolio.models import Asset, Platform, Transaction, TransactionKind, ZERO
from crypto_portfolio.ui import (
    flash,
    get_database,
    money,
    parse_positive_decimal,
    percent,
    quantity,
    show_flash,
    signal_metric,
)


KIND_LABELS = {
    TransactionKind.BUY: "Buy",
    TransactionKind.SELL: "Sell",
    TransactionKind.DEPOSIT: "Deposit",
    TransactionKind.WITHDRAWAL: "Withdrawal",
    TransactionKind.TRANSFER: "Platform transfer",
}


def render_transactions() -> None:
    show_flash()
    st.markdown('<div class="ledger-kicker">Manual ledger / exact amounts</div>', unsafe_allow_html=True)
    st.markdown('<div class="ledger-title">Transactions,<br>without the noise.</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="ledger-copy">Record trades and transfers in the order they happened. '
        'Historical edits automatically recalculate every balance and cost basis.</div>',
        unsafe_allow_html=True,
    )

    database = get_database()
    _setup_controls()
    assets = database.list_assets()
    platforms = database.list_platforms()
    transactions = database.list_transactions()

    st.markdown('<div class="section-rule">Coin detail</div>', unsafe_allow_html=True)
    _coin_detail(assets, transactions)

    st.markdown('<div class="section-rule">Add an event</div>', unsafe_allow_html=True)
    if not platforms:
        st.info("Add an exchange or wallet above before recording a transaction.")
    else:
        with st.expander("New transaction", expanded=not transactions):
            candidate = _transaction_form("create", assets, platforms)
            if candidate is not None:
                try:
                    transaction_id = LedgerService(database).add(candidate)
                except (LedgerError, ValueError) as error:
                    st.error(str(error))
                else:
                    flash(f"Transaction #{transaction_id} added")
                    st.rerun()

    st.markdown('<div class="section-rule">Ledger history</div>', unsafe_allow_html=True)
    _transaction_history(assets, platforms, transactions)

    if transactions:
        st.markdown('<div class="section-rule">Correct an entry</div>', unsafe_allow_html=True)
        selected_id = st.selectbox(
            "Transaction to manage",
            options=[transaction.id for transaction in reversed(transactions)],
            format_func=lambda value: _transaction_option(value, transactions, assets),
        )
        existing = next(transaction for transaction in transactions if transaction.id == selected_id)
        with st.expander(f"Edit transaction #{selected_id}"):
            candidate = _transaction_form("edit", assets, platforms, existing)
            if candidate is not None:
                try:
                    LedgerService(database).update(candidate)
                except (LedgerError, ValueError) as error:
                    st.error(str(error))
                else:
                    flash(f"Transaction #{selected_id} updated")
                    st.rerun()

        confirm = st.checkbox(
            f"I understand that deleting #{selected_id} recalculates all later balances",
            key="confirm_delete",
        )
        if st.button("Delete selected transaction", disabled=not confirm):
            try:
                LedgerService(database).delete(int(selected_id))
            except (LedgerError, ValueError) as error:
                st.error(str(error))
            else:
                flash(f"Transaction #{selected_id} deleted")
                st.rerun()


def _setup_controls() -> None:
    database = get_database()
    platform_tab, asset_tab = st.tabs(["Exchanges & wallets", "Asset registry"])
    with platform_tab:
        platforms = database.list_platforms()
        if platforms:
            st.caption("Tracked locations: " + " · ".join(platform.name for platform in platforms))
        with st.form("add_platform", clear_on_submit=True):
            name = st.text_input("Exchange or wallet name", placeholder="Kraken, Coinbase, Ledger...")
            submitted = st.form_submit_button("Add platform")
        if submitted:
            try:
                database.add_platform(name)
            except sqlite3.IntegrityError:
                st.error("That platform already exists")
            except ValueError as error:
                st.error(str(error))
            else:
                flash(f"{name.strip()} added")
                st.rerun()

    with asset_tab:
        registered = database.list_assets()
        st.caption("Registered: " + " · ".join(asset.symbol for asset in registered))
        with st.form("search_asset"):
            query = st.text_input("Find a coin on CoinGecko", placeholder="Ethereum or ETH")
            searched = st.form_submit_button("Search")
        if searched:
            try:
                st.session_state["asset_search_results"] = MarketClient().search(query)
                st.session_state["asset_search_error"] = None
            except Exception as error:
                st.session_state["asset_search_results"] = []
                st.session_state["asset_search_error"] = str(error)[:300]
        if st.session_state.get("asset_search_error"):
            st.error(st.session_state["asset_search_error"])
        registered_ids = {asset.coingecko_id for asset in registered}
        for result in st.session_state.get("asset_search_results", []):
            columns = st.columns([3, 1, 1], vertical_alignment="center")
            columns[0].write(f"**{result['name']}** · {result['symbol']}")
            columns[1].caption(f"Rank {result['rank']}")
            if result["id"] in registered_ids:
                columns[2].caption("Added")
            elif columns[2].button("Add", key=f"add_asset_{result['id']}"):
                try:
                    database.add_asset(result["id"], result["symbol"], result["name"])
                except sqlite3.IntegrityError:
                    st.error("That asset is already registered")
                else:
                    flash(f"{result['symbol']} added")
                    st.session_state["asset_search_results"] = []
                    st.rerun()


def _coin_detail(assets: list[Asset], transactions: list[Transaction]) -> None:
    database = get_database()
    asset_id = st.selectbox(
        "Asset",
        options=[asset.id for asset in assets],
        format_func=lambda value: _asset_label(value, assets),
        key="detail_asset",
    )
    asset = next(item for item in assets if item.id == asset_id)
    portfolio = LedgerService(database).portfolio()
    holding = portfolio.holdings.get(asset_id)
    market = MarketService(database).quotes([asset])
    quote = market.quotes.get(asset_id)
    balance = holding.quantity if holding else ZERO
    average = holding.average_cost if holding else ZERO
    accounting_price = Decimal("1") if asset.is_stablecoin else quote.price if quote else None
    value = balance * accounting_price if accounting_price is not None else None
    unrealized = value - holding.cost_basis if value is not None and holding else ZERO if value is not None else None

    primary_metrics = st.columns(3)
    primary_metrics[0].metric("Balance", f"{quantity(balance)} {asset.symbol}")
    primary_metrics[1].metric("Average cost", money(average, 4))
    primary_metrics[2].metric("Live price", money(quote.price, 4) if quote else "Unavailable")
    secondary_metrics = st.columns(3)
    with secondary_metrics[0]:
        signal_metric("Unrealized P/L", money(unrealized), unrealized)
    realized = holding.realized_pnl if holding else ZERO
    with secondary_metrics[1]:
        signal_metric("Realized P/L", money(realized), realized)
    secondary_metrics[2].metric(
        "Transactions", sum(transaction.asset_id == asset_id for transaction in transactions)
    )
    performance = st.columns(4)
    change_24h = quote.change_24h if quote else None
    change_7d = quote.change_7d if quote else None
    change_30d = quote.change_30d if quote else None
    with performance[0]:
        signal_metric("24-hour market", percent(change_24h), change_24h)
    with performance[1]:
        signal_metric("7-day market", percent(change_7d), change_7d)
    with performance[2]:
        signal_metric("30-day market", percent(change_30d), change_30d)
    performance[3].link_button(
        "Open external chart",
        f"https://www.coingecko.com/en/coins/{asset.coingecko_id}",
        width="stretch",
    )
    if market.error:
        st.caption(f"Saved market data shown. Refresh error: {market.error}")


def _transaction_history(
    assets: list[Asset], platforms: list[Platform], transactions: list[Transaction]
) -> None:
    if not transactions:
        st.caption("No ledger entries yet.")
        return
    asset_ids = st.multiselect(
        "Filter assets",
        options=[asset.id for asset in assets],
        format_func=lambda value: _asset_label(value, assets),
    )
    kinds = st.multiselect(
        "Filter event types",
        options=list(TransactionKind),
        format_func=lambda value: KIND_LABELS[value],
    )
    filtered = [
        transaction
        for transaction in transactions
        if (not asset_ids or transaction.asset_id in asset_ids)
        and (not kinds or transaction.kind in kinds)
    ]
    asset_map = {asset.id: asset for asset in assets}
    platform_map = {platform.id: platform for platform in platforms}
    rows: list[dict[str, object]] = []
    for transaction in reversed(filtered):
        quote = asset_map.get(transaction.quote_asset_id) if transaction.quote_asset_id else None
        fee_asset = asset_map.get(transaction.fee_asset_id) if transaction.fee_asset_id else None
        unit_price = (
            transaction.quote_amount / transaction.amount
            if transaction.quote_amount is not None and transaction.amount
            else None
        )
        rows.append(
            {
                "ID": transaction.id,
                "Date": transaction.occurred_at.replace("T", " "),
                "Type": KIND_LABELS[transaction.kind],
                "Asset": asset_map[transaction.asset_id].symbol,
                "Amount": quantity(transaction.amount),
                "Quote value": (
                    f"{quantity(transaction.quote_amount)} {quote.symbol}"
                    if transaction.quote_amount is not None and quote
                    else "—"
                ),
                "Unit price": money(unit_price, 6) if unit_price is not None else "—",
                "Platform": platform_map[transaction.platform_id].name,
                "Destination": (
                    platform_map[transaction.destination_platform_id].name
                    if transaction.destination_platform_id
                    else "—"
                ),
                "Commission": (
                    f"{quantity(transaction.fee_amount)} {fee_asset.symbol}"
                    if transaction.fee_amount and fee_asset
                    else "—"
                ),
                "Notes": transaction.notes,
            }
        )
    frame = pd.DataFrame(rows)
    st.dataframe(frame, hide_index=True, width="stretch")
    st.download_button(
        "Download filtered CSV",
        frame.to_csv(index=False).encode("utf-8"),
        file_name="crypto-transactions.csv",
        mime="text/csv",
    )


def _transaction_form(
    prefix: str,
    assets: list[Asset],
    platforms: list[Platform],
    existing: Transaction | None = None,
) -> Transaction | None:
    default_kind = existing.kind if existing else TransactionKind.BUY
    default_datetime = datetime.fromisoformat(existing.occurred_at) if existing else datetime.now()
    asset_ids = [asset.id for asset in assets]
    platform_ids = [platform.id for platform in platforms]

    with st.form(f"{prefix}_transaction_form"):
        kind = st.selectbox(
            "Event type",
            options=list(TransactionKind),
            index=list(TransactionKind).index(default_kind),
            format_func=lambda value: KIND_LABELS[value],
            key=f"{prefix}_kind",
        )
        first, second = st.columns(2)
        asset_id = first.selectbox(
            "Coin or stablecoin",
            options=asset_ids,
            index=_index(asset_ids, existing.asset_id if existing else asset_ids[0]),
            format_func=lambda value: _asset_label(value, assets),
            key=f"{prefix}_asset",
        )
        amount_raw = second.text_input(
            "Coin quantity",
            value=str(existing.amount) if existing else "",
            placeholder="0.0015",
            help=(
                "For buys, enter the gross coin amount before a coin-denominated commission. "
                "For transfers, enter the amount credited at the destination."
            ),
            key=f"{prefix}_amount",
        )

        date_column, time_column = st.columns(2)
        occurred_date = date_column.date_input(
            "Transaction date", value=default_datetime.date(), key=f"{prefix}_date"
        )
        occurred_time = time_column.time_input(
            "Transaction time", value=default_datetime.time(), key=f"{prefix}_time"
        )

        platform_label = {
            TransactionKind.DEPOSIT: "Destination exchange or wallet",
            TransactionKind.WITHDRAWAL: "Source exchange or wallet",
            TransactionKind.TRANSFER: "Source exchange or wallet",
        }.get(kind, "Exchange")
        platform_id = st.selectbox(
            platform_label,
            options=platform_ids,
            index=_index(platform_ids, existing.platform_id if existing else platform_ids[0]),
            format_func=lambda value: _platform_label(value, platforms),
            key=f"{prefix}_platform",
        )

        quote_asset_id: int | None = None
        quote_amount_raw = ""
        destination_platform_id: int | None = None
        cost_basis_raw = ""
        selected_asset = next(asset for asset in assets if asset.id == asset_id)

        if kind in {TransactionKind.BUY, TransactionKind.SELL}:
            stable_ids = [asset.id for asset in assets if asset.is_stablecoin and asset.id != asset_id]
            if not stable_ids:
                st.error("Register USDT or USDC before adding a trade")
                return None
            trade_columns = st.columns(2)
            quote_asset_id = trade_columns[0].selectbox(
                "Paid or received in",
                options=stable_ids,
                index=_index(stable_ids, existing.quote_asset_id if existing else stable_ids[0]),
                format_func=lambda value: _asset_label(value, assets),
                key=f"{prefix}_quote_asset",
            )
            quote_amount_raw = trade_columns[1].text_input(
                "Total stablecoin value",
                value=str(existing.quote_amount) if existing and existing.quote_amount is not None else "",
                placeholder="150.00",
                key=f"{prefix}_quote_amount",
            )
            try:
                preview_amount = Decimal(amount_raw)
                preview_quote = Decimal(quote_amount_raw)
                if preview_amount > ZERO and preview_quote > ZERO:
                    st.caption(f"Derived execution price: {money(preview_quote / preview_amount, 8)}")
            except Exception:
                pass

        if kind == TransactionKind.TRANSFER:
            destinations = [platform_id_value for platform_id_value in platform_ids if platform_id_value != platform_id]
            if not destinations:
                st.warning("Add a second platform before recording an internal transfer")
            else:
                destination_platform_id = st.selectbox(
                    "Destination exchange or wallet",
                    options=destinations,
                    index=_index(destinations, existing.destination_platform_id if existing else destinations[0]),
                    format_func=lambda value: _platform_label(value, platforms),
                    key=f"{prefix}_destination",
                )

        if kind == TransactionKind.DEPOSIT and not selected_asset.is_stablecoin:
            cost_basis_raw = st.text_input(
                "Total USD cost basis of the deposited coins",
                value=(
                    str(existing.cost_basis_usd)
                    if existing and existing.cost_basis_usd is not None
                    else ""
                ),
                help="Use zero for an airdrop or other acquisition with no cost.",
                key=f"{prefix}_cost_basis",
            )

        fee_amount_raw = "0"
        fee_asset_id: int | None = None
        if kind != TransactionKind.DEPOSIT:
            fee_columns = st.columns(2)
            fee_amount_raw = fee_columns[0].text_input(
                "Platform commission",
                value=str(existing.fee_amount) if existing else "0",
                key=f"{prefix}_fee_amount",
            )
            fee_options: list[int | None] = [None, *asset_ids]
            fee_asset_id = fee_columns[1].selectbox(
                "Commission currency",
                options=fee_options,
                index=_index(fee_options, existing.fee_asset_id if existing else None),
                format_func=lambda value: "No commission" if value is None else _asset_label(value, assets),
                key=f"{prefix}_fee_asset",
            )

        notes = st.text_area(
            "Notes",
            value=existing.notes if existing else "",
            placeholder="Optional order reference or context",
            key=f"{prefix}_notes",
        )
        submitted = st.form_submit_button(
            "Update transaction" if existing else "Add transaction", type="primary"
        )

    if not submitted:
        return None
    try:
        amount = parse_positive_decimal(amount_raw, "Coin quantity")
        quote_amount = (
            parse_positive_decimal(quote_amount_raw, "Stablecoin value")
            if kind in {TransactionKind.BUY, TransactionKind.SELL}
            else None
        )
        fee_amount = parse_positive_decimal(fee_amount_raw, "Commission", allow_zero=True)
        if fee_amount == ZERO:
            fee_asset_id = None
        cost_basis = (
            parse_positive_decimal(cost_basis_raw, "Cost basis", allow_zero=True)
            if kind == TransactionKind.DEPOSIT and not selected_asset.is_stablecoin
            else None
        )
    except ValueError as error:
        st.error(str(error))
        return None

    occurred_at = datetime.combine(occurred_date, occurred_time).isoformat(timespec="seconds")
    return Transaction(
        id=existing.id if existing else None,
        kind=kind,
        asset_id=asset_id,
        quote_asset_id=quote_asset_id,
        amount=amount,
        quote_amount=quote_amount,
        occurred_at=occurred_at,
        platform_id=platform_id,
        destination_platform_id=destination_platform_id,
        fee_amount=fee_amount,
        fee_asset_id=fee_asset_id,
        cost_basis_usd=cost_basis,
        notes=notes,
    )


def _asset_label(asset_id: int, assets: list[Asset]) -> str:
    asset = next(item for item in assets if item.id == asset_id)
    return f"{asset.symbol} · {asset.name}"


def _platform_label(platform_id: int, platforms: list[Platform]) -> str:
    return next(item.name for item in platforms if item.id == platform_id)


def _transaction_option(
    transaction_id: int | None, transactions: list[Transaction], assets: list[Asset]
) -> str:
    transaction = next(item for item in transactions if item.id == transaction_id)
    asset = next(item for item in assets if item.id == transaction.asset_id)
    return (
        f"#{transaction.id} · {transaction.occurred_at[:10]} · "
        f"{KIND_LABELS[transaction.kind]} {quantity(transaction.amount)} {asset.symbol}"
    )


def _index(values: list[object], selected: object) -> int:
    try:
        return values.index(selected)
    except ValueError:
        return 0
