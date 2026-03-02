from src.core.schemas import Exchange
from src.core.base_app import BaseSupervisorApp

from src.apps.orderbook_watcher.workers import (
    BybitOrderbookWatcherWorker,
    OKXOrderbookWatcherWorker,
    MEXCOrderbookWatcherWorker,
)


class OrderbookWatcherSupervisorApp(BaseSupervisorApp):
    def get_name(self):
        return "orderbook_watcher_supervisor"

    def get_title(self):
        return "Orderbook watcher supervisor"

    def get_worker_map(self):
        return {
            Exchange.BYBIT: BybitOrderbookWatcherWorker,
            Exchange.OKX: OKXOrderbookWatcherWorker,
            Exchange.MEXC: MEXCOrderbookWatcherWorker,
        }


if __name__ == "__main__":
    app = OrderbookWatcherSupervisorApp()
    app.run()
