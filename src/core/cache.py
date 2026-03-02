import structlog
from redis.asyncio import Redis, ConnectionPool

import uuid

from src.core.schemas import Exchange, ExchangeCategory, CandleSchema, OrderbookSchema, OrderSchema


class BaseCache:
    def __init__(self, host: str, port: int, conn_pool_size: int | None = None):
        self.l = structlog.get_logger(self.get_name())
        self._conn_pool: ConnectionPool | None = None

        if conn_pool_size:
            self._conn_pool = ConnectionPool(
                host=host,
                port=port,
                db=self.get_db_num(),
                decode_responses=True,
                max_connections=conn_pool_size,
            )
            self.redis = Redis(connection_pool=self._conn_pool)
        else:
            self.redis = Redis(host=host, port=port, db=self.get_db_num(), decode_responses=True)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args, **kwargs):
        await self.close()
        return

    def get_name(self) -> str:
        raise NotImplementedError

    def get_db_num(self) -> int:
        raise NotImplementedError

    async def close(self):
        await self.redis.aclose()
        if self._conn_pool:
            await self._conn_pool.aclose()
        self.l.debug("cache_closed")


class CommonCache(BaseCache):
    def get_name(self) -> str:
        return "common_cache"

    def get_db_num(self) -> int:
        return 0

    async def has_trading_symbols(self) -> bool:
        async for _ in self.redis.scan_iter("symstatus:*"):
            return True
        return False

    async def update_trading_symbols(
        self, exchange: Exchange, ex_category: ExchangeCategory, symbols: set[str]
    ):
        key = f"symstatus:{exchange}:{ex_category}"
        async with self.redis.pipeline() as pipe:
            pipe.delete(key)
            pipe.sadd(key, *symbols)
            pipe.expire(key, 20)
            await pipe.execute()

    async def get_trading_symbols(
        self, exchange: Exchange, ex_category: ExchangeCategory
    ) -> set[str]:
        key = f"symstatus:{exchange}:{ex_category}"
        result: set[str] = await self.redis.smembers(key)  # type: ignore[misc]
        return result


class CandleCache(BaseCache):
    def get_name(self) -> str:
        return "candle_cache"

    def get_db_num(self) -> int:
        return 1

    async def set_curr_candle(self, candle: CandleSchema):
        key = f"curr_candle:{candle.exchange}:{candle.symbol}"
        await self.redis.set(key, candle.model_dump_json(), ex=120)

    async def get_curr_candle(self, exchange: Exchange, symbol: str) -> CandleSchema | None:
        key = f"curr_candle:{exchange}:{symbol}"
        result = await self.redis.get(key)

        try:
            candle = CandleSchema.model_validate_json(result)
        except Exception:
            candle = None

        return candle


class OrderbookCache(BaseCache):
    def get_name(self) -> str:
        return "orderbook_cache"

    def get_db_num(self) -> int:
        return 2

    async def update_orderbook(self, exchange: Exchange, symbol: str, orderbook: OrderbookSchema):
        key = f"ob:data:{exchange}:{symbol}"
        new_ob = orderbook.model_copy(deep=True)
        new_ob.shrink(30)
        await self.redis.set(key, new_ob.model_dump_json())

    async def get_orderbook(self, exchange: Exchange, symbol: str) -> OrderbookSchema | None:
        key = f"ob:data:{exchange}:{symbol}"
        result = await self.redis.get(key)
        if not result:
            return None
        return OrderbookSchema.model_validate_json(result)


class OrderCache(BaseCache):
    def get_name(self) -> str:
        return "order_cache"

    def get_db_num(self) -> int:
        return 3

    async def _get_opened_order_keys(self) -> set[str]:
        return {key async for key in self.redis.scan_iter("opened_order:*")}

    async def sync_opened_orders(self, opened_orders: list[OrderSchema]):
        opened_order_keys = await self._get_opened_order_keys()

        async with self.redis.pipeline() as pipe:
            pipe.delete(*opened_order_keys)

            for order in opened_orders:
                key = f"opened_order:{order.id}"
                pipe.set(key, order.model_dump_json())

            await pipe.execute()

    async def upsert_opened_order(self, order: OrderSchema) -> None:
        key = f"opened_order:{order.id}"

        async with self.redis.pipeline() as pipe:
            pipe.set(key, order.model_dump_json())
            await pipe.execute()

        self.l.debug("upsert_opened_order_to_cache", order_id=str(order.id))

    async def remove_opened_order(self, order_id: uuid.UUID) -> None:
        key = f"opened_order:{order_id}"

        async with self.redis.pipeline() as pipe:
            pipe.delete(key)
            await pipe.execute()

        self.l.debug("removed_order_from_cache", order_id=str(order_id))

    async def get_opened_orders(self) -> list[OrderSchema]:
        opened_order_keys = await self._get_opened_order_keys()

        orders = []

        async with self.redis.pipeline() as pipe:
            for key in opened_order_keys:
                pipe.get(key)
            orders = await pipe.execute()

        return [OrderSchema.model_validate_json(o) for o in orders]
