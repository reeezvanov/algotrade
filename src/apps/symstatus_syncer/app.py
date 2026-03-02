import asyncio
import logging

import uvicorn
import structlog
from fastapi import FastAPI
from pydantic import HttpUrl
from fastapi.responses import PlainTextResponse
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST

import settings
from src.core.base_app import BaseApp
from src.core.schemas import Exchange, ExchangeCategory
from src.core.utils import get_time_ms
from src.core.cache import CommonCache

from src.exchanges.bybit.restapi import BybitPublicRESTAPI
from src.exchanges.bybit.schemas import (
    BybitUnifiedAccCategory,
    BybitLinearContractType,
    BybitGetInstrumentsInfoRESTAPIResponse,
)
from src.exchanges.binance.restapi import BinancePublicRESTAPI
from src.exchanges.binance.schemas import (
    BinanceSymbolStatus,
    BinanceExchangeInfoRESTAPIResponse,
)

from src.apps.symstatus_syncer.metrics import trading_symbols_count

log = structlog.getLogger("symstatus_syncer")

api = FastAPI(title="SymStatus Syncer API")


@api.get("/metrics")
async def metrics():
    return PlainTextResponse(media_type=CONTENT_TYPE_LATEST, content=generate_latest())


class BaseSymStatusSyncer:
    def get_exchange(self) -> Exchange:
        raise NotImplementedError

    def get_interval_ms(self) -> int:
        raise NotImplementedError

    async def get_symstatus_snapshot(self) -> dict[ExchangeCategory, set[str]]:
        raise NotImplementedError

    async def startup(self): ...

    async def shutdown(self): ...

    async def run(self) -> dict[ExchangeCategory, set[str]]:
        log.info(
            "run_syncer",
            exchange=self.get_exchange(),
        )

        symbols = await self.get_symstatus_snapshot()

        count = sum([len(x) for x in symbols.values()])

        log.info(
            "trading_symbols_fetched",
            exchange=self.get_exchange(),
            count=count,
        )

        return symbols


class BinanceSymStatusSyncer(BaseSymStatusSyncer):
    def get_exchange(self) -> Exchange:
        return Exchange.BINANCE

    def get_interval_ms(self) -> int:
        return 1_000

    async def startup(self):
        url = settings.EXCHANGE_URLS[Exchange.BINANCE]["rest"]
        self._api = BinancePublicRESTAPI(url)

    async def shutdown(self):
        await self._api.close()

    async def get_symstatus_snapshot(self) -> dict[ExchangeCategory, set[str]]:
        resp: BinanceExchangeInfoRESTAPIResponse = await self._api.exchangeInfo()

        return {
            ExchangeCategory.SPOT: {
                instr.symbol
                for instr in resp.symbols
                if instr.status == BinanceSymbolStatus.TRADING
            }
        }


class BybitSymStatusSyncer(BaseSymStatusSyncer):
    def get_exchange(self) -> Exchange:
        return Exchange.BYBIT

    def get_interval_ms(self) -> int:
        return 1_000

    async def startup(self):
        url = settings.EXCHANGE_URLS[Exchange.BYBIT]["rest"]
        self._api = BybitPublicRESTAPI(url)

    async def shutdown(self):
        await self._api.close()

    async def get_symstatus_snapshot(self) -> dict[ExchangeCategory, set[str]]:
        result: dict[ExchangeCategory, set[str]] = {x: set() for x in ExchangeCategory}

        resps: list[BybitGetInstrumentsInfoRESTAPIResponse] = list(
            await asyncio.gather(
                self._api.get_instruments_info(category=BybitUnifiedAccCategory.SPOT),
                self._api.get_instruments_info(category=BybitUnifiedAccCategory.LINEAR),
                self._api.get_instruments_info(category=BybitUnifiedAccCategory.INVERSE),
                self._api.get_instruments_info(category=BybitUnifiedAccCategory.OPTION),
            )
        )

        for resp in resps:
            for instr in resp.result.list:
                category: ExchangeCategory | None = None

                if resp.result.category == BybitUnifiedAccCategory.SPOT:
                    category = ExchangeCategory.SPOT
                elif resp.result.category == BybitUnifiedAccCategory.LINEAR:
                    if instr.contractType == BybitLinearContractType.LIN_PERP:
                        category = ExchangeCategory.FUT_PERP
                    elif instr.contractType == BybitLinearContractType.LIN_FUT:
                        category = ExchangeCategory.FUT_EXP
                elif resp.result.category == BybitUnifiedAccCategory.INVERSE:
                    if instr.contractType == BybitLinearContractType.INV_PERP:
                        category = ExchangeCategory.FUT_PERP
                    elif instr.contractType == BybitLinearContractType.INV_FUT:
                        category = ExchangeCategory.FUT_EXP
                elif resp.result.category == BybitUnifiedAccCategory.OPTION:
                    category = ExchangeCategory.OPTION

                if not category:
                    continue

                result[category].add(instr.symbol)

        return result


SYNCERS_LIST: list[type[BaseSymStatusSyncer]] = [
    BinanceSymStatusSyncer,
    BybitSymStatusSyncer,
]


class SymStatusSyncerApp(BaseApp):
    def get_name(self):
        return "symstatus_syncer"

    def get_title(self):
        return "SymStatus syncer"

    def add_args(self, parser): ...

    async def startup(self):
        self._common_cache = CommonCache(settings.REDIS_HOST, settings.REDIS_PORT)
        self._syncers: list[BaseSymStatusSyncer] = [syncer_cls() for syncer_cls in SYNCERS_LIST]
        self._last_run_at: dict[Exchange, int] = {}

        for syncer in self._syncers:
            key = syncer.get_exchange()
            self._last_run_at[key] = get_time_ms()
            await syncer.startup()

        url = HttpUrl(settings.SYMSTATUS_SYNCER_URL)
        if not url.port:
            raise ValueError("Empty port in config")

        config = uvicorn.Config(api, host="0.0.0.0", port=url.port, log_level=logging.INFO)
        self._api_server = uvicorn.Server(config)
        self._api_server_task = asyncio.create_task(self._api_server.serve())

    async def shutdown(self):
        self._api_server.should_exit = True
        await self._api_server_task

        for syncer in self._syncers:
            await syncer.shutdown()

        await self._common_cache.close()

    async def execute(self):
        while 1:
            if self._api_server_task.done():
                exc = self._api_server_task.exception()
                if exc:
                    raise exc

            keys = []
            coros = []

            for syncer in self._syncers:
                key = syncer.get_exchange()
                last_run = self._last_run_at[key]
                interval_ms = syncer.get_interval_ms()
                now = get_time_ms()

                if (now - last_run) > interval_ms:
                    keys.append(key)
                    coros.append(syncer.run())

            symbols_snapshots: list[dict[ExchangeCategory, set[str]]] = await asyncio.gather(*coros)

            for k, s in zip(keys, symbols_snapshots):
                for cat, symbols in s.items():
                    await self._common_cache.update_trading_symbols(
                        exchange=k, ex_category=cat, symbols=symbols
                    )

                    trading_symbols_count.labels(exchange=k, exchange_category=cat).set(
                        len(symbols)
                    )

                self._last_run_at[k] = get_time_ms()

            await asyncio.sleep(0.2)


if __name__ == "__main__":
    app = SymStatusSyncerApp()
    app.run()
