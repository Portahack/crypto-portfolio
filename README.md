# Holdings Ledger

A local cryptocurrency portfolio tracker for manually entered trades and transfers. It records no exchange credentials, connects to no account, and cannot place or execute transactions.

## Features

- Full balances by asset and exchange or wallet.
- Buy and sell trades quoted in USDT or USDC.
- Deposits, withdrawals, and cost-preserving platform transfers.
- Moving weighted-average cost basis.
- Realized and unrealized profit/loss with commissions included.
- Commission amounts recorded in the currency actually charged.
- CoinGecko prices with 24-hour, 7-day, and 30-day performance.
- Automatic market-panel checks every 15 seconds and manual refresh.
- External CoinGecko chart links; the app contains no price charts.
- Local SQLite storage and CSV transaction export.

## Accounting Conventions

USDT and USDC are treated as worth `$1` for portfolio totals and transaction cost basis. Their live CoinGecko prices are shown separately so depegs remain visible.

Purchases add their net received units to one weighted-average cost pool. Sales remove units at that average and recognize the difference between net proceeds and removed cost as realized profit or loss. Transfers between tracked platforms preserve cost basis. External non-stablecoin deposits require their existing total USD cost basis.

The coin quantity on a buy is the gross quantity before a coin-denominated commission. The quantity on a transfer is the amount credited to the destination; a commission charged in the transferred coin is additional source outflow. Deposits should be entered as the net amount received.

This is economic portfolio tracking, not jurisdiction-specific tax accounting.

## Requirements

- Python 3.11 or later.
- Internet access for CoinGecko market prices and asset search.

## Installation

From this directory in PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -e ".[dev]"
```

## Run

```powershell
.venv\Scripts\streamlit run app.py
```

Streamlit opens `http://localhost:8501`.

Start by opening **Transactions**, adding an exchange or wallet, and recording an initial USDT or USDC deposit. The ledger prevents spending or transferring more than the balance available at that platform and point in time.

## Tests

```powershell
.venv\Scripts\pytest
```

## Local Data and Backups

Transactions and saved market quotes are stored in `data/portfolio.db`. Close the app and copy that file to back up the portfolio. Set `CRYPTO_PORTFOLIO_DATA_DIR` to use another data directory.

CoinGecko's public endpoint generally refreshes market data every 60 seconds. The dashboard checks every 15 seconds, fetches only when its local cache is due, and retains the last successful response during provider errors or rate limits.

## Disclaimer

This application is an informational record-keeping tool. It is not financial, tax, or legal advice and does not model jurisdiction-specific tax lots or reporting obligations.
