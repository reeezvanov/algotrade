import structlog

import settings
from src.core.dal import CandleDAL
from src.core.db import AsyncDBSession
from src.core.cache import CommonCache
from src.core.restapi import BaseRESTAPI
from src.exchanges.bybit.restapi import BybitPublicRESTAPI
from src.core.schemas import Exchange, CandleSchema, CandleInterval

log = structlog.getLogger("sync_candle_history")

ONE_DAY_MS = 86_400_000


class BaseKlineCollector:
    def __init__(self):
        self.api = self.init_api()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args, **kwargs):
        await self.api.close()
        return

    def init_api(self) -> BaseRESTAPI:
        raise NotImplementedError

    async def get_klines(
        self, symbol: str, interval: CandleInterval, since: int, limit: int
    ) -> list[CandleSchema]:
        raise NotImplementedError


class BybitKlineCollector(BaseKlineCollector):
    def init_api(self) -> BybitPublicRESTAPI:
        url = settings.EXCHANGE_URLS[Exchange.BYBIT]["rest"]
        return BybitPublicRESTAPI(url)

    async def get_klines(
        self, symbol: str, interval: CandleInterval, since: int, limit: int
    ) -> list[CandleSchema]:
        resp = await self.api.get_kline(symbol, interval, since, limit)  # type: ignore[attr-defined]
        return [t.to_candle(symbol) for t in resp.result.list]


class OKXKlineCollector(BaseKlineCollector): ...


class MEXCKlineCollector(BaseKlineCollector): ...


EXCHANGE_COLLECTOR_CLASS_MAP: dict[Exchange, type[BaseKlineCollector]] = {
    Exchange.BYBIT: BybitKlineCollector,
    Exchange.OKX: OKXKlineCollector,
    Exchange.MEXC: MEXCKlineCollector,
}


async def sync_candle_history(exchange: Exchange, days: int):
    if days < 1:
        raise ValueError(f'Argument "days" should be positive integer number. Actual value: {days}')

    async with CommonCache(host=settings.REDIS_HOST, port=settings.REDIS_PORT) as cache:
        trading_symbols = await cache.get_trading_symbols(exchange)

    if not trading_symbols:
        raise RuntimeError(f"Failed to fetch trading symbols for exchange {exchange}")

    collector_class = EXCHANGE_COLLECTOR_CLASS_MAP[exchange]

    interval_ms = CandleSchema.INTERVAL.get_ms()
    intervals_in_day = ONE_DAY_MS // interval_ms
    limit = intervals_in_day * days

    curr_period = CandleSchema.curr_period()
    since_period = curr_period - (interval_ms * limit)

    expected_periods = {x for x in range(since_period, curr_period, interval_ms)}

    async with collector_class() as collector:
        async with AsyncDBSession() as session:
            candle_dal = CandleDAL(session)

            for symbol in trading_symbols:
                async with session.begin():
                    last_periods = await candle_dal.get_last_periods(
                        exchange, symbol, since_period, curr_period
                    )

                if last_periods == expected_periods:
                    log.debug(
                        "symbol_already_synced",
                        exchange=exchange,
                        symbol=symbol,
                        reason="db_has_actual_data",
                    )
                    continue

                diff_periods = expected_periods - last_periods
                if not diff_periods:
                    continue

                api_since_period = min(diff_periods)
                api_limit = (curr_period - api_since_period) // interval_ms

                candles = await collector.get_klines(
                    symbol=symbol,
                    interval=CandleSchema.INTERVAL,
                    since=api_since_period,
                    limit=api_limit,
                )

                candles = [c for c in candles if c.time < curr_period and c.time >= since_period]
                api_periods = {c.time for c in candles}

                if api_limit > len(candles) and last_periods.issubset(api_periods):
                    log.debug(
                        "symbol_already_synced",
                        exchange=exchange,
                        symbol=symbol,
                        reason="listed_before",
                    )
                    continue

                async with session.begin():
                    for candle in candles:
                        await candle_dal.safe_insert(candle)

                log.info("symbol_sync_success", exchange=exchange, symbol=symbol)
