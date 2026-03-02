import uuid

import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import APIRouter, Depends, HTTPException, Request

from src.core.dal import OrderDAL
from src.core.schemas import OrderStatus, OrderSchema
from src.apps.order_manager.deps import get_db_session
from src.apps.order_manager.schemas import (
    PlaceOrderReqSchema,
    ModifyOrderReqSchema,
)


log = structlog.get_logger("order_manage_api")

real_order_router = APIRouter(prefix="/real/orders", tags=["real"])
test_order_router = APIRouter(prefix="/test/orders", tags=["test"])


@test_order_router.post("", status_code=201)
async def place_test_order(
    request: Request,
    body: PlaceOrderReqSchema,
    session: AsyncSession = Depends(get_db_session),
) -> OrderSchema:
    order_dal = OrderDAL(session)

    async with session.begin():
        order_model = await order_dal.create(
            exchange=body.exchange,
            symbol=body.symbol,
            type_=body.type,
            side=body.side,
            quantity=body.quantity,
            price=body.price,
            take_profit=body.take_profit,
            stop_loss=body.stop_loss,
        )

    order_schema = order_model.to_schema()
    await request.app.state.order_cache.upsert_opened_order(order_schema)
    log.info("test_order_placed", order_id=str(order_model.id))
    return order_schema


@test_order_router.patch("/{order_id}/modify")
async def modify_test_order(
    request: Request,
    order_id: uuid.UUID,
    body: ModifyOrderReqSchema,
    session: AsyncSession = Depends(get_db_session),
) -> OrderSchema:
    order_dal = OrderDAL(session)

    async with session.begin():
        order_model = await order_dal.get(order_id)

        if not order_model:
            raise HTTPException(
                status_code=404,
                detail={
                    "reason": "test_order_not_found",
                    "order_id": str(order_id),
                },
            )

        if order_model.status != OrderStatus.PENDING:
            raise HTTPException(
                status_code=409,
                detail={
                    "reason": "test_order_already_finished",
                    "order_id": str(order_id),
                    "status": order_model.status,
                },
            )

        order_model = await order_dal.modify(
            order_id=order_id,
            quantity=body.quantity,
            price=body.price,
            take_profit=body.take_profit,
            stop_loss=body.stop_loss,
        )

    if not order_model:
        raise HTTPException(
            status_code=404,
            detail={"reason": "test_order_not_found", "order_id": str(order_id)},
        )

    order_schema = order_model.to_schema()
    await request.app.state.order_cache.upsert_opened_order(order_schema)
    log.info("test_order_modified", order_id=str(order_id))
    return order_schema


@test_order_router.patch("/{order_id}/cancel")
async def cancel_test_order(
    request: Request,
    order_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
) -> OrderSchema:
    order_dal = OrderDAL(session)

    async with session.begin():
        order_model = await order_dal.get(order_id)

        if not order_model:
            raise HTTPException(
                status_code=404,
                detail={
                    "reason": "test_order_not_found",
                    "order_id": str(order_id),
                },
            )

        if order_model.status != OrderStatus.PENDING:
            raise HTTPException(
                status_code=400,
                detail={
                    "reason": "test_order_already_filled",
                    "order_id": str(order_id),
                    "status": order_model.status,
                },
            )

        order_model.status = OrderStatus.CANCELLED

        await request.app.state.order_cache.remove_opened_order(order_id)
        order_schema = order_model.to_schema()

    log.info("test_order_cancelled", order_id=str(order_id))
    return order_schema


@test_order_router.get("/{order_id}")
async def get_test_order(
    order_id: uuid.UUID,
    session: AsyncSession = Depends(get_db_session),
) -> OrderSchema:
    order_dal = OrderDAL(session)

    async with session.begin():
        order_model = await order_dal.get(order_id)

    if not order_model:
        raise HTTPException(
            status_code=404,
            detail={
                "reason": "test_order_not_found",
                "order_id": str(order_id),
            },
        )

    order_schema = order_model.to_schema()
    log.info("test_order_retrieved", order_id=str(order_id))
    return order_schema
