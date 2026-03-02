import asyncio
import collections

import aiohttp

import settings
from src.core.base_worker import BaseWorker
from src.core.dal import CandleDAL
from src.core.db import AsyncDBSession
from src.core.cache import CandleCache
from src.core.schemas import CandleSchema
from src.exchanges.bybit.schemas import BybitWSReq, BybitKlineMessage


class BaseCandleWatcherWorker(BaseWorker):
    async def _handle_candle_update(self, last_update_id: int, confirm: bool, candle: CandleSchema):
        if last_update_id <= self._last_update[candle.symbol]:
            return

        self._last_update[candle.symbol] = last_update_id
        await self._candle_cache.set_curr_candle(candle)

        if not confirm:
            return

        await self._confirm_candle_queue.put(candle)

    async def _save_confirmed_candles(self):
        async with AsyncDBSession() as session:
            candle_dal = CandleDAL(session)

            while True:
                candle: CandleSchema = await self._confirm_candle_queue.get()

                async with session.begin():
                    await candle_dal.safe_insert(candle)

                self.l.debug(
                    "candle_period_confirmed_websocket",
                    exchange=candle.exchange.name,
                    symbol=candle.symbol,
                    time=candle.time,
                )
                self._confirm_candle_queue.task_done()

    async def startup(self):
        self._confirm_candle_queue: asyncio.Queue = asyncio.Queue()
        self._confirm_candle_task = asyncio.create_task(self._save_confirmed_candles())
        self._last_update: dict[str, int] = collections.defaultdict(int)
        self._candle_cache = CandleCache(host=settings.REDIS_HOST, port=settings.REDIS_PORT)

    async def shutdown(self):
        self._confirm_candle_task.cancel()
        await self._candle_cache.close()
        self._last_update.clear()


class BybitCandleWatcherWorker(BaseCandleWatcherWorker):
    def get_name(self):
        return "bybit_candle_watcher_worker"

    async def _subscribe(self):
        step = 10
        interval = CandleSchema.INTERVAL.to_bybit()
        for i in range(0, len(self.symbols), step):
            req = BybitWSReq(
                op="subscribe", args=[f"kline.{interval}.{s}" for s in self.symbols[i : i + step]]
            )

            await self._ws.send_json(req.model_dump())
            await asyncio.sleep(0.25)

        self.l.info("subscribed_to_topics", count=len(self.symbols))

    async def _handle_stream_msg(self, data: dict):
        stream_msg = BybitKlineMessage.model_validate(data)

        for kline in stream_msg.data:
            candle = kline.to_candle(stream_msg.symbol)
            asyncio.create_task(self._handle_candle_update(kline.timestamp, kline.confirm, candle))

    async def startup(self):
        self._session = aiohttp.ClientSession()
        self._ws = await self._session.ws_connect(
            settings.EXCHANGE_URLS[self.exchange]["websocket"]
        )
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

                try:
                    await self._handle_stream_msg(data)
                except Exception as exc:
                    self.l.exception(exc)
                    continue

            elif msg.type == aiohttp.WSMsgType.ERROR:
                raise RuntimeError(f"WebSocket error: {msg.data}, extra: {msg.extra}")
            elif msg.type == aiohttp.WSMsgType.CLOSED:
                raise RuntimeError("WebSocket server closed connection")


class OKXCandleWatcherWorker(BaseCandleWatcherWorker):
    def get_name(self):
        return "okx_candle_watcher_worker"


class MEXCCandleWatcherWorker(BaseCandleWatcherWorker):
    def get_name(self):
        return "mexc_candle_watcher_worker"
