import uuid

import structlog

from src.core.restapi import BaseRESTAPI
from src.core.schemas import OrderSchema
from src.apps.order_manager.schemas import PlaceOrderReqSchema, ModifyOrderReqSchema


class OrderManagerClient(BaseRESTAPI):
    def __init__(self, host: str):
        super().__init__(host)
        self.l = structlog.get_logger("order_manager_client")

    async def place_test_order(self, body: PlaceOrderReqSchema) -> OrderSchema:
        resp = await self._session.post(
            "/test/orders",
            json=body.model_dump(mode="json"),
        )
        data = await resp.json()
        self.l.info("test_order_placed", status_code=resp.status)
        return OrderSchema.model_validate(data)

    async def modify_test_order(
        self, order_id: uuid.UUID, body: ModifyOrderReqSchema
    ) -> OrderSchema:
        resp = await self._session.patch(
            f"/test/orders/{order_id}/modify",
            json=body.model_dump(mode="json"),
        )
        data = await resp.json()
        self.l.info("test_order_modified", order_id=str(order_id), status_code=resp.status)
        return OrderSchema.model_validate(data)

    async def cancel_test_order(self, order_id: uuid.UUID) -> OrderSchema:
        resp = await self._session.patch(f"/test/orders/{order_id}/cancel")
        data = await resp.json()
        self.l.info("test_order_cancelled", order_id=str(order_id), status_code=resp.status)
        return OrderSchema.model_validate(data)

    async def get_test_order(self, order_id: uuid.UUID) -> OrderSchema:
        resp = await self._session.get(f"/test/orders/{order_id}")
        data = await resp.json()
        self.l.info("test_order_retrieved", order_id=str(order_id), status_code=resp.status)
        return OrderSchema.model_validate(data)
