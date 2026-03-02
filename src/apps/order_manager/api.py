from contextlib import asynccontextmanager

from fastapi import FastAPI

import settings
from src.core.cache import OrderCache
from src.apps.order_manager.router import test_order_router, real_order_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.order_cache = OrderCache(settings.REDIS_HOST, settings.REDIS_PORT)
    yield
    await app.state.order_cache.close()


app = FastAPI(
    title="Order Simulator API",
    description="REST API for managing real and simulated orders (place, modify, cancel)",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(test_order_router)
app.include_router(real_order_router)
