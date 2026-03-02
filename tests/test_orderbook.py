from decimal import Decimal

import pytest

from src.core.schemas import OrderbookSchema, OrderbookLevel


@pytest.mark.parametrize(
    "shrink_to,expected_lvls_count,expected_exception",
    [
        [OrderbookSchema.MIN_LEVELS, OrderbookSchema.MIN_LEVELS, False],
        [OrderbookSchema.MIN_LEVELS + 3, OrderbookSchema.MIN_LEVELS + 3, False],
        [OrderbookSchema.MIN_LEVELS - 3, None, True],
    ],
)
async def test_shrink(
    shrink_to: int,
    expected_lvls_count: int | None,
    expected_exception: bool,
    default_orderbook: OrderbookSchema,
):
    if expected_exception:
        with pytest.raises(AssertionError):
            default_orderbook.shrink(shrink_to)
    else:
        default_orderbook.shrink(shrink_to)
        assert len(default_orderbook.asks) == expected_lvls_count
        assert len(default_orderbook.bids) == expected_lvls_count


class TestApplyDelta:
    @pytest.mark.parametrize(
        "updated_at_offset,should_apply",
        [
            [-1000, False],
            [0, False],
            [1000, True],
        ],
    )
    async def test_timestamp_validation(
        self,
        updated_at_offset: int,
        should_apply: bool,
        default_orderbook: OrderbookSchema,
    ):
        initial_updated_at = default_orderbook.updated_at
        initial_last_update_id = default_orderbook.last_update_id
        new_updated_at = initial_updated_at + updated_at_offset
        new_last_update_id = initial_last_update_id + 1000

        asks = [OrderbookLevel(p=Decimal("60000"), q=Decimal("1.5"))]

        default_orderbook.apply_delta(
            updated_at=new_updated_at,
            last_update_id=new_last_update_id,
            asks=asks,
        )

        if should_apply:
            assert default_orderbook.updated_at == new_updated_at
            assert default_orderbook.last_update_id == new_last_update_id
            assert Decimal("60000") in default_orderbook.asks
        else:
            assert default_orderbook.updated_at == initial_updated_at
            assert default_orderbook.last_update_id == initial_last_update_id
            assert Decimal("60000") not in default_orderbook.asks

    @pytest.mark.parametrize(
        "last_update_id_offset,should_apply",
        [
            [-100, False],
            [0, True],
            [100, True],
        ],
    )
    async def test_sequence_id_validation(
        self,
        last_update_id_offset: int,
        should_apply: bool,
        default_orderbook: OrderbookSchema,
    ):
        initial_updated_at = default_orderbook.updated_at
        initial_last_update_id = default_orderbook.last_update_id
        new_updated_at = initial_updated_at + 1000
        new_last_update_id = initial_last_update_id + last_update_id_offset

        bids = [OrderbookLevel(p=Decimal("40000"), q=Decimal("2.0"))]

        default_orderbook.apply_delta(
            updated_at=new_updated_at,
            last_update_id=new_last_update_id,
            bids=bids,
        )

        if should_apply:
            assert default_orderbook.updated_at == new_updated_at
            assert default_orderbook.last_update_id == new_last_update_id
            assert Decimal("40000") in default_orderbook.bids
        else:
            assert default_orderbook.updated_at == initial_updated_at
            assert default_orderbook.last_update_id == initial_last_update_id
            assert Decimal("40000") not in default_orderbook.bids

    @pytest.mark.parametrize(
        "side,operation,price,quantity,should_exist_after",
        [
            ["asks", "insert", Decimal("200000"), Decimal("1.5"), True],
            ["bids", "insert", Decimal("40000"), Decimal("2.0"), True],
            ["asks", "update", Decimal("101000"), Decimal("999"), True],
            ["bids", "update", Decimal("99000"), Decimal("888"), True],
            ["asks", "delete", Decimal("101000"), Decimal("0"), False],
            ["bids", "delete", Decimal("99000"), Decimal("0"), False],
            ["asks", "delete_nonexistent", Decimal("999999"), Decimal("0"), False],
            ["bids", "delete_nonexistent", Decimal("999999"), Decimal("0"), False],
        ],
    )
    async def test_level_operations(
        self,
        side: str,
        operation: str,
        price: Decimal,
        quantity: Decimal,
        should_exist_after: bool,
        default_orderbook: OrderbookSchema,
    ):
        initial_updated_at = default_orderbook.updated_at
        initial_last_update_id = default_orderbook.last_update_id

        level = OrderbookLevel(p=price, q=quantity)
        kwargs = {
            "updated_at": initial_updated_at + 1000,
            "last_update_id": initial_last_update_id + 100,
            side: [level],
        }

        default_orderbook.apply_delta(**kwargs)  # type: ignore[arg-type]

        target = default_orderbook.asks if side == "asks" else default_orderbook.bids

        if should_exist_after:
            assert price in target
            if operation == "update":
                assert target[price] == quantity
        else:
            assert price not in target

    @pytest.mark.parametrize(
        "price,quantity,expected_exception,error_message",
        [
            [Decimal("0"), Decimal("1"), True, "Price should be non-zero positive number"],
            [Decimal("-100"), Decimal("1"), True, "Price should be non-zero positive number"],
            [Decimal("100"), Decimal("-1"), True, "Quantity should be positive number or zero"],
            [100, Decimal("1"), True, "Wrong price type"],
            [Decimal("100"), 1, True, "Wrong quantity type"],
            [Decimal("100"), Decimal("1"), False, None],
        ],
    )
    async def test_validation_errors(
        self,
        price,
        quantity,
        expected_exception: bool,
        error_message: str | None,
        default_orderbook: OrderbookSchema,
    ):
        initial_updated_at = default_orderbook.updated_at
        initial_last_update_id = default_orderbook.last_update_id

        level = OrderbookLevel(p=price, q=quantity)

        if expected_exception:
            with pytest.raises(AssertionError, match=error_message):
                default_orderbook.apply_delta(
                    updated_at=initial_updated_at + 1000,
                    last_update_id=initial_last_update_id + 100,
                    asks=[level],
                )
        else:
            default_orderbook.apply_delta(
                updated_at=initial_updated_at + 1000,
                last_update_id=initial_last_update_id + 100,
                asks=[level],
            )
            assert price in default_orderbook.asks
            assert default_orderbook.asks[price] == quantity

    @pytest.mark.parametrize(
        "asks,bids,should_update_metadata",
        [
            [[], [], True],
            [[OrderbookLevel(p=Decimal("60000"), q=Decimal("1.5"))], [], True],
            [[], [OrderbookLevel(p=Decimal("55000"), q=Decimal("2.0"))], True],
        ],
    )
    async def test_edge_cases(
        self,
        asks: list[OrderbookLevel],
        bids: list[OrderbookLevel],
        should_update_metadata: bool,
        default_orderbook: OrderbookSchema,
    ):
        initial_updated_at = default_orderbook.updated_at
        initial_last_update_id = default_orderbook.last_update_id
        new_updated_at = initial_updated_at + 1000
        new_last_update_id = initial_last_update_id + 100

        default_orderbook.apply_delta(
            updated_at=new_updated_at,
            last_update_id=new_last_update_id,
            asks=asks,
            bids=bids,
        )

        if should_update_metadata:
            assert default_orderbook.updated_at == new_updated_at
            assert default_orderbook.last_update_id == new_last_update_id

        for level in asks:
            if level.q > 0:
                assert level.p in default_orderbook.asks

        for level in bids:
            if level.q > 0:
                assert level.p in default_orderbook.bids

    async def test_first_update_on_empty_orderbook(
        self,
        empty_orderbook: OrderbookSchema,
    ):
        assert empty_orderbook.updated_at == -1
        assert empty_orderbook.last_update_id == -1

        asks = [OrderbookLevel(p=Decimal("60000"), q=Decimal("1.5"))]
        bids = [OrderbookLevel(p=Decimal("55000"), q=Decimal("2.0"))]

        empty_orderbook.apply_delta(
            updated_at=1000,
            last_update_id=1,
            asks=asks,
            bids=bids,
        )

        assert empty_orderbook.updated_at == 1000
        assert empty_orderbook.last_update_id == 1
        assert Decimal("60000") in empty_orderbook.asks
        assert Decimal("55000") in empty_orderbook.bids
