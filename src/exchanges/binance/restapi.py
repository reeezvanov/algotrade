from typing import Literal

from src.core.restapi import BaseRESTAPI
from src.exchanges.binance.schemas import BinanceExchangeInfoRESTAPIResponse, BinanceSymbolStatus


class BinancePublicRESTAPI(BaseRESTAPI):
    async def exchangeInfo(
        self,
        symbolStatus: BinanceSymbolStatus | None = BinanceSymbolStatus.TRADING,
        showPermissionSets: Literal["true", "false"] = "false",
    ) -> BinanceExchangeInfoRESTAPIResponse:
        params: dict[str, str | bool] = {
            "showPermissionSets": showPermissionSets,
        }

        if symbolStatus:
            params["symbolStatus"] = symbolStatus

        resp = await self._session.get("/api/v3/exchangeInfo", params=params)
        data = await resp.json()
        return BinanceExchangeInfoRESTAPIResponse.model_validate(data)
