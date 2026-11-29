import asyncio
from datetime import date
from decimal import Decimal

from backend.core.config import (
    DataAccessConfig,
    FeatureBuilderConfig,
    RiskConfig,
    RiskThresholdsConfig,
)
from backend.core.data_contracts import TradeIntent
from backend.marketdata import DataAccess, FeatureBuilder
from backend.risk import RiskService


def _mock_data_access() -> DataAccess:
    return DataAccess(DataAccessConfig(provider="mock"))


def test_pre_trade_check_allows_small_basket_when_soft_rules_are_relaxed():
    service = RiskService(
        FeatureBuilder(_mock_data_access(), cfg=FeatureBuilderConfig(adv_window=2, vol_window=2)),
        cfg=RiskConfig(
            thresholds=RiskThresholdsConfig(
                max_notional_per_symbol=3_000_000,
                max_notional_per_basket=10_000_000,
                max_concentration=1.0,
                min_adv=1,
                min_dividend_yield=0,
                max_volatility=1,
            )
        ),
    )

    decision = asyncio.run(
        service.pre_trade_check(
            [
                TradeIntent(
                    symbol="7203.T",
                    side="BUY",
                    qty=Decimal("100"),
                    price_hint=Decimal("2900"),
                    currency="JPY",
                )
            ],
            date(2026, 4, 9),
            "acct-1",
        )
    )

    assert decision.status == "ALLOW"
    assert decision.breaches == []


def test_pre_trade_check_reviews_when_dividend_data_is_missing():
    service = RiskService(
        FeatureBuilder(_mock_data_access(), cfg=FeatureBuilderConfig(adv_window=2, vol_window=2)),
        cfg=RiskConfig(
            thresholds=RiskThresholdsConfig(
                max_notional_per_symbol=3_000_000,
                max_notional_per_basket=10_000_000,
                max_concentration=1.0,
                min_adv=1,
                min_dividend_yield=0.03,
                max_volatility=1,
            )
        ),
    )

    decision = asyncio.run(
        service.pre_trade_check(
            [
                TradeIntent(
                    symbol="AAPL",
                    side="BUY",
                    qty=Decimal("10"),
                    price_hint=Decimal("175"),
                    currency="USD",
                )
            ],
            date(2026, 4, 9),
            "acct-1",
        )
    )

    assert decision.status == "REVIEW"
    assert "R5:min_dividend_yield:AAPL" in decision.breaches


def test_pre_trade_check_blocks_when_symbol_notional_exceeds_threshold():
    service = RiskService(
        FeatureBuilder(_mock_data_access(), cfg=FeatureBuilderConfig(adv_window=2, vol_window=2)),
        cfg=RiskConfig(
            thresholds=RiskThresholdsConfig(
                max_notional_per_symbol=100_000,
                max_notional_per_basket=10_000_000,
                max_concentration=1.0,
                min_adv=1,
                min_dividend_yield=0,
                max_volatility=1,
            )
        ),
    )

    decision = asyncio.run(
        service.pre_trade_check(
            [
                TradeIntent(
                    symbol="7203.T",
                    side="BUY",
                    qty=Decimal("100"),
                    price_hint=Decimal("2900"),
                    currency="JPY",
                )
            ],
            date(2026, 4, 9),
            "acct-1",
        )
    )

    assert decision.status == "BLOCK"
    assert "R1:max_notional_per_symbol:7203.T" in decision.breaches


def test_risk_converts_mixed_currency_and_aggregates_orders_by_symbol():
    service = RiskService(
        FeatureBuilder(_mock_data_access()),
        cfg=RiskConfig(
            thresholds=RiskThresholdsConfig(
                max_notional_per_symbol=3_000_000,
                max_notional_per_basket=4_000_000,
                max_concentration=0.9,
                min_adv=1,
                min_dividend_yield=0,
                max_volatility=1,
            )
        ),
    )
    usd_order = TradeIntent(symbol="AAPL", side="BUY", qty=60, price_hint=200, currency="USD")
    yen_order = TradeIntent(symbol="7203.T", side="BUY", qty=20, price_hint=25_000, currency="JPY")

    decision = asyncio.run(
        service.pre_trade_check([usd_order, usd_order, yen_order], date(2026, 4, 9), "fixture")
    )

    assert decision.status == "BLOCK"
    assert decision.breaches == ["R1:max_notional_per_symbol:AAPL", "R2:max_notional_per_basket"]
