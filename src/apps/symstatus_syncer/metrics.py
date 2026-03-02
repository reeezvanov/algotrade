from prometheus_client import Gauge

trading_symbols_count = Gauge(
    "Trading symbols count", "trading_symbols_count", ["exchange", "exchange_category"]
)
