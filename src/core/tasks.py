import asyncio

import settings
from src.core.db import AsyncDBSession
from src.core.dal import OrderDAL
from src.core.cache import OrderCache
from src.core.schemas import Exchange

from src.scripts.sync_candle_history import sync_candle_history


@settings.broker.task(
    task_name="sync_candle_history_task",
    schedule=[
        {"cron": "*/15 * * * *", "args": [Exchange.BYBIT]},
    ],
)
async def sync_candle_history_task(exchange: Exchange):
    await asyncio.sleep(5)  # Delay for get available data from exchanges
    await sync_candle_history(exchange, 1)


@settings.broker.task(
    task_name="sync_test_orders_cache",
    schedule=[
        {"cron": "*/1 * * * *"},
    ],
)
async def sync_test_orders_cache():
    async with AsyncDBSession() as session:
        order_dal = OrderDAL(session)

        async with session.begin():
            opened_order_models = await order_dal.get_opened_orders()

        if not opened_order_models:
            return

        opened_order_schemas = [o.to_schema() for o in opened_order_models]

    async with OrderCache(settings.REDIS_HOST, settings.REDIS_PORT) as order_cache:
        await order_cache.sync_opened_orders(opened_order_schemas)
