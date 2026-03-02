import asyncio
from decimal import Decimal

import pytest
import pydantic
from sortedcontainers import SortedDict  # type: ignore[import-untyped]
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.utils import get_time_ms
from src.core.cache import OrderbookCache
from src.core.dal import WalletDAL
from src.core.schemas import (
    Exchange,
    OrderbookSchema,
    OrderbookLevel,
    OrderSide,
    OrderStatus,
    OrderType,
    OrderTriggeredByType,
)
from src.core.utils import load_test_params
from src.apps.order_manager.client import OrderManagerClient
from src.apps.order_manager.schemas import PlaceOrderReqSchema


EXECUTION_WAIT_TIME = 0.75


def get_test_ids(val):
    return val.id


class MarketOrderSimulationTestParams(pydantic.BaseModel):
    id: str
    order_quantity: Decimal
    order_side: OrderSide
    init_base_asset_balance: Decimal
    init_quote_asset_balance: Decimal

    asks: list[tuple[Decimal, Decimal]]
    bids: list[tuple[Decimal, Decimal]]

    expected_status: OrderStatus
    expected_quantity_filled: Decimal
    expected_base_asset_balance: Decimal
    expected_quote_asset_balance: Decimal


class LimitOrderSimulationTestParams(pydantic.BaseModel):
    id: str

    order_quantity: Decimal
    order_side: OrderSide
    order_price: Decimal

    init_base_asset_balance: Decimal
    init_quote_asset_balance: Decimal

    init_asks: list[tuple[Decimal, Decimal]]
    init_bids: list[tuple[Decimal, Decimal]]

    test_asks: list[tuple[Decimal, Decimal]]
    test_bids: list[tuple[Decimal, Decimal]]

    expected_status_after_place: OrderStatus
    expected_status_after_test_quotes: OrderStatus
    expected_quantity_filled: Decimal
    expected_base_asset_balance: Decimal
    expected_quote_asset_balance: Decimal


class ConditionalOrderTriggerTestParams(pydantic.BaseModel):
    id: str

    place_order_schema: PlaceOrderReqSchema

    init_asks: list[tuple[Decimal, Decimal]]
    init_bids: list[tuple[Decimal, Decimal]]

    test_asks: list[tuple[Decimal, Decimal]]
    test_bids: list[tuple[Decimal, Decimal]]

    expected_triggered_by: OrderTriggeredByType


async def verify_wallet_balance(
    db_session: AsyncSession,
    wallet_dal: WalletDAL,
    exchange: Exchange,
    asset: str,
    expected_balance: Decimal,
):
    async with db_session.begin():
        wallet = await wallet_dal.get_wallet(exchange, asset)

    assert wallet.balance == expected_balance, (
        f"Expected {asset} balance {expected_balance}, got {wallet.balance}"
    )


def create_orderbook(
    exchange: Exchange,
    symbol: str,
    asks: dict[Decimal, Decimal],
    bids: dict[Decimal, Decimal],
) -> OrderbookSchema:
    now = get_time_ms()
    return OrderbookSchema(
        exchange=exchange,
        symbol=symbol,
        updated_at=now,
        last_update_id=now,
        asks=asks,
        bids=bids,
    )


@pytest.mark.parametrize(
    "params",
    load_test_params("test_market_order_simulation", MarketOrderSimulationTestParams),
    ids=get_test_ids,
)
async def test_market_order_simulation(
    params: MarketOrderSimulationTestParams,
    order_manager_client: OrderManagerClient,
    orderbook_cache: OrderbookCache,
    db_session: AsyncSession,
    wallet_dal: WalletDAL,
    default_exchange: Exchange,
    default_symbol: str,
    default_base_asset: str,
    default_quote_asset: str,
):
    orderbook = create_orderbook(
        default_exchange,
        default_symbol,
        asks=SortedDict(params.asks),
        bids=SortedDict(params.bids),
    )
    await orderbook_cache.update_orderbook(default_exchange, default_symbol, orderbook)

    async with db_session.begin():
        await wallet_dal.deposit(
            default_exchange, default_base_asset, params.init_base_asset_balance
        )

    async with db_session.begin():
        await wallet_dal.deposit(
            default_exchange, default_quote_asset, params.init_quote_asset_balance
        )

    await asyncio.sleep(EXECUTION_WAIT_TIME)

    body = PlaceOrderReqSchema(
        exchange=default_exchange,
        symbol=default_symbol,
        type=OrderType.MARKET,
        side=params.order_side,
        quantity=params.order_quantity,
    )
    order = await order_manager_client.place_test_order(body)

    await asyncio.sleep(EXECUTION_WAIT_TIME)

    order = await order_manager_client.get_test_order(order.id)
    assert order.status == params.expected_status
    assert order.quantity_filled == params.expected_quantity_filled

    await verify_wallet_balance(
        db_session,
        wallet_dal,
        default_exchange,
        default_base_asset,
        params.expected_base_asset_balance,
    )

    await verify_wallet_balance(
        db_session,
        wallet_dal,
        default_exchange,
        default_quote_asset,
        params.expected_quote_asset_balance,
    )


@pytest.mark.parametrize(
    "params",
    load_test_params("test_limit_order_simulation", LimitOrderSimulationTestParams),
    ids=get_test_ids,
)
async def test_limit_order_simulation(
    params: LimitOrderSimulationTestParams,
    order_manager_client: OrderManagerClient,
    orderbook_cache: OrderbookCache,
    db_session: AsyncSession,
    wallet_dal: WalletDAL,
    default_exchange: Exchange,
    default_symbol: str,
    default_base_asset: str,
    default_quote_asset: str,
):
    orderbook = create_orderbook(
        default_exchange,
        default_symbol,
        asks=SortedDict(params.init_asks),
        bids=SortedDict(params.init_bids),
    )
    await orderbook_cache.update_orderbook(default_exchange, default_symbol, orderbook)

    async with db_session.begin():
        await wallet_dal.deposit(
            default_exchange, default_base_asset, params.init_base_asset_balance
        )

    async with db_session.begin():
        await wallet_dal.deposit(
            default_exchange, default_quote_asset, params.init_quote_asset_balance
        )

    body = PlaceOrderReqSchema(
        exchange=default_exchange,
        symbol=default_symbol,
        type=OrderType.LIMIT,
        side=params.order_side,
        quantity=params.order_quantity,
        price=params.order_price,
    )
    order = await order_manager_client.place_test_order(body)

    await asyncio.sleep(EXECUTION_WAIT_TIME)

    order = await order_manager_client.get_test_order(order.id)
    assert order.status == params.expected_status_after_place

    orderbook.apply_delta(
        updated_at=get_time_ms(),
        last_update_id=get_time_ms(),
        asks=[OrderbookLevel(p=lvl[0], q=lvl[1]) for lvl in params.test_asks],
        bids=[OrderbookLevel(p=lvl[0], q=lvl[1]) for lvl in params.test_bids],
    )
    await orderbook_cache.update_orderbook(default_exchange, default_symbol, orderbook)

    await asyncio.sleep(EXECUTION_WAIT_TIME)

    order = await order_manager_client.get_test_order(order.id)
    assert order.status == params.expected_status_after_test_quotes
    assert order.quantity_filled == params.expected_quantity_filled

    await verify_wallet_balance(
        db_session,
        wallet_dal,
        default_exchange,
        default_quote_asset,
        params.expected_quote_asset_balance,
    )

    await verify_wallet_balance(
        db_session,
        wallet_dal,
        default_exchange,
        default_base_asset,
        params.expected_base_asset_balance,
    )


@pytest.mark.parametrize(
    "params",
    load_test_params("test_conditional_order_trigger", ConditionalOrderTriggerTestParams),
    ids=get_test_ids,
)
async def test_conditional_order_trigger(
    params: ConditionalOrderTriggerTestParams,
    order_manager_client: OrderManagerClient,
    orderbook_cache: OrderbookCache,
    default_exchange: Exchange,
    default_symbol: str,
):
    orderbook = create_orderbook(
        default_exchange,
        default_symbol,
        asks=SortedDict(params.init_asks),
        bids=SortedDict(params.init_bids),
    )
    await orderbook_cache.update_orderbook(default_exchange, default_symbol, orderbook)

    order = await order_manager_client.place_test_order(params.place_order_schema)

    await asyncio.sleep(EXECUTION_WAIT_TIME)

    orderbook.apply_delta(
        updated_at=get_time_ms(),
        last_update_id=get_time_ms(),
        asks=[OrderbookLevel(p=lvl[0], q=lvl[1]) for lvl in params.test_asks],
        bids=[OrderbookLevel(p=lvl[0], q=lvl[1]) for lvl in params.test_bids],
    )
    await orderbook_cache.update_orderbook(default_exchange, default_symbol, orderbook)

    await asyncio.sleep(EXECUTION_WAIT_TIME)

    order = await order_manager_client.get_test_order(order.id)
    assert bool(order.triggered_by_order_id)
    assert order.triggered_by_type == params.expected_triggered_by
