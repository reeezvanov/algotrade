import sys
import time
import json
import logging
from decimal import Decimal, ROUND_HALF_UP

import pydantic
import structlog


def get_time_ms() -> int:
    return int(time.time() * 1000)


def pct_change(
    a: Decimal, b: Decimal, round_value: Decimal = Decimal("1e-2"), round_type: str = ROUND_HALF_UP
) -> Decimal:
    return ((b - a) / a * Decimal("100")).quantize(round_value, rounding=round_type)


def decimal_prec(d: Decimal) -> int:
    t = d.as_tuple()
    return t.exponent if t.exponent < 0 else 0  # type: ignore[return-value, operator]


def setup_logging():
    logging.root.handlers.clear()
    for logger_name in logging.root.manager.loggerDict:
        logging.getLogger(logger_name).setLevel(logging.WARNING)
        logging.getLogger(logger_name).handlers.clear()
        logging.getLogger(logger_name).propagate = True

    shared_processors = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.format_exc_info,
        structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
    ]

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,  # type: ignore[arg-type]
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.JSONRenderer(),
        ],
    )

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(logging.DEBUG)
    stream_handler.setFormatter(formatter)

    logging.basicConfig(handlers=[stream_handler], level=logging.DEBUG)

    structlog.configure(
        processors=shared_processors,  # type: ignore[arg-type]
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def load_test_params(
    name: str, test_params_cls: type[pydantic.BaseModel]
) -> list[pydantic.BaseModel]:
    path = f"/Users/rezvanov/Desktop/phantomtrade/static/tests/{name}.json"
    with open(path) as file:
        data = json.load(file)
    return [test_params_cls.model_validate(x) for x in data]
