from __future__ import annotations

from copy import deepcopy
from datetime import UTC, date, datetime
from typing import Any

import pytest

from backend.notifications.market_calendar import (
    DEFAULT_MARKET_CALENDAR_PATH,
    load_market_calendar,
    parse_market_calendar,
)
from backend.notifications.market_session import evaluate_market_session
from ui.notification_ui import _calendar_notice


def test_local_market_calendar_covers_2026_holidays_and_early_closes() -> None:
    calendar = load_market_calendar(DEFAULT_MARKET_CALENDAR_PATH)

    assert calendar is not None
    assert calendar.revision == "2027.1"
    assert (
        evaluate_market_session(
            "TSE", "stock", evaluated_at=datetime(2026, 9, 22, 1, tzinfo=UTC), calendar=calendar
        ).reason
        == "market_calendar_closed"
    )
    assert evaluate_market_session(
        "NYSE", "stock", evaluated_at=datetime(2026, 12, 24, 17, tzinfo=UTC), calendar=calendar
    ).eligible
    assert (
        evaluate_market_session(
            "NYSE", "stock", evaluated_at=datetime(2026, 12, 24, 19, tzinfo=UTC), calendar=calendar
        ).reason
        == "outside_market_session"
    )


def test_2027_market_holidays_and_early_close() -> None:
    calendar = load_market_calendar()
    assert calendar is not None
    for market, regular, holiday in (
        ("TSE", datetime(2027, 1, 4, 1, tzinfo=UTC), datetime(2027, 3, 22, 1, tzinfo=UTC)),
        ("NYSE", datetime(2027, 1, 4, 15, tzinfo=UTC), datetime(2027, 12, 24, 15, tzinfo=UTC)),
    ):
        assert evaluate_market_session(
            market, "stock", evaluated_at=regular, calendar=calendar
        ).eligible
        assert (
            evaluate_market_session(market, "stock", evaluated_at=holiday, calendar=calendar).reason
            == "market_calendar_closed"
        )
    assert evaluate_market_session(
        "NYSE", "stock", evaluated_at=datetime(2027, 11, 26, 17, 59, tzinfo=UTC), calendar=calendar
    ).eligible
    assert not evaluate_market_session(
        "NYSE", "stock", evaluated_at=datetime(2027, 11, 26, 18, tzinfo=UTC), calendar=calendar
    ).eligible


def test_market_calendar_expiration_is_visible_in_schedule_settings() -> None:
    calendar = load_market_calendar()
    assert _calendar_notice(calendar, as_of=date(2027, 11, 15)) is None
    assert "2027/12/31" in str(_calendar_notice(calendar, as_of=date(2027, 11, 16)))
    assert "確認してください" in str(_calendar_notice(calendar, as_of=date(2028, 1, 3)))


def test_market_calendar_fails_closed_when_unavailable_or_outside_coverage() -> None:
    calendar = load_market_calendar(DEFAULT_MARKET_CALENDAR_PATH)
    assert calendar is not None

    assert (
        evaluate_market_session(
            "NYSE", "stock", evaluated_at=datetime(2028, 1, 4, 15, tzinfo=UTC), calendar=calendar
        ).reason
        == "market_calendar_coverage_missing"
    )
    assert (
        evaluate_market_session(
            "NYSE", "stock", evaluated_at=datetime(2026, 6, 30, 15, tzinfo=UTC), calendar=None
        ).reason
        == "market_calendar_unavailable"
    )


def test_market_calendar_rejects_overlapping_or_conflicting_exceptions() -> None:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "revision": "test",
        "markets": {
            "us_equity": {
                "coverage": {
                    "from": "2026-01-01",
                    "through": "2026-12-31",
                    "source_name": "test source",
                    "source_url": "https://example.test/calendar",
                    "verified_at": "2026-01-01",
                },
                "closed_dates": ["2026-11-27"],
                "session_overrides": {"2026-11-27": {"sessions": [["09:30", "13:00"]]}},
            }
        },
    }

    with pytest.raises(ValueError, match="closed date"):
        parse_market_calendar(payload)

    overlapping = deepcopy(payload)
    overlapping["markets"]["us_equity"]["closed_dates"] = []
    overlapping["markets"]["us_equity"]["session_overrides"] = {
        "2026-11-27": {"sessions": [["09:30", "13:00"], ["12:00", "14:00"]]}
    }
    with pytest.raises(ValueError, match="non-overlapping"):
        parse_market_calendar(overlapping)
