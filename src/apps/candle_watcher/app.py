from src.core.schemas import Exchange
from src.core.base_app import BaseSupervisorApp

from src.apps.candle_watcher.workers import (
    BybitCandleWatcherWorker,
    OKXCandleWatcherWorker,
    MEXCCandleWatcherWorker,
)


class CandleWatcherSupervisorApp(BaseSupervisorApp):
    def get_name(self):
        return "candle_watcher_supervisor"

    def get_title(self):
        return "Candle watcher supervisor"

    def get_worker_map(self):
        return {
            Exchange.BYBIT: BybitCandleWatcherWorker,
            Exchange.OKX: OKXCandleWatcherWorker,
            Exchange.MEXC: MEXCCandleWatcherWorker,
        }


if __name__ == "__main__":
    app = CandleWatcherSupervisorApp()
    app.run()
