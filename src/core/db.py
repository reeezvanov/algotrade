import uuid
import datetime as dt
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy import func
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import DeclarativeBase, mapped_column, sessionmaker, Mapped, relationship

import settings
from src.core.schemas import (
    Exchange,
    CandleSchema,
    OrderSchema,
    OrderType,
    OrderSide,
    OrderStatus,
    OrderTriggeredByType,
    TransactionType,
)

engine = create_async_engine(settings.PG_CONN_STR, echo=False, future=True)

AsyncDBSession = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    autobegin=False,
    class_=AsyncSession,
    expire_on_commit=False,
)  # type: ignore[call-overload]


class BaseModel(DeclarativeBase):
    pass


class CandleModel(BaseModel):
    __tablename__ = "candles"
    __table_args__ = (sa.PrimaryKeyConstraint("exchange", "symbol", "time"),)

    exchange: Mapped[Exchange] = mapped_column(sa.String(length=16))
    symbol: Mapped[str]
    time: Mapped[int] = mapped_column(sa.BigInteger)

    open: Mapped[str]
    high: Mapped[str]
    low: Mapped[str]
    close: Mapped[str]
    volume: Mapped[str]

    @classmethod
    def from_schema(cls, candle_schema: CandleSchema):
        return cls(
            exchange=candle_schema.exchange,
            symbol=candle_schema.symbol,
            time=candle_schema.time,
            open=str(candle_schema.open),
            high=str(candle_schema.high),
            low=str(candle_schema.low),
            close=str(candle_schema.close),
            volume=str(candle_schema.volume),
        )

    def to_schema(self) -> CandleSchema:
        return CandleSchema(
            exchange=self.exchange,
            symbol=self.symbol,
            time=self.time,
            open=Decimal(self.open),
            high=Decimal(self.high),
            low=Decimal(self.low),
            close=Decimal(self.close),
            volume=Decimal(self.volume),
        )


class OrderModel(BaseModel):
    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(
        sa.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    exchange: Mapped[Exchange] = mapped_column(sa.String(length=16))
    symbol: Mapped[str] = mapped_column(sa.String(length=32))
    type: Mapped[OrderType] = mapped_column(sa.String(length=16))
    side: Mapped[OrderSide] = mapped_column(sa.String(length=8))
    status: Mapped[OrderStatus] = mapped_column(sa.String(length=32))
    quantity: Mapped[Decimal] = mapped_column(sa.Numeric(precision=36, scale=21, asdecimal=True))
    quantity_filled: Mapped[Decimal] = mapped_column(
        sa.Numeric(precision=36, scale=21, asdecimal=True), default=Decimal()
    )

    price: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(precision=36, scale=21, asdecimal=True), nullable=True, default=None
    )
    take_profit: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(precision=36, scale=21, asdecimal=True), nullable=True, default=None
    )
    stop_loss: Mapped[Decimal | None] = mapped_column(
        sa.Numeric(precision=36, scale=21, asdecimal=True), nullable=True, default=None
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    triggered_by_type: Mapped[OrderTriggeredByType | None] = mapped_column(
        sa.String(length=2), nullable=True, default=None
    )
    triggered_by_order_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("orders.id", ondelete="SET NULL"), nullable=True, default=None
    )
    triggered_by_order: Mapped["OrderModel | None"] = relationship(
        "OrderModel", remote_side=[id], uselist=False
    )

    def to_schema(self) -> OrderSchema:
        return OrderSchema(
            id=self.id,
            exchange=self.exchange,
            symbol=self.symbol,
            type=self.type,
            side=self.side,
            status=self.status,
            quantity=self.quantity,
            quantity_filled=self.quantity_filled,
            price=self.price,
            take_profit=self.take_profit,
            stop_loss=self.stop_loss,
            created_at=self.created_at,
            updated_at=self.updated_at,
            triggered_by_type=self.triggered_by_type,
            triggered_by_order_id=self.triggered_by_order_id,
        )


class WalletModel(BaseModel):
    __tablename__ = "wallets"
    __table_args__ = (sa.Index("idx_wallet_exchange_asset", "exchange", "asset", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column(
        sa.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    exchange: Mapped[Exchange] = mapped_column(sa.String(length=16))
    asset: Mapped[str] = mapped_column(sa.String(length=16))
    balance: Mapped[Decimal] = mapped_column(
        sa.Numeric(precision=36, scale=21, asdecimal=True), default=Decimal()
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    transactions: Mapped[list["TransactionModel"]] = relationship(
        back_populates="wallet", lazy="selectin"
    )


class TransactionModel(BaseModel):
    __tablename__ = "transactions"

    id: Mapped[uuid.UUID] = mapped_column(
        sa.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    type: Mapped[TransactionType] = mapped_column(sa.String(length=16))
    change: Mapped[Decimal] = mapped_column(sa.Numeric(precision=36, scale=21, asdecimal=True))

    created_at: Mapped[dt.datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=func.now()
    )

    wallet_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("wallets.id", ondelete="RESTRICT"), nullable=False
    )
    wallet: Mapped["WalletModel"] = relationship(back_populates="transactions", lazy="selectin")
