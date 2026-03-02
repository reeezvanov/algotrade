from typing import Mapping

from src.core.restapi import BaseRESTAPI
from src.core.schemas import CandleInterval
from src.exchanges.bybit.schemas import (
    BybitUnifiedAccCategory,
    BybitSymbolTradingStatus,
    BybitGetInstrumentsInfoRESTAPIResponse,
    BybitGetKlineRESTAPIResponse,
)


class BybitPublicRESTAPI(BaseRESTAPI):
    async def get_instruments_info(
        self,
        category: BybitUnifiedAccCategory = BybitUnifiedAccCategory.SPOT,
        status: BybitSymbolTradingStatus = BybitSymbolTradingStatus.TRADING,
        limit: int = 1000,
    ) -> BybitGetInstrumentsInfoRESTAPIResponse:
        params: Mapping[str, str | int] = {"category": category, "status": status, "limit": limit}
        resp = await self._session.get("/v5/market/instruments-info", params=params)
        data = await resp.json()
        return BybitGetInstrumentsInfoRESTAPIResponse.model_validate(data)

    async def get_kline(
        self,
        symbol: str,
        interval: CandleInterval,
        start: int,
        limit: int = 200,
        category: BybitUnifiedAccCategory = BybitUnifiedAccCategory.SPOT,
    ) -> BybitGetKlineRESTAPIResponse:
        params: Mapping[str, str | int] = {
            "category": category,
            "symbol": symbol,
            "interval": interval.to_bybit(),
            "start": start,
            "limit": limit,
        }

        resp = await self._session.get("/v5/market/kline", params=params)
        data = await resp.json()
        return BybitGetKlineRESTAPIResponse.model_validate(data)
