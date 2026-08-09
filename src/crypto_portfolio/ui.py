from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from html import escape

import streamlit as st

from .db import Database


@st.cache_resource
def get_database() -> Database:
    return Database()


def money(value: Decimal | None, decimals: int = 2) -> str:
    if value is None:
        return "Not available"
    return f"${value:,.{decimals}f}"


def quantity(value: Decimal, decimals: int = 8) -> str:
    rendered = f"{value:,.{decimals}f}".rstrip("0").rstrip(".")
    return rendered or "0"


def percent(value: Decimal | None) -> str:
    if value is None:
        return "—"
    return f"{value:+,.2f}%"


def signal_metric(
    label: str,
    value: str,
    signed_value: Decimal | None,
    detail: str | None = None,
) -> None:
    tone = "positive" if signed_value and signed_value > 0 else "negative" if signed_value and signed_value < 0 else "neutral"
    detail_html = (
        f'<div class="signal-detail signal-{tone}">{escape(detail)}</div>' if detail else ""
    )
    st.markdown(
        f"""
        <div class="signal-metric">
          <div class="signal-label">{escape(label)}</div>
          <div class="signal-value signal-{tone}">{escape(value)}</div>
          {detail_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def parse_positive_decimal(raw: str, label: str, allow_zero: bool = False) -> Decimal:
    try:
        value = Decimal(raw.strip())
    except (InvalidOperation, AttributeError):
        raise ValueError(f"{label} must be a valid number") from None
    if not value.is_finite() or value < 0 or (value == 0 and not allow_zero):
        comparison = "zero or greater" if allow_zero else "greater than zero"
        raise ValueError(f"{label} must be {comparison}")
    return value


def quote_age(fetched_at: str) -> str:
    fetched = datetime.fromisoformat(fetched_at.replace("Z", "+00:00"))
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=UTC)
    seconds = max(0, int((datetime.now(UTC) - fetched).total_seconds()))
    if seconds < 60:
        return f"{seconds}s old"
    return f"{seconds // 60}m old"


def flash(message: str) -> None:
    st.session_state["flash_message"] = message


def show_flash() -> None:
    message = st.session_state.pop("flash_message", None)
    if message:
        st.toast(message)
