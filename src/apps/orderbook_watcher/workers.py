import asyncio

import aiohttp

import settings
from src.core.base_worker import BaseWorker
from src.core.cache import OrderbookCache
from src.core.schemas import OrderbookSchema
from src.exchanges.bybit.schemas import BybitWSReq, BybitOrderbookMessage


class BaseOrderbookWatcherWorker(BaseWorker):
    async def startup(self):
        self._ob_cache = OrderbookCache(settings.REDIS_HOST, settings.REDIS_PORT, conn_pool_size=8)

    async def shutdown(self):
        await self._ob_cache.close()


class BybitOrderbookWatcherWorker(BaseOrderbookWatcherWorker):
    def get_name(self):
        return "bybit_orderbook_watcher_worker"

    async def _subscribe(self):
        step = 10
        for i in range(0, len(self.symbols), step):
            req = BybitWSReq(
                op="subscribe", args=[f"orderbook.50.{s}" for s in self.symbols[i : i + step]]
            )
            await self._ws.send_json(req.model_dump())
            await asyncio.sleep(0.25)

        self.l.info("subscribed_to_topics", count=len(self.symbols))

    async def _handle_orderbook_message(self, data: dict):
        msg = BybitOrderbookMessage.model_validate(data)
        symbol = msg.data.s
        ob = self._orderbooks[symbol]

        if msg.data.u == 1:
            ob.reset()

        ob.apply_delta(
            updated_at=msg.ts, last_update_id=msg.data.u, asks=msg.data.a, bids=msg.data.b
        )

        await self._ob_cache.update_orderbook(
            exchange=self.exchange, symbol=symbol, orderbook=self._orderbooks[symbol]
        )

    async def startup(self):
        self._orderbooks: dict[str, OrderbookSchema] = {
            s: OrderbookSchema(exchange=self.exchange, symbol=s) for s in self.symbols
        }

        self._session = aiohttp.ClientSession()
        ws_url = settings.EXCHANGE_URLS[self.exchange]["websocket"]
        self._ws = await self._session.ws_connect(ws_url)
        asyncio.create_task(self._subscribe())

        await super().startup()

    async def shutdown(self):
        await self._ws.close()
        await self._session.close()

        await super().shutdown()

    async def execute(self):
        async for msg in self._ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                data = msg.json()
                if "success" in data:
                    continue
                await self._handle_orderbook_message(data)
            elif msg.type == aiohttp.WSMsgType.ERROR:
                raise RuntimeError(f"WebSocket error: {msg.data}, extra: {msg.extra}")
            elif msg.type == aiohttp.WSMsgType.CLOSED:
                raise RuntimeError("WebSocket server closed connection")


class OKXOrderbookWatcherWorker(BaseOrderbookWatcherWorker):
    def get_name(self):
        return "okx_orderbook_watcher_worker"


class MEXCOrderbookWatcherWorker(BaseOrderbookWatcherWorker):
    def get_name(self):
        return "mexc_orderbook_watcher_worker"
