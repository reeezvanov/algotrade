import uuid
import enum
import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal, NamedTuple, ClassVar

import pydantic
from pydantic import field_serializer, field_validator
from sortedcontainers import SortedDict  # type: ignore[import-untyped]

from src.core.utils import pct_change, get_time_ms


class ExchangeCategory(enum.StrEnum):
    SPOT = "spot"
    FUT_PERP = "fut_perp"
    FUT_EXP = "fut_exp"
    OPTION = "option"


class Exchange(enum.StrEnum):
    BINANCE = "binance"
    BYBIT = "bybit"
    OKX = "okx"
    MEXC = "mexc"


class TransactionType(enum.StrEnum):
    DEPOSIT = "deposit"
    WITHDRAW = "withdraw"
    TRADE = "trade"
    FEE = "fee"


class OrderTriggeredByType(enum.StrEnum):
    TAKE_PROFIT = "tp"
    STOP_LOSS = "sl"


class OrderType(enum.StrEnum):
    MARKET = "market"
    LIMIT = "limit"


class OrderSide(enum.StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderStatus(enum.StrEnum):
    PENDING = "pending"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class OrderSchema(pydantic.BaseModel):
    id: uuid.UUID
    exchange: Exchange
    symbol: str
    type: OrderType
    side: OrderSide
    status: OrderStatus
    quantity: Decimal
    quantity_filled: Decimal
    price: Decimal | None
    take_profit: Decimal | None
    stop_loss: Decimal | None
    created_at: dt.datetime
    updated_at: dt.datetime
    triggered_by_type: OrderTriggeredByType | None
    triggered_by_order_id: uuid.UUID | None


class CandleInterval(enum.StrEnum):
    FIVE_MIN = "5m"
    FIFTEEN_MIN = "15m"

    def get_ms(self) -> int:
        if self == CandleInterval.FIVE_MIN:
            return 300_000
        elif self == CandleInterval.FIFTEEN_MIN:
            return 900_000
        else:
            raise NotImplementedError

    def to_bybit(self) -> str:
        if self == CandleInterval.FIVE_MIN:
            return "5"
        elif self == CandleInterval.FIFTEEN_MIN:
            return "15"
        else:
            raise NotImplementedError


class CandleSchema(pydantic.BaseModel):
    INTERVAL: ClassVar[CandleInterval] = CandleInterval.FIFTEEN_MIN

    exchange: Exchange
    symbol: str
    time: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal

    @field_serializer("open", "high", "low", "close", "volume")
    def serialize_decimals(self, value: Decimal) -> str:
        return str(value)

    def __hash__(self):
        return hash(self.time)

    @classmethod
    def curr_period(cls) -> int:
        now = get_time_ms()
        extra = now % cls.INTERVAL.get_ms()
        return now - extra

    @classmethod
    def from_bybit_tuple(
        cls, symbol: str, data: tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal, Decimal]
    ):
        return cls(
            exchange=Exchange.BYBIT,
            symbol=symbol,
            time=int(data[0]),
            open=data[1],
            high=data[2],
            low=data[3],
            close=data[4],
            volume=data[5],
        )

    @property
    def avg_price(self) -> Decimal:
        return ((self.open + self.close) / Decimal("2")).normalize()

    @property
    def quote_asset_volume(self) -> Decimal:
        return (self.avg_price * self.volume).quantize(Decimal("1e-2"), ROUND_HALF_UP)

    @property
    def change(self) -> Decimal:
        return pct_change(self.open, self.close)

    @property
    def amplitude(self) -> Decimal:
        return pct_change(self.low, self.high)

    @property
    def is_bull(self) -> bool:
        return self.close > self.open

    @pydantic.model_validator(mode="after")
    def validate_candle(self):
        assert self.open >= self.low and self.open <= self.high, (
            "Open price outside of high/low price range"
        )
        assert self.close >= self.low and self.close <= self.high, (
            "Close price outside of high/low price range"
        )
        assert self.high >= self.low, "Invalid high/low price logic"

        assert self.open > Decimal(), "Open price less than zero"
        assert self.close > Decimal(), "Close price less than zero"
        assert self.high > Decimal(), "High price less than zero"
        assert self.low > Decimal(), "Low price less than zero"
        assert self.volume >= Decimal(), "Volume value less than zero"

        return self


class OrderbookLevel(NamedTuple):
    p: Decimal
    q: Decimal


class OrderbookSchema(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(arbitrary_types_allowed=True)

    MIN_LEVELS: ClassVar[int] = 20

    exchange: Exchange
    symbol: str
    asks: SortedDict[Decimal, Decimal] = SortedDict()
    bids: SortedDict[Decimal, Decimal] = SortedDict()
    updated_at: int = -1
    last_update_id: int = -1

    @field_serializer("asks", "bids")
    def serialize_sorted_dict(self, value: SortedDict[Decimal, Decimal]) -> dict[Decimal, Decimal]:
        return dict(value)

    @field_validator("asks", "bids", mode="before")
    @classmethod
    def validate_sorted_dict(cls, value):
        if isinstance(value, SortedDict):
            return value
        if isinstance(value, dict):
            return SortedDict({Decimal(k): Decimal(v) for k, v in value.items()})
        return SortedDict()

    @property
    def best_ask(self) -> OrderbookLevel | None:
        if not len(self.asks):
            return None
        p, q = self.asks.peekitem(0)
        return OrderbookLevel(p=p, q=q)

    @property
    def best_bid(self) -> OrderbookLevel | None:
        if not len(self.bids):
            return None
        p, q = self.bids.peekitem(-1)
        return OrderbookLevel(p=p, q=q)

    @property
    def mid_price(self) -> Decimal | None:
        a = self.best_ask
        b = self.best_bid

        if not a or not b:
            return None

        result = (b.p + a.p) / Decimal("2")
        return result.quantize(Decimal("1e-21"), ROUND_HALF_UP).normalize()

    @property
    def spread(self) -> Decimal | None:
        a = self.best_ask
        b = self.best_bid
        mp = self.mid_price

        if not a or not b:
            return None

        if not mp:
            return None

        result = (a.p - b.p) / mp
        return result.quantize(Decimal("1e-9"), ROUND_HALF_UP).normalize()

    @property
    def imbalance(self) -> Decimal | None:
        if len(self.asks) < self.MIN_LEVELS or len(self.bids) < self.MIN_LEVELS:
            return None

        asks_sum = Decimal(sum(self.asks.values()[: self.MIN_LEVELS]))
        bids_sum = Decimal(sum(self.bids.values()[-self.MIN_LEVELS :]))
        result = (bids_sum - asks_sum) / (bids_sum + asks_sum)
        return result.quantize(Decimal("1e-6"), ROUND_HALF_UP).normalize()

    def shrink(self, to: int):
        assert to >= self.MIN_LEVELS, f"Cannot shrink to {to} levels, minimum is {self.MIN_LEVELS}"

        if len(self.asks) > to:
            ask_items = list(self.asks.items())[:to]
            self.asks.clear()
            self.asks.update(ask_items)

        if len(self.bids) > to:
            bid_items = list(self.bids.items())[-to:]
            self.bids.clear()
            self.bids.update(bid_items)

    def _apply_updates(self, source: list[OrderbookLevel], target_name: Literal["asks", "bids"]):
        target: SortedDict[Decimal, Decimal] = getattr(self, target_name)

        for item in source:
            assert isinstance(item.p, Decimal), "Wrong price type"
            assert isinstance(item.q, Decimal), "Wrong quantity type"
            assert item.p > Decimal("0"), "Price should be non-zero positive number"
            assert item.q >= Decimal("0"), "Quantity should be positive number or zero"

            if not item.q:
                if item.p in target:
                    del target[item.p]
                continue

            target[item.p] = item.q

    def apply_delta(
        self,
        updated_at: int,
        last_update_id: int,
        asks: list[OrderbookLevel] = [],
        bids: list[OrderbookLevel] = [],
    ):
        if updated_at <= self.updated_at:
            return

        if self.last_update_id > last_update_id:
            return

        if asks:
            self._apply_updates(asks, "asks")

        if bids:
            self._apply_updates(bids, "bids")

        self.updated_at = updated_at
        self.last_update_id = last_update_id

    def reset(self):
        self.asks.clear()
        self.bids.clear()
        self.last_update_id = -1
        self.updated_at = -1
