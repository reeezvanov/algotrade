import sys
import asyncio
import settings
from src.core.cache import CommonCache


async def main():
    async with CommonCache(host=settings.REDIS_HOST, port=settings.REDIS_PORT) as cache:
        has_trading_symbols = await cache.has_trading_symbols()
        sys.exit(0 if has_trading_symbols else 1)


if __name__ == "__main__":
    asyncio.run(main())
