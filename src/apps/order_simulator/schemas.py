import uuid
import enum
from decimal import Decimal
from typing import Annotated, Literal

import pydantic


class OrderSimulatorEventType(enum.StrEnum):
    ORDER_FILLED = "order_filled"
    ORDER_PARTIALLY_FILLED = "order_partially_filled"
    ORDER_REJECTED = "order_rejected"


class OrderFilledEventArgs(pydantic.BaseModel):
    event_type: Literal[OrderSimulatorEventType.ORDER_FILLED] = OrderSimulatorEventType.ORDER_FILLED

    order_id: uuid.UUID
    base_asset_change: Decimal
    quote_asset_change: Decimal


class OrderRejectedEventArgs(pydantic.BaseModel):
    event_type: Literal[OrderSimulatorEventType.ORDER_REJECTED] = (
        OrderSimulatorEventType.ORDER_REJECTED
    )

    order_id: uuid.UUID


class OrderPartiallyFilledEventArgs(pydantic.BaseModel):
    event_type: Literal[OrderSimulatorEventType.ORDER_PARTIALLY_FILLED] = (
        OrderSimulatorEventType.ORDER_PARTIALLY_FILLED
    )

    order_id: uuid.UUID
    quantity_filled: Decimal
    quantity_left: Decimal
    base_asset_change: Decimal
    quote_asset_change: Decimal


class OrderSimulatorEvent(pydantic.BaseModel):
    action_id: uuid.UUID | None = None
    args: Annotated[
        OrderFilledEventArgs | OrderPartiallyFilledEventArgs | OrderRejectedEventArgs,
        pydantic.Field(discriminator="event_type"),
    ]
