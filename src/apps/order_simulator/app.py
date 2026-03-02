import uuid
import asyncio
import collections
from decimal import Decimal

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

import settings
from src.core.base_app import BaseApp
from src.core.db import AsyncDBSession
from src.core.dal import OrderDAL, WalletDAL
from src.core.cache import OrderbookCache, OrderCache
from src.core.schemas import (
    OrderType,
    OrderStatus,
    OrderSide,
    OrderSchema,
    OrderTriggeredByType,
)
from src.apps.order_simulator.schemas import (
    OrderSimulatorEvent,
    OrderFilledEventArgs,
    OrderRejectedEventArgs,
    OrderPartiallyFilledEventArgs,
)


ORDER_SIMULATOR_EVENT_CHANNEL = "order_simulator:event"


class OrderSimulatorApp(BaseApp):
    def __init__(self):
        super().__init__()
        self._market_orders: list[OrderSchema] = []
        self._limit_orders: list[OrderSchema] = []
        self._cond_orders: list[OrderSchema] = []

        self._last_ob_update_per_order: dict[uuid.UUID, int] = collections.defaultdict(int)

    def get_name(self) -> str:
        return "order_simulator_app"

    def get_title(self) -> str:
        return "Order simulator"

    def add_args(self, _): ...

    def _fill_order(
        self, order_schema: OrderSchema, levels: list[tuple[Decimal, Decimal]]
    ) -> tuple[Decimal, Decimal]:
        base_asset_change = Decimal()
        quote_asset_change = Decimal()

        remaining_quantity = order_schema.quantity - order_schema.quantity_filled
        ob_lvls_eaten = 0

        for p, q in levels:
            if q >= remaining_quantity:
                base_asset_change += remaining_quantity
                level_profit = p * remaining_quantity
                quote_asset_change += level_profit
                ob_lvls_eaten += 1
                break

            else:
                base_asset_change += q
                level_profit = p * q
                quote_asset_change += level_profit
                remaining_quantity -= q
                ob_lvls_eaten += 1

        if order_schema.side == OrderSide.BUY:
            quote_asset_change *= Decimal("-1")

        if order_schema.side == OrderSide.SELL:
            base_asset_change *= Decimal("-1")

        self.l.debug(
            "fill_order",
            levels_eaten=ob_lvls_eaten,
            base_asset_change=str(base_asset_change),
            quote_asset_change=str(quote_asset_change),
        )

        return base_asset_change, quote_asset_change

    async def _execute_market_orders(self):
        async with AsyncDBSession() as session:
            wallet_dal = WalletDAL(session)
            order_dal = OrderDAL(session)

            for order_schema in self._market_orders:
                quote_asset = "USDT"
                base_asset = order_schema.symbol.replace(quote_asset, "")

                orderbook = await self._ob_cache.get_orderbook(
                    order_schema.exchange, order_schema.symbol
                )

                if not orderbook:
                    self.l.warning(
                        "orderbook_not_found",
                        exchange=order_schema.exchange,
                        symbol=order_schema.symbol,
                    )
                    continue

                if self._last_ob_update_per_order[order_schema.id] == orderbook.last_update_id:
                    continue

                if order_schema.side == OrderSide.BUY:
                    levels = orderbook.asks.items()
                elif order_schema.side == OrderSide.SELL:
                    levels = reversed(orderbook.bids.items())

                base_asset_change, quote_asset_change = self._fill_order(order_schema, levels)

                async with session.begin():
                    await wallet_dal.trade(
                        exchange=order_schema.exchange, asset=base_asset, change=base_asset_change
                    )

                    await wallet_dal.trade(
                        exchange=order_schema.exchange, asset=quote_asset, change=quote_asset_change
                    )

                    order_model = await order_dal.get(order_schema.id)
                    if not order_model:
                        self.l.error("failed_to_find_order", order_id=order_schema.id)
                        continue

                    order_model.quantity_filled += abs(base_asset_change)
                    is_partially_filled = order_model.quantity_filled != order_model.quantity
                    if not is_partially_filled:
                        order_model.status = OrderStatus.FILLED

                    session.add(order_model)
                    order_schema = order_model.to_schema()

                await self._order_cache.upsert_opened_order(order_schema)

                if is_partially_filled:
                    self._last_ob_update_per_order[order_schema.id] = orderbook.last_update_id

                    self.l.info(
                        "market_order_partially_filled",
                        order_id=str(order_schema.id),
                        quote_asset_change=str(quote_asset_change),
                        base_asset_change=str(base_asset_change),
                        order_price=str(order_schema.price),
                        quantity_filled=str(order_schema.quantity_filled),
                        quantity_left=str(order_schema.quantity - order_schema.quantity_filled),
                    )

                    event = OrderSimulatorEvent(
                        args=OrderPartiallyFilledEventArgs(
                            order_id=order_schema.id,
                            base_asset_change=base_asset_change,
                            quote_asset_change=quote_asset_change,
                            quantity_filled=order_schema.quantity_filled,
                            quantity_left=order_schema.quantity - order_schema.quantity_filled,
                        ),
                    )

                else:
                    if not order_schema.take_profit and not order_schema.stop_loss:
                        await self._order_cache.remove_opened_order(order_schema.id)

                    del self._last_ob_update_per_order[order_schema.id]

                    self.l.info(
                        "market_order_processed",
                        order_id=str(order_schema.id),
                        quote_asset_change=str(quote_asset_change),
                        base_asset_change=str(base_asset_change),
                        order_price=str(order_schema.price),
                    )

                    event = OrderSimulatorEvent(
                        args=OrderFilledEventArgs(
                            order_id=order_schema.id,
                            base_asset_change=base_asset_change,
                            quote_asset_change=quote_asset_change,
                        ),
                    )

                await self._redis.publish(ORDER_SIMULATOR_EVENT_CHANNEL, event.model_dump_json())
                return

    async def _reject_order(self, session: AsyncSession, order_id: uuid.UUID):
        order_dal = OrderDAL(session)

        async with session.begin():
            order_model = await order_dal.get(order_id)
            if not order_model:
                self.l.error("failed_to_find_order", order_id=str(order_id))
                return

            order_model.status = OrderStatus.REJECTED

            event = OrderSimulatorEvent(
                args=OrderRejectedEventArgs(
                    order_id=order_id,
                ),
            )
            await self._redis.publish(ORDER_SIMULATOR_EVENT_CHANNEL, event.model_dump_json())
            await self._order_cache.remove_opened_order(order_id)

    async def _execute_limit_orders(self):
        async with AsyncDBSession() as session:
            for order_schema in self._limit_orders:
                quote_asset = "USDT"
                base_asset = order_schema.symbol.replace(quote_asset, "")

                orderbook = await self._ob_cache.get_orderbook(
                    order_schema.exchange, order_schema.symbol
                )

                if not orderbook:
                    self.l.warning(
                        "orderbook_not_found",
                        exchange=order_schema.exchange,
                        symbol=order_schema.symbol,
                    )
                    continue

                if self._last_ob_update_per_order[order_schema.id] == orderbook.last_update_id:
                    continue

                best_levels: list[tuple[Decimal, Decimal]] = []

                if order_schema.side == OrderSide.BUY:
                    for p, q in orderbook.asks.items():
                        if p > order_schema.price:
                            break

                        best_levels.append((p, q))

                elif order_schema.side == OrderSide.SELL:
                    for p, q in reversed(orderbook.bids.items()):
                        if p < order_schema.price:
                            break

                        best_levels.append((p, q))

                if not best_levels:
                    continue

                base_asset_change, quote_asset_change = self._fill_order(order_schema, best_levels)

                wallet_dal = WalletDAL(session)
                order_dal = OrderDAL(session)

                async with session.begin():
                    await wallet_dal.trade(
                        exchange=order_schema.exchange, asset=base_asset, change=base_asset_change
                    )

                    await wallet_dal.trade(
                        exchange=order_schema.exchange, asset=quote_asset, change=quote_asset_change
                    )

                    order_model = await order_dal.get(order_schema.id)
                    if not order_model:
                        self.l.error("failed_to_find_order", order_id=order_schema.id)
                        continue

                    order_model.quantity_filled += abs(base_asset_change)

                    is_partially_filled = order_model.quantity_filled != order_model.quantity
                    if not is_partially_filled:
                        order_model.status = OrderStatus.FILLED

                    session.add(order_model)
                    order_schema = order_model.to_schema()

                await self._order_cache.upsert_opened_order(order_schema)

                if is_partially_filled:
                    self._last_ob_update_per_order[order_schema.id] = orderbook.last_update_id

                    self.l.info(
                        "limit_order_partially_filled",
                        order_id=str(order_schema.id),
                        quote_asset_change=str(quote_asset_change),
                        base_asset_change=str(base_asset_change),
                        order_price=str(order_schema.price),
                        quantity_filled=str(order_schema.quantity_filled),
                        quantity_left=str(order_schema.quantity - order_schema.quantity_filled),
                    )

                    event = OrderSimulatorEvent(
                        args=OrderPartiallyFilledEventArgs(
                            order_id=order_schema.id,
                            base_asset_change=base_asset_change,
                            quote_asset_change=quote_asset_change,
                            quantity_filled=order_schema.quantity_filled,
                            quantity_left=order_schema.quantity - order_schema.quantity_filled,
                        ),
                    )

                else:
                    if not order_schema.take_profit and not order_schema.stop_loss:
                        await self._order_cache.remove_opened_order(order_schema.id)

                    del self._last_ob_update_per_order[order_schema.id]

                    self.l.info(
                        "limit_order_full_filled",
                        order_id=str(order_schema.id),
                        quote_asset_change=str(quote_asset_change),
                        base_asset_change=str(base_asset_change),
                        order_price=str(order_schema.price),
                    )

                    event = OrderSimulatorEvent(
                        args=OrderFilledEventArgs(
                            order_id=order_schema.id,
                            base_asset_change=base_asset_change,
                            quote_asset_change=quote_asset_change,
                        ),
                    )

                await self._redis.publish(ORDER_SIMULATOR_EVENT_CHANNEL, event.model_dump_json())
                return

    async def _execute_cond_orders(self):
        async with AsyncDBSession() as session:
            order_dal = OrderDAL(session)

            for order_schema in self._cond_orders:
                orderbook = await self._ob_cache.get_orderbook(
                    order_schema.exchange, order_schema.symbol
                )

                if not orderbook:
                    self.l.warning(
                        "orderbook_not_found",
                        exchange=order_schema.exchange,
                        symbol=order_schema.symbol,
                    )
                    continue

                if order_schema.side == OrderSide.BUY:
                    best_level = orderbook.best_bid
                elif order_schema.side == OrderSide.SELL:
                    best_level = orderbook.best_ask

                if not best_level:
                    continue

                current_price, _ = best_level

                should_execute = False
                execution_price = None
                triggered_by_type: OrderTriggeredByType | None = None

                if order_schema.side == OrderSide.BUY:
                    if order_schema.take_profit and current_price >= order_schema.take_profit:
                        should_execute = True
                        execution_price = order_schema.take_profit
                        triggered_by_type = OrderTriggeredByType.TAKE_PROFIT
                    elif order_schema.stop_loss and current_price <= order_schema.stop_loss:
                        should_execute = True
                        execution_price = order_schema.stop_loss
                        triggered_by_type = OrderTriggeredByType.STOP_LOSS
                elif order_schema.side == OrderSide.SELL:
                    if order_schema.take_profit and current_price <= order_schema.take_profit:
                        should_execute = True
                        execution_price = order_schema.take_profit
                        triggered_by_type = OrderTriggeredByType.TAKE_PROFIT
                    elif order_schema.stop_loss and current_price >= order_schema.stop_loss:
                        should_execute = True
                        execution_price = order_schema.stop_loss
                        triggered_by_type = OrderTriggeredByType.STOP_LOSS

                if not should_execute:
                    continue

                if order_schema.side == OrderSide.BUY:
                    close_order_side = OrderSide.SELL
                elif order_schema.side == OrderSide.SELL:
                    close_order_side = OrderSide.BUY

                async with session.begin():
                    triggered_order_model = await order_dal.create(
                        exchange=order_schema.exchange,
                        symbol=order_schema.symbol,
                        type_=OrderType.MARKET,
                        side=close_order_side,
                        quantity=order_schema.quantity,
                    )

                    triggered_order_schema = triggered_order_model.to_schema()

                    order_model = await order_dal.get(order_schema.id)
                    if not order_model:
                        self.l.error("failed_to_find_order", order_id=order_schema.id)
                        continue

                    order_model.triggered_by_type = triggered_by_type
                    order_model.triggered_by_order_id = triggered_order_schema.id
                    session.add(order_model)

                    order_schema = order_model.to_schema()

                await self._order_cache.remove_opened_order(order_schema.id)
                await self._order_cache.upsert_opened_order(triggered_order_schema)

                self.l.info(
                    "cond_order_triggered",
                    order_id=str(order_schema.id),
                    triggered_order=str(triggered_order_schema.id),
                    triggered_by_type=triggered_by_type,
                    execution_price=str(execution_price),
                    current_price=str(current_price),
                )

    async def _cache_opened_orders(self):
        opened_orders = await self._order_cache.get_opened_orders()

        self._market_orders = [
            o
            for o in opened_orders
            if all(
                [
                    bool(o),
                    o.type == OrderType.MARKET,
                    o.status == OrderStatus.PENDING,
                ]
            )
        ]

        self._limit_orders = [
            o
            for o in opened_orders
            if all(
                [
                    bool(o),
                    o.type == OrderType.LIMIT,
                    o.status == OrderStatus.PENDING,
                ]
            )
        ]

        self._cond_orders = [
            o
            for o in opened_orders
            if all(
                [
                    bool(o),
                    not o.triggered_by_order_id,
                    not o.triggered_by_type,
                    o.take_profit or o.stop_loss,
                    o.status == OrderStatus.FILLED,
                ]
            )
        ]

    async def _connect_redis(self):
        self._redis = Redis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            decode_responses=True,
        )

    async def _disconnect_redis(self):
        await self._redis.aclose()

    async def startup(self):
        await self._connect_redis()
        self._ob_cache = OrderbookCache(settings.REDIS_HOST, settings.REDIS_PORT)
        self._order_cache = OrderCache(settings.REDIS_HOST, settings.REDIS_PORT)

        self.l.info("order_simulator_started")

    async def shutdown(self):
        await self._ob_cache.close()
        await self._order_cache.close()
        await self._disconnect_redis()

        self.l.info("order_simulator_shutdown")

    async def execute(self):
        while True:
            await self._cache_opened_orders()

            await asyncio.gather(
                self._execute_market_orders(),
                self._execute_limit_orders(),
                self._execute_cond_orders(),
            )

            await asyncio.sleep(0.01)


if __name__ == "__main__":
    app = OrderSimulatorApp()
    app.run()
