from decimal import Decimal

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    AsyncSession,
    AsyncEngine,
    async_sessionmaker,
)
from redis.asyncio import Redis

import settings
from src.core.db import BaseModel
from src.core.utils import get_time_ms
from src.core.schemas import Exchange, OrderbookSchema
from src.core.dal import CandleDAL, OrderDAL, WalletDAL
from src.core.cache import CommonCache, OrderbookCache
from src.apps.order_manager.client import OrderManagerClient


@pytest.fixture
def db_engine():
    return create_async_engine(settings.PG_CONN_STR, echo=False, future=True)


@pytest.fixture
def db_session_factory(db_engine: AsyncEngine):
    return async_sessionmaker(
        bind=db_engine,
        autoflush=False,
        autocommit=False,
        autobegin=False,
        class_=AsyncSession,
        expire_on_commit=False,
    )  # type: ignore[call-overload]


@pytest.fixture
async def db_session(db_session_factory):
    async with db_session_factory() as session:
        yield session


@pytest.fixture
async def common_cache():
    cache = CommonCache(
        host=settings.REDIS_HOST,
        port=settings.REDIS_PORT,
    )

    yield cache

    await cache.close()


@pytest.fixture
async def orderbook_cache():
    cache = OrderbookCache(
        host=settings.REDIS_HOST,
        port=settings.REDIS_PORT,
    )

    yield cache

    await cache.close()


@pytest.fixture
async def redis_client():
    client = Redis(
        host=settings.REDIS_HOST,
        port=settings.REDIS_PORT,
        decode_responses=True,
    )

    yield client

    await client.aclose()


@pytest.fixture
async def candle_dal(db_session: AsyncSession):
    return CandleDAL(db_session)


@pytest.fixture
async def order_dal(db_session: AsyncSession):
    return OrderDAL(db_session)


@pytest.fixture
async def wallet_dal(db_session: AsyncSession):
    return WalletDAL(db_session)


@pytest.fixture
async def order_manager_client():
    client = OrderManagerClient(settings.ORDER_MANAGER_URL)
    yield client
    await client.close()


@pytest.fixture(scope="session")
def default_exchange():
    return Exchange.BYBIT


@pytest.fixture(scope="session")
def default_base_asset():
    return "NOTEXIST"


@pytest.fixture(scope="session")
def default_quote_asset():
    return "USDT"


@pytest.fixture(scope="session")
def default_symbol(default_base_asset: str, default_quote_asset: str):
    return f"{default_base_asset}{default_quote_asset}"


@pytest.fixture
def empty_orderbook(default_exchange: Exchange, default_symbol: str):
    return OrderbookSchema(exchange=default_exchange, symbol=default_symbol)


@pytest.fixture
def default_orderbook(default_exchange: Exchange, default_symbol: str):
    mid_price = 100
    asks = {Decimal(i * 1000): Decimal(i * 10) for i in range(mid_price + 1, mid_price + 51)}
    bids = {Decimal(i * 1000): Decimal(i * 10) for i in range(mid_price - 1, mid_price - 51, -1)}
    now = get_time_ms()

    return OrderbookSchema(
        exchange=default_exchange,
        symbol=default_symbol,
        updated_at=now,
        last_update_id=now,
        asks=asks,
        bids=bids,
    )


@pytest.fixture(autouse=True)
async def clear_cache(redis_client: Redis):
    yield

    for db_num in range(4):
        await redis_client.execute_command("SELECT", db_num)
        await redis_client.flushdb()


@pytest.fixture(autouse=True)
async def clear_database(db_session: AsyncSession):
    yield

    async with db_session.begin():
        for table in BaseModel.metadata.tables.keys():
            await db_session.execute(sa.text(f"TRUNCATE {table} CASCADE"))
