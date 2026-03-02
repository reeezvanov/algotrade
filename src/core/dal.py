import uuid
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from src.core.db import AsyncSession, CandleModel, OrderModel, WalletModel, TransactionModel
from src.core.schemas import (
    Exchange,
    CandleSchema,
    OrderType,
    OrderSide,
    OrderStatus,
    OrderTriggeredByType,
    TransactionType,
)


CANDLE_EXCLUDE = {"avg_price", "quote_asset_volume", "change", "amplitude", "is_bull"}


class BaseDAL:
    def __init__(self, session: AsyncSession):
        self._session = session


class CandleDAL(BaseDAL):
    async def exists(self, exchange: Exchange, symbol: str, time: int) -> bool:
        exists = await self._session.get(CandleModel, (exchange, symbol, time))
        return bool(exists)

    async def safe_insert(self, candle: CandleSchema) -> int:
        stmt = (
            insert(CandleModel)
            .values(**candle.model_dump(exclude=CANDLE_EXCLUDE))
            .on_conflict_do_nothing(
                index_elements=(CandleModel.exchange, CandleModel.symbol, CandleModel.time)
            )
        )

        result = await self._session.execute(stmt)
        return result.rowcount  # type: ignore[attr-defined]

    async def get_last_periods(
        self, exchange: Exchange, symbol: str, since: int, curr_period: int
    ) -> set[int]:
        stmt = (
            sa.select(CandleModel.time)
            .where(
                CandleModel.exchange == exchange,
                CandleModel.symbol == symbol,
                CandleModel.time >= since,
                CandleModel.time < curr_period,
            )
            .order_by(CandleModel.time.asc())
        )

        result = await self._session.execute(stmt)
        return {time for time in result.scalars()}


class OrderDAL(BaseDAL):
    async def get(self, order_id: uuid.UUID) -> OrderModel | None:
        return await self._session.get(OrderModel, order_id)

    async def create(
        self,
        exchange: Exchange,
        symbol: str,
        type_: OrderType,
        side: OrderSide,
        quantity: Decimal,
        price: Decimal | None = None,
        take_profit: Decimal | None = None,
        stop_loss: Decimal | None = None,
        triggered_by_type: OrderTriggeredByType | None = None,
        triggered_by_order_id: uuid.UUID | None = None,
    ) -> OrderModel:
        order = OrderModel(
            exchange=exchange,
            symbol=symbol,
            type=type_,
            side=side,
            status=OrderStatus.PENDING,
            quantity=quantity,
            price=price,
            take_profit=take_profit,
            stop_loss=stop_loss,
            triggered_by_type=triggered_by_type,
            triggered_by_order_id=triggered_by_order_id,
        )

        self._session.add(order)
        await self._session.flush()
        await self._session.refresh(order)

        return order

    async def modify(
        self,
        order_id: uuid.UUID,
        quantity: Decimal | None = None,
        price: Decimal | None = None,
        take_profit: Decimal | None = None,
        stop_loss: Decimal | None = None,
    ) -> OrderModel | None:
        values = {}
        if quantity is not None:
            values["quantity"] = quantity
        if price is not None:
            values["price"] = price
        if take_profit is not None:
            values["take_profit"] = take_profit
        if stop_loss is not None:
            values["stop_loss"] = stop_loss

        if not values:
            return await self.get(order_id)

        stmt = (
            sa.update(OrderModel)
            .where(OrderModel.id == order_id)
            .values(**values)
            .returning(OrderModel)
        )

        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_opened_orders(self) -> list[OrderModel]:
        stmt = sa.select(OrderModel).where(
            sa.or_(
                OrderModel.status == OrderStatus.PENDING,
                sa.and_(
                    OrderModel.status == OrderStatus.FILLED,
                    OrderModel.triggered_by_order_id.is_(None),
                    OrderModel.triggered_by_type.is_(None),
                    sa.or_(
                        OrderModel.take_profit.isnot(None),
                        OrderModel.stop_loss.isnot(None),
                    ),
                ),
            )
        )

        result = await self._session.execute(stmt)
        return list(result.scalars().all())


class WalletDAL(BaseDAL):
    async def get_wallet(self, exchange: Exchange, asset: str) -> WalletModel:
        select_wallet_stmt = sa.select(WalletModel).where(
            WalletModel.exchange == exchange,
            WalletModel.asset == asset,
        )

        result = await self._session.execute(select_wallet_stmt)
        wallet_model = result.scalar_one_or_none()

        if not wallet_model:
            wallet_model = WalletModel(exchange=exchange, asset=asset, balance=Decimal())
            self._session.add(wallet_model)
            await self._session.flush()

        return wallet_model

    async def add_tx(self, wallet_model: WalletModel, tx_type: TransactionType, change: Decimal):
        tx = TransactionModel(wallet_id=wallet_model.id, type=tx_type, change=change)
        self._session.add(tx)
        wallet_model.balance += change
        self._session.add(wallet_model)

    async def trade(self, exchange: Exchange, asset: str, change: Decimal):
        assert change != Decimal(), "Trade change can't be zero"
        wallet_model = await self.get_wallet(exchange, asset)
        await self.add_tx(wallet_model, TransactionType.TRADE, change)

    async def deposit(self, exchange: Exchange, asset: str, change: Decimal):
        assert change != Decimal(), "Deposit change can't be zero"
        change = abs(change)
        wallet_model = await self.get_wallet(exchange, asset)
        await self.add_tx(wallet_model, TransactionType.DEPOSIT, change)

    async def withdraw(self, exchange: Exchange, asset: str, change: Decimal):
        assert change != Decimal(), "Withdraw change can't be zero"
        if change > Decimal():
            change *= Decimal("-1")

        wallet_model = await self.get_wallet(exchange, asset)
        await self.add_tx(wallet_model, TransactionType.WITHDRAW, change)

    async def fee(self, exchange: Exchange, asset: str, change: Decimal):
        assert change != Decimal(), "Fee change can't be zero"
        if change > Decimal():
            change *= Decimal("-1")
        wallet_model = await self.get_wallet(exchange, asset)
        await self.add_tx(wallet_model, TransactionType.FEE, change)
