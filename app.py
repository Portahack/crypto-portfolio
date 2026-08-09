from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st


ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from pages.dashboard import render_dashboard  # noqa: E402
from pages.transactions import render_transactions  # noqa: E402


st.set_page_config(
    page_title="Holdings Ledger",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    :root {
      --paper: #e8f0ec;
      --muted: #8fa29a;
      --mint: #64d8a4;
      --coral: #ff8066;
      --line: #25332f;
      --panel: rgba(18, 27, 25, .88);
    }
    .stApp {
      background:
        linear-gradient(rgba(100,216,164,.035) 1px, transparent 1px),
        linear-gradient(90deg, rgba(100,216,164,.035) 1px, transparent 1px),
        radial-gradient(circle at 92% 4%, #173027 0, #0b1110 28rem);
      background-size: 28px 28px, 28px 28px, auto;
    }
    .block-container { max-width: 1480px; padding-top: 2.2rem; padding-bottom: 5rem; }
    [data-testid="stHeader"] { background: rgba(11,17,16,.7); backdrop-filter: blur(12px); }
    [data-testid="stMetric"] {
      background: var(--panel); border: 1px solid var(--line); border-radius: 2px;
      padding: 1rem 1.1rem; box-shadow: 5px 5px 0 rgba(100,216,164,.05);
    }
    [data-testid="stMetricValue"] { font-family: Georgia, serif; color: var(--paper); }
    [data-testid="stMetricDelta"] svg { display: none; }
    .signal-metric {
      min-height: 108px; background: var(--panel); border: 1px solid var(--line);
      border-radius: 2px; padding: 1rem 1.1rem; box-shadow: 5px 5px 0 rgba(100,216,164,.05);
      margin-bottom: 1rem;
    }
    .signal-label { color: var(--muted); font-size: .875rem; margin-bottom: .35rem; }
    .signal-value { font: 500 1.75rem/1.2 Georgia, serif; white-space: nowrap; }
    .signal-detail { font-size: .82rem; margin-top: .25rem; }
    .signal-positive { color: var(--mint); }
    .signal-negative { color: var(--coral); }
    .signal-neutral { color: var(--paper); }
    .ledger-kicker { color: var(--mint); font: 700 .73rem/1.2 monospace; letter-spacing: .18em; text-transform: uppercase; }
    .ledger-title { color: var(--paper); font: 500 clamp(2.6rem, 6vw, 5.7rem)/.92 Georgia, serif; letter-spacing: -.055em; margin: .55rem 0 1rem; }
    .ledger-copy { color: var(--muted); max-width: 720px; font-size: 1.02rem; line-height: 1.6; margin-bottom: 1.8rem; }
    .section-rule { border-top: 1px solid var(--line); margin: 1.8rem 0 1.1rem; padding-top: 1rem; color: var(--mint); font: 700 .72rem monospace; letter-spacing: .12em; text-transform: uppercase; }
    .positive { color: var(--mint); }
    .negative { color: var(--coral); }
    div[data-testid="stDataFrame"] { border: 1px solid var(--line); }
    .stButton > button, .stDownloadButton > button { border-radius: 2px; }
    @media (max-width: 700px) {
      .block-container { padding: 1.2rem .75rem 4rem; }
      .ledger-title { font-size: 3rem; }
      [data-testid="stMetric"] { padding: .75rem; }
      .signal-metric { min-height: 96px; padding: .75rem; }
      .signal-value { font-size: 1.45rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

pages = [
    st.Page(render_dashboard, title="Dashboard", icon=":material/space_dashboard:", default=True),
    st.Page(render_transactions, title="Transactions", icon=":material/receipt_long:"),
]
st.navigation(pages, position="top").run()
