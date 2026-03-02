import enum
from decimal import Decimal
from typing import NamedTuple, Literal

import pydantic

from src.core.schemas import Exchange, CandleSchema, OrderbookLevel


class BybitUnifiedAccCategory(enum.StrEnum):
    SPOT = "spot"
    LINEAR = "linear"
    INVERSE = "inverse"
    OPTION = "option"


class BybitSymbolTradingStatus(enum.StrEnum):
    PRE_LAUNCH = "PreLaunch"
    TRADING = "Trading"
    DELIVIRING = "Delivering"
    CLOSED = "Closed"


class BybitLinearContractType(enum.StrEnum):
    INV_PERP = "InversePerpetual"
    LIN_PERP = "LinearPerpetual"
    INV_FUT = "InverseFutures"
    LIN_FUT = "LinearFutures"


class BybitRESTAPIResponse(pydantic.BaseModel):
    retCode: int
    retMsg: str
    time: int


class BybitInstrumentInfoData(pydantic.BaseModel):
    symbol: str
    baseCoin: str
    quoteCoin: str
    status: BybitSymbolTradingStatus
    contractType: BybitLinearContractType | None = None


class BybitGetInstrumentsInfoResult(pydantic.BaseModel):
    category: BybitUnifiedAccCategory
    list: list[BybitInstrumentInfoData]
    nextPageCursor: str = ""


class BybitGetInstrumentsInfoRESTAPIResponse(BybitRESTAPIResponse):
    result: BybitGetInstrumentsInfoResult


class BybitKlineTuple(NamedTuple):
    startTime: int
    openPrice: Decimal
    highPrice: Decimal
    lowPrice: Decimal
    closePrice: Decimal
    volume: Decimal
    turnover: Decimal

    def to_candle(self, symbol: str):
        return CandleSchema(
            exchange=Exchange.BYBIT,
            symbol=symbol,
            time=int(self.startTime),
            open=self.openPrice,
            high=self.highPrice,
            low=self.lowPrice,
            close=self.closePrice,
            volume=self.volume,
        )


class BybitGetKlineResult(pydantic.BaseModel):
    symbol: str
    category: BybitUnifiedAccCategory
    list: list[BybitKlineTuple]


class BybitGetKlineRESTAPIResponse(BybitRESTAPIResponse):
    result: BybitGetKlineResult


# Websocket
class BybitWSReq(pydantic.BaseModel):
    op: Literal["subscribe"]
    args: dict | list | None


class BybitMessageType(enum.StrEnum):
    SNAPSHOT = "snapshot"
    DELTA = "delta"


class BybitKlineEventData(pydantic.BaseModel):
    start: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    timestamp: int
    confirm: bool

    def to_candle(self, symbol: str) -> CandleSchema:
        return CandleSchema(
            exchange=Exchange.BYBIT,
            symbol=symbol,
            time=self.start,
            open=self.open,
            high=self.high,
            low=self.low,
            close=self.close,
            volume=self.volume,
        )


class BybitOrderbookEventData(pydantic.BaseModel):
    s: str
    u: int
    a: list[OrderbookLevel]
    b: list[OrderbookLevel]


class BybitWebsocketMessage(pydantic.BaseModel):
    topic: str
    ts: int
    type: BybitMessageType

    @property
    def symbol(self):
        return self.topic.split(".")[-1]


class BybitOrderbookMessage(BybitWebsocketMessage):
    data: BybitOrderbookEventData


class BybitKlineMessage(BybitWebsocketMessage):
    data: list[BybitKlineEventData]
