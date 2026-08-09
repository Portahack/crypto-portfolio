from __future__ import annotations

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("CRYPTO_PORTFOLIO_DATA_DIR", PROJECT_ROOT / "data"))
DATABASE_PATH = DATA_DIR / "portfolio.db"

COINGECKO_API_URL = "https://api.coingecko.com/api/v3"
HTTP_TIMEOUT_SECONDS = 20
MARKET_CACHE_SECONDS = 60
USER_AGENT = "crypto-portfolio/0.1 (local portfolio tracker)"
