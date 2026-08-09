from __future__ import annotations

from decimal import Decimal

import pandas as pd
import streamlit as st

from crypto_portfolio.accounting import LedgerService
from crypto_portfolio.market import MarketService
from crypto_portfolio.models import ZERO
from crypto_portfolio.ui import (
    get_database,
    money,
    percent,
    quantity,
    quote_age,
    show_flash,
    signal_metric,
)


def render_dashboard() -> None:
    show_flash()
    st.markdown('<div class="ledger-kicker">Local portfolio / live market</div>', unsafe_allow_html=True)
    st.markdown('<div class="ledger-title">Know what you own.<br>Know what it cost.</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="ledger-copy">A private ledger for manually recorded crypto trades. '
        'Market prices inform the view; they never place an order or connect to an exchange.</div>',
        unsafe_allow_html=True,
    )

    database = get_database()
    if not database.list_transactions():
        st.info(
            "Start on the Transactions page: add an exchange or wallet, record your initial "
            "USDT/USDC deposit, then enter your first purchase."
        )
    _live_portfolio()


@st.fragment(run_every=15)
def _live_portfolio() -> None:
    database = get_database()
    assets = database.list_assets()
    platforms = database.list_platforms()
    portfolio = LedgerService(database).portfolio()

    action, status = st.columns([1, 4], vertical_alignment="center")
    force = action.button("Refresh prices", type="primary", width="stretch")
    market = MarketService(database).quotes(assets, force=force)
    if market.error:
        status.warning(f"Live prices unavailable. Showing saved quotes when possible. {market.error}")
    elif market.quotes:
        newest = max(market.quotes.values(), key=lambda item: item.fetched_at)
        status.caption(
            f"CoinGecko market data · {quote_age(newest.fetched_at)} · "
            "panel checks every 15s, provider data refreshes about every 60s"
        )

    positive_holdings = [holding for holding in portfolio.holdings.values() if holding.quantity > ZERO]
    total_value = ZERO
    known_basis = ZERO
    unrealized = ZERO
    missing_prices = 0
    rows: list[dict[str, object]] = []
    assets_by_id = {asset.id: asset for asset in assets}

    for holding in positive_holdings:
        asset = assets_by_id[holding.asset_id]
        quote = market.quotes.get(asset.id)
        accounting_price = Decimal("1") if asset.is_stablecoin else quote.price if quote else None
        market_value = holding.quantity * accounting_price if accounting_price is not None else None
        asset_unrealized = market_value - holding.cost_basis if market_value is not None else None
        return_pct = (
            asset_unrealized / holding.cost_basis * 100
            if asset_unrealized is not None and holding.cost_basis
            else None
        )
        if market_value is None:
            missing_prices += 1
        else:
            total_value += market_value
            known_basis += holding.cost_basis
            unrealized += asset_unrealized or ZERO
        rows.append(
            {
                "Asset": f"{asset.symbol} · {asset.name}",
                "Quantity": float(holding.quantity),
                "Average cost": float(holding.average_cost),
                "Live price": float(quote.price) if quote else None,
                "Value": float(market_value) if market_value is not None else None,
                "Unrealized P/L": float(asset_unrealized) if asset_unrealized is not None else None,
                "Return": float(return_pct) if return_pct is not None else None,
                "Realized P/L": float(holding.realized_pnl),
                "24 hours": float(quote.change_24h) if quote and quote.change_24h is not None else None,
                "7 days": float(quote.change_7d) if quote and quote.change_7d is not None else None,
                "30 days": float(quote.change_30d) if quote and quote.change_30d is not None else None,
                "Chart": f"https://www.coingecko.com/en/coins/{asset.coingecko_id}",
            }
        )

    st.markdown('<div class="section-rule">Portfolio summary</div>', unsafe_allow_html=True)
    metrics = st.columns(5)
    metrics[0].metric("Holdings value", money(total_value), f"{missing_prices} unpriced" if missing_prices else None)
    metrics[1].metric("Remaining cost", money(known_basis))
    with metrics[2]:
        signal_metric(
            "Unrealized P/L",
            money(unrealized),
            unrealized,
            percent(unrealized / known_basis * 100) if known_basis else None,
        )
    with metrics[3]:
        signal_metric("Realized P/L", money(portfolio.realized_pnl), portfolio.realized_pnl)
    metrics[4].metric("Fees paid", money(portfolio.fees_usd))

    st.markdown('<div class="section-rule">Possessions</div>', unsafe_allow_html=True)
    if not rows:
        st.caption("No positive balances yet.")
    else:
        frame = pd.DataFrame(rows)
        signed_columns = [
            "Unrealized P/L",
            "Return",
            "Realized P/L",
            "24 hours",
            "7 days",
            "30 days",
        ]

        def signed_color(value: object) -> str:
            if pd.isna(value) or value == 0:
                return "color: #e8f0ec"
            return "color: #64d8a4; font-weight: 600" if float(value) > 0 else "color: #ff8066; font-weight: 600"

        styled_frame = frame.style.map(signed_color, subset=signed_columns)
        st.dataframe(
            styled_frame,
            hide_index=True,
            width="stretch",
            column_config={
                "Quantity": st.column_config.NumberColumn(format="%.8f"),
                "Average cost": st.column_config.NumberColumn(format="$%.4f"),
                "Live price": st.column_config.NumberColumn(format="$%.4f"),
                "Value": st.column_config.NumberColumn(format="$%.2f"),
                "Unrealized P/L": st.column_config.NumberColumn(format="$%.2f"),
                "Realized P/L": st.column_config.NumberColumn(format="$%.2f"),
                "Return": st.column_config.NumberColumn(format="%+.2f%%"),
                "24 hours": st.column_config.NumberColumn(format="%+.2f%%"),
                "7 days": st.column_config.NumberColumn(format="%+.2f%%"),
                "30 days": st.column_config.NumberColumn(format="%+.2f%%"),
                "Chart": st.column_config.LinkColumn(display_text="Open chart"),
            },
        )

    st.markdown('<div class="section-rule">Where assets are held</div>', unsafe_allow_html=True)
    platform_names = {platform.id: platform.name for platform in platforms}
    balance_rows = [
        {
            "Platform": platform_names[platform_id],
            "Asset": assets_by_id[asset_id].symbol,
            "Balance": quantity(balance),
        }
        for (platform_id, asset_id), balance in sorted(
            portfolio.platform_balances.items(),
            key=lambda item: (platform_names[item[0][0]], assets_by_id[item[0][1]].symbol),
        )
        if balance > ZERO
    ]
    if balance_rows:
        st.dataframe(balance_rows, hide_index=True, width="stretch")
    else:
        st.caption("Platform balances will appear after your first deposit.")

    st.caption(
        "USDT and USDC are valued at $1 for cost accounting and portfolio totals. Their live "
        "CoinGecko prices and market performance remain visible above."
    )
