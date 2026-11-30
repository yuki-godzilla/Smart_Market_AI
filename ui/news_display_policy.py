"""Deterministic labels and presentation tones for the News/Radar UI."""

from __future__ import annotations

import html
from datetime import UTC, datetime, timedelta

from zoneinfo import ZoneInfo

from backend.news import NEWS_CACHE_FRESH_HOURS, NewsDashboardSnapshot

NEWS_DISPLAY_TIMEZONE = ZoneInfo("Asia/Tokyo")
NEWS_DISPLAY_TIMEZONE_LABEL = "JST"

FRESHNESS_LABELS = {"latest": "最新", "recent": "近日", "stale": "古め", "unknown": "未確認"}
RADAR_PROVENANCE_LABELS = {
    "direct_mention": "本文に出た銘柄",
    "inferred_candidate": "SMAI推測候補",
    "macro_proxy": "市場背景の確認",
}
RADAR_MATERIAL_TONE_LABELS = {
    "positive": "好材料を含む",
    "caution": "注意材料を含む",
    "mixed": "材料が混在",
    "unknown": "材料の方向は未確認",
}
RADAR_DATA_STATUS_LABELS = {
    "available": "確認可能",
    "partial": "一部確認",
    "unavailable": "未取得",
    "not_checked": "未確認",
}
MATERIAL_LABELS = {
    "earnings": "決算・業績",
    "fund_flow": "資金フロー",
    "macro": "マクロ",
    "policy": "政策",
    "risk": "リスク材料",
    "shareholder_return": "株主還元",
    "theme": "テーマ",
}
MATERIAL_TONES = {
    "earnings": "news",
    "fund_flow": "news",
    "macro": "news",
    "policy": "news",
    "risk": "news",
    "shareholder_return": "news",
    "theme": "news",
}


def freshness_label(status: str) -> str:
    return FRESHNESS_LABELS.get(status, status or "未確認")


def material_label(material_type: str | None) -> str:
    if material_type is None:
        return "未分類"
    return MATERIAL_LABELS.get(material_type, material_type)


def datetime_label(value: datetime | None) -> str:
    if value is None:
        return "未確認"
    local_value = value.astimezone(NEWS_DISPLAY_TIMEZONE)
    return f"{local_value.strftime('%Y-%m-%d %H:%M')} {NEWS_DISPLAY_TIMEZONE_LABEL}"


def news_dashboard_freshness_badge_html(
    snapshot: NewsDashboardSnapshot,
    *,
    now: datetime | None = None,
) -> str:
    """Return the small freshness badge shown in the Investment Radar title."""

    if snapshot.is_sample:
        return (
            '<div class="investment-news-freshness-badge" aria-label="サンプル">'
            '<strong class="investment-news-freshness-value">サンプル</strong></div>'
        )
    fetched_at = snapshot.fetched_at or snapshot.generated_at
    fetched_at_utc = fetched_at if fetched_at.tzinfo is not None else fetched_at.replace(tzinfo=UTC)
    age = (now or datetime.now(UTC)) - fetched_at_utc
    freshness = freshness_label(
        "stale" if age >= timedelta(hours=NEWS_CACHE_FRESH_HOURS) else snapshot.freshness_status
    )
    fetched_at_label = datetime_label(fetched_at)
    return (
        '<div class="investment-news-freshness-badge" '
        f'aria-label="情報鮮度 {html.escape(freshness)} '
        f'取得時刻 {html.escape(fetched_at_label)}">'
        '<span class="investment-news-freshness-status">'
        '<span class="investment-news-freshness-label">情報鮮度</span>'
        f'<strong class="investment-news-freshness-value">{html.escape(freshness)}</strong>'
        "</span>"
        f'<span class="investment-news-freshness-time">取得 {html.escape(fetched_at_label)}</span>'
        "</div>"
    )
