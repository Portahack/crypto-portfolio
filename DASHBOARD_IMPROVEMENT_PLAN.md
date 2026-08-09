# Dashboard Allocation Improvements

## Objective

Improve the dashboard so portfolio concentration is understandable at a glance. Add two responsive donut charts that show:

1. The percentage of known portfolio value held in each coin.
2. The percentage of known portfolio value held on each exchange or wallet.

The charts will complement, not replace, the existing summary metrics and detailed tables.

## Agreed Scope

- Add both asset-allocation and platform-allocation charts.
- Include stablecoins in both charts.
- Value USDT and USDC at the application's existing accounting price of `$1`.
- Exclude assets without a usable accounting price from chart totals.
- Clearly disclose when unpriced balances have been omitted.
- Preserve the existing dark ledger visual language.
- Keep the charts usable on desktop and mobile.
- Avoid adding a charting dependency by using Streamlit's built-in Vega-Lite renderer.

## Current Dashboard

`pages/dashboard.py` currently performs these operations inside `_live_portfolio()`:

- Loads assets, platforms, and the calculated ledger portfolio.
- Retrieves current or cached CoinGecko quotes.
- Assigns stablecoins an accounting price of `$1`.
- Calculates each positive holding's market value, cost basis, and profit/loss.
- Displays five portfolio summary metrics.
- Displays a detailed possessions table.
- Displays quantity balances grouped by platform and asset.

The asset chart can reuse the per-holding market values already calculated for the possessions table. The platform chart requires an additional aggregation of `portfolio.platform_balances` using the same accounting prices.

## User Experience

### Page Placement

Add a new `Allocation` section between `Portfolio summary` and `Possessions`. This keeps the information hierarchy ordered from high-level totals, to visual composition, to detailed rows.

### Desktop Layout

Render two equal-width columns:

- Left: `By asset`
- Right: `By platform`

Each column contains a donut chart and a short caption explaining its basis.

### Mobile Layout

Rely on Streamlit's responsive column behavior so the charts stack vertically when the viewport is too narrow. Chart sizing must use the container width rather than fixed pixel widths.

### Chart Content

Each donut slice represents its share of known portfolio value. Tooltips should display:

- Asset symbol and name, or platform name.
- USD value formatted to two decimal places.
- Percentage of the relevant known total formatted to two decimal places.

Labels should remain in the tooltip or legend rather than being rendered over small slices. This avoids unreadable labels when the portfolio contains many assets.

### Empty and Partial States

- If there are no positive balances, retain the current empty-state messaging and do not render empty charts.
- If no positive balance has a usable price, show a caption explaining that allocation cannot be calculated until price data is available.
- If only one category has known value, render it as a complete ring and report `100%`.
- If some balances are unpriced, render the known allocation and show a warning or caption stating how many asset balances were omitted.
- Do not represent unknown value as a zero-value slice because that would imply a known percentage.

## Valuation Rules

Use one consistent accounting-price rule everywhere on the dashboard:

```text
accounting price = 1 USD                    for USDT and USDC
accounting price = latest available quote  for other assets with a quote
accounting price = unknown                 for other assets without a quote
```

### Asset Allocation

For each positive holding with a known accounting price:

```text
asset value = total asset quantity * accounting price
asset percentage = asset value / total known portfolio value * 100
```

The total known portfolio value must match the `Holdings value` summary metric.

### Platform Allocation

For each positive `(platform, asset)` balance with a known accounting price:

```text
platform asset value = platform asset balance * accounting price
platform value = sum of all known platform asset values for that platform
platform percentage = platform value / total known platform value * 100
```

Because platform balances reconcile to total holdings, the known platform total should equal the known asset total. Small display differences are acceptable only as a result of formatting, not calculation.

### Precision

- Keep all valuation and aggregation arithmetic as `Decimal` values.
- Convert to `float` only when constructing data for pandas or Vega-Lite.
- Calculate percentages before display formatting.
- Do not round intermediate values.

## Technical Design

### Shared Valuation Data

Refactor the valuation portion of `_live_portfolio()` enough to avoid calculating accounting prices differently for charts and tables. Keep the change local to the dashboard unless a pure helper is needed for testability.

Build an accounting-price mapping keyed by asset ID:

```python
accounting_prices: dict[int, Decimal | None]
```

Use that mapping for:

- Holdings value and unrealized profit/loss.
- Asset-allocation rows.
- Platform-allocation rows.

### Allocation Rows

Produce chart-ready rows with a consistent schema:

```python
{
    "Label": "BTC · Bitcoin",
    "Value": 12500.00,
    "Percentage": 62.50,
}
```

Platform rows use the platform name as `Label`. Sort rows by descending value so chart legends and tooltips present the largest allocations first.

### Rendering Helper

Add a small dashboard-local rendering helper for donut charts. It should accept chart rows and a label title, then call `st.vega_lite_chart()` with:

- An arc mark.
- A nonzero `innerRadius` to create a donut.
- `theta` encoded from `Value`.
- `color` encoded from `Label`.
- Ordered slices based on descending value.
- Tooltips for label, USD value, and percentage.
- Container-width sizing.
- A transparent chart background.
- Legend text colors compatible with the existing dark theme.

Use a deliberate categorical palette that works against `#0B1110` and remains distinguishable across several slices. The existing mint and coral may anchor the palette, but profit/loss semantics must remain clear elsewhere on the page.

### Styling

Only add CSS in `app.py` if Streamlit/Vega-Lite configuration cannot achieve the required spacing and presentation. Any added CSS should:

- Use the existing `--paper`, `--muted`, `--mint`, `--coral`, `--line`, and `--panel` variables.
- Preserve the current square-cornered, understated panel style.
- Avoid fixed dimensions that break mobile layouts.

## File Changes

### `pages/dashboard.py`

- Build the shared accounting-price mapping.
- Reuse the mapping in the existing holding calculations.
- Aggregate known values by asset.
- Aggregate known values by platform.
- Calculate allocation percentages.
- Render the new `Allocation` section and both donut charts.
- Show appropriate empty or partial-data notices.
- Keep the possessions and platform tables unchanged except where shared data removes duplicate calculation.

### `app.py`

- Add minimal chart-panel CSS only if necessary after rendering is verified.
- Preserve the current theme and responsive breakpoint.

### `tests/`

- Add focused tests for any extracted pure allocation or valuation helper.
- Do not test Streamlit or Vega-Lite internals.
- Test calculated chart inputs and omission metadata.

### `README.md`

- Add asset and platform allocation charts to the feature list.
- Keep the statement about external price charts accurate: allocation charts summarize holdings and are not historical price charts.

## Implementation Sequence

1. Introduce a single accounting-price mapping in `_live_portfolio()`.
2. Confirm the existing summary metrics and possessions rows continue to use identical valuation rules.
3. Build asset-allocation rows during or immediately after holding valuation.
4. Aggregate platform values from `portfolio.platform_balances` using the shared price mapping.
5. Calculate percentages using each allocation set's known total.
6. Add the reusable donut-chart rendering helper.
7. Insert the responsive `Allocation` section after the portfolio summary.
8. Add empty-state and omitted-price messaging.
9. Add or adjust minimal styling based on actual Streamlit rendering.
10. Add tests for valuation and aggregation behavior.
11. Update the README.
12. Run automated tests and perform a manual responsive check.

## Test Plan

### Automated Tests

Cover at least these cases:

1. Two priced non-stablecoin holdings produce correct values and percentages.
2. Stablecoin balances use `$1` even when a live quote differs from `$1`.
3. A non-stablecoin without a quote is omitted and increments the unpriced count.
4. Asset percentages total approximately `100%` for known values.
5. Balances for multiple assets on one platform aggregate into one platform value.
6. One asset split across multiple platforms is allocated correctly by platform.
7. Platform and asset known totals reconcile.
8. Zero and negative balances do not appear in chart data.
9. A single known category receives `100%`.
10. No known values produce empty allocation rows without a division-by-zero error.

Run:

```powershell
.venv\Scripts\pytest
```

### Manual Verification

Run the application:

```powershell
.venv\Scripts\streamlit run app.py
```

Verify:

- Both charts render with current and cached market data.
- Asset values reconcile with the possessions table.
- Platform values reconcile with the platform-balance table after applying prices.
- Hover tooltips show correct names, values, and percentages.
- Legends remain readable with long asset and platform names.
- Missing quotes produce clear disclosure without breaking either chart.
- Refreshing prices updates metrics, tables, and charts together.
- Charts display side by side on a wide viewport.
- Charts stack without horizontal overflow on a narrow viewport.
- Empty portfolios display useful guidance and no broken chart containers.

## Acceptance Criteria

The work is complete when:

- The dashboard contains `By asset` and `By platform` donut charts.
- Every rendered slice reflects current or cached known portfolio value.
- USDT and USDC are consistently valued at `$1`.
- Unpriced non-stablecoin balances are omitted and disclosed.
- Tooltips include category, USD value, and percentage.
- Chart totals reconcile with the existing holdings-value metric.
- Existing summary metrics and tables retain their behavior.
- The layout works on desktop and mobile.
- No new runtime dependency is required.
- All automated tests pass.
- The README describes the new capability accurately.

## Non-Goals

- Historical portfolio-value or coin-price charts.
- Target allocation entry or portfolio rebalancing advice.
- Asset grouping by sector, chain, or risk class.
- Tax-lot or jurisdiction-specific reporting.
- Currency selection beyond the current USD model.
- Live exchange-account connections.
- Changing the application's accounting conventions.

## Future Enhancements

These are intentionally deferred but can build on the same allocation data later:

- A toggle between all holdings and non-stablecoin exposure.
- Grouping very small allocations into an `Other` slice.
- A concentration indicator for the largest holding.
- Historical allocation snapshots.
- User-defined target allocations and drift indicators.
