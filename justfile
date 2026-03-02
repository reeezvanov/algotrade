check:
    ruff check --fix .
    ruff format .
    uv run mypy .

test:
    clear && uv run --env-file .env pytest . --tb=line -vvv

env-up:
    docker compose -f compose.yml up --build -d 
    docker images -f "dangling=true" -q | xargs -r docker rmi 2>/dev/null || true
    docker images -q phantomtrade | xargs -r docker rmi 2>/dev/null || true

env-down:
    docker compose -f compose.yml down -v

env-restart:
    just env-down
    just env-up

symstatus-sync:
    uv run --env-file .env python -m src.apps.symstatus_syncer.app

sync-candle-history exchange days:
    uv run --env-file .env python -m src.apps.sync_candle_history.app -e {{ exchange }} -d {{ days }}

run-candle-watcher exchange workers="10":
    uv run --env-file .env python -m src.apps.candle_watcher.app -e {{ exchange }} -n {{ workers }}

run-orderbook-watcher exchange workers="10":
    uv run --env-file .env python -m src.apps.orderbook_watcher.app -e {{ exchange }} -n {{ workers }}

run-order-manager:
    uv run uvicorn src.apps.order_manager.api:app --host 0.0.0.0 --port 8000
    
run-order-simulator:
    uv run --env-file .env python -m src.apps.order_simulator.app

alembic-up:
    uv run --env-file .env alembic upgrade head

alembic-down n:
    uv run --env-file .env alembic downgrade head-{{n}}

alembic-rev msg rev_id:
    uv run --env-file .env alembic revision --autogenerate -m {{msg}} --rev-id {{rev_id}}
