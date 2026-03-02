import enum

import pydantic


class BinanceSymbolStatus(enum.StrEnum):
    PRE_TRADING = "PRE_TRADING"
    TRADING = "TRADING"
    POST_TRADING = "POST_TRADING"
    END_OF_DAY = "END_OF_DAY"
    HALT = "HALT"
    AUCTION_MATCH = "AUCTION_MATCH"
    BREAK = "BREAK"


class BinanceInstrumentInfoData(pydantic.BaseModel):
    symbol: str
    baseAsset: str
    quoteAsset: str
    status: BinanceSymbolStatus


class BinanceExchangeInfoRESTAPIResponse(pydantic.BaseModel):
    timezone: str
    serverTime: int
    symbols: list[BinanceInstrumentInfoData]
