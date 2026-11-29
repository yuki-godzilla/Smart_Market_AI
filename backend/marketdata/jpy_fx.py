from datetime import UTC, date, datetime, time
from decimal import Decimal

from backend.core.data_contracts import Currency
from backend.core.errors import DataSourceError
from backend.marketdata.provider_adapters import MarketDataProviderAdapter


class JpyFxRates:
    """Reuse one as-of conversion rate per currency within a portfolio operation."""

    def __init__(self, provider: MarketDataProviderAdapter) -> None:
        self._provider = provider
        self._rates: dict[tuple[Currency, date], Decimal] = {}

    async def rate_for(self, currency: Currency, as_of: date) -> Decimal:
        if currency == "JPY":
            return Decimal("1")
        key = (currency, as_of)
        if key not in self._rates:
            at = datetime.combine(as_of, time.max, tzinfo=UTC)
            pair = f"{currency}JPY"
            rates = await self._provider.get_fx_rates([pair], at=at)
            available = [
                item
                for item in rates
                if item.pair == pair and item.ts.utcoffset() is not None and item.ts <= at
            ]
            if not available:
                raise DataSourceError(
                    "No FX rate available as of the requested date",
                    details={"pair": pair, "as_of": as_of.isoformat()},
                )
            self._rates[key] = max(available, key=lambda item: item.ts).rate
        return self._rates[key]
