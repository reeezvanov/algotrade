from src.core.base_app import BaseApp
from src.core.schemas import Exchange
from src.scripts.sync_candle_history import sync_candle_history


class SyncCandleHistoryApp(BaseApp):
    def get_name(self):
        return "sync_candle_history"

    def get_title(self):
        return "Sync candle history"

    def add_args(self, parser):
        parser.add_argument("-e", "--exchange", type=Exchange, help="Exchange name")
        parser.add_argument("-d", "--days", type=int, help="How many days should be synchronized")

    async def startup(self): ...

    async def shutdown(self): ...

    async def execute(self):
        await sync_candle_history(self.args.exchange, self.args.days)


if __name__ == "__main__":
    app = SyncCandleHistoryApp()
    app.run()
