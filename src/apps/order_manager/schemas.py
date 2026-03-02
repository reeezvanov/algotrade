from decimal import Decimal

import pydantic

from src.core.schemas import Exchange, OrderType, OrderSide


class PlaceOrderReqSchema(pydantic.BaseModel):
    exchange: Exchange
    symbol: str
    type: OrderType
    side: OrderSide
    quantity: Decimal
    price: Decimal | None = None
    take_profit: Decimal | None = None
    stop_loss: Decimal | None = None

    @pydantic.model_validator(mode="after")
    def validate_place_order(self):
        if self.type != OrderType.LIMIT:
            return self

        assert self.price, "Field 'price' required for LIMIT orders"

        if self.side == OrderSide.BUY and self.take_profit:
            assert self.take_profit > self.price, (
                "For BUY LIMIT order 'take_profit' should be more than price"
            )

        if self.side == OrderSide.SELL and self.take_profit:
            assert self.take_profit < self.price, (
                "For SELL LIMIT order 'take_profit' should be less than price"
            )

        if self.side == OrderSide.BUY and self.stop_loss:
            assert self.stop_loss < self.price, (
                "For BUY LIMIT order 'stop_loss' should be less than price"
            )

        if self.side == OrderSide.SELL and self.stop_loss:
            assert self.stop_loss > self.price, (
                "For SELL LIMIT order 'stop_loss' should be more than price"
            )

        return self


class ModifyOrderReqSchema(pydantic.BaseModel):
    quantity: Decimal | None = None
    price: Decimal | None = None
    take_profit: Decimal | None = None
    stop_loss: Decimal | None = None
