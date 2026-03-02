from taskiq import TaskiqScheduler
from taskiq_redis import ListQueueBroker
from taskiq.schedule_sources import LabelScheduleSource

from environs import env

from src.core.utils import setup_logging
from src.core.schemas import Exchange

setup_logging()
env.read_env()

# redis
REDIS_HOST = env.str("REDIS_HOST")
REDIS_PORT = env.int("REDIS_PORT")

# postgresql
PG_USER = env.str("PG_USER")
PG_PASS = env.str("PG_PASS")
PG_HOST = env.str("PG_HOST")
PG_PORT = env.int("PG_PORT")
PG_DB = env.str("PG_DB")
PG_CONN_STR = env.str(
    "PG_CONN_STR", f"postgresql+asyncpg://{PG_USER}:{PG_PASS}@{PG_HOST}:{PG_PORT}/{PG_DB}"
)

# taskiq
broker = ListQueueBroker(f"redis://{REDIS_HOST}:{REDIS_PORT}/0")
scheduler = TaskiqScheduler(broker=broker, sources=[LabelScheduleSource(broker)])

# other
EXCHANGE_URLS = {
    Exchange.BINANCE: {
        "rest": "https://api.binance.com",
    },
    Exchange.BYBIT: {
        "rest": "https://api.bybit.com",
        "websocket": "wss://stream.bybit.com/v5/public/spot",
        "spot_symbol_link": "https://www.bybit.com/en/trade/spot/{}/USDT",
    },
}

ORDER_MANAGER_URL = env.str("ORDER_MANAGER_URL")
SYMSTATUS_SYNCER_URL = env.str("SYMSTATUS_SYNCER_URL")
