import os
import random
import signal
import asyncio
import argparse
import datetime as dt

import structlog
from setproctitle import setproctitle

import settings
from src.core.cache import CommonCache
from src.core.base_worker import BaseWorker
from src.core.schemas import Exchange, ExchangeCategory


class BaseApp:
    def __init__(self):
        self.l = structlog.get_logger(self.get_name())
        self._shutdown_event = asyncio.Event()
        self._argparser = argparse.ArgumentParser(prog=self.get_title())
        self.args = argparse.Namespace()

    def get_name(self) -> str:
        raise NotImplementedError

    def get_title(self) -> str:
        raise NotImplementedError

    def add_args(self, parser: argparse.ArgumentParser):
        raise NotImplementedError

    async def startup(self):
        raise NotImplementedError

    async def execute(self):
        raise NotImplementedError

    async def shutdown(self):
        raise NotImplementedError

    async def _cleanup(self):
        current_task = asyncio.current_task()
        all_tasks = asyncio.all_tasks()

        tasks_to_cancel = [task for task in all_tasks if task is not current_task]

        for task in tasks_to_cancel:
            task.cancel()

        await asyncio.gather(*tasks_to_cancel, return_exceptions=True)

    def _parse_args(self):
        self.add_args(self._argparser)
        self.args = self._argparser.parse_args()
        self.l.debug("parsed_cli_args", cli_args=vars(self.args))

    def _handle_signal(self, signum):
        if self._shutdown_event.is_set():
            return

        signal_name = signal.Signals(signum).name
        self.l.debug("received_exit_signal", signal_name=signal_name)
        self._shutdown_event.set()

    async def _run(self):
        try:
            self._parse_args()
            self.l.info("app_startup")
            await self.startup()

            execute_task = asyncio.create_task(self.execute())

            while 1:
                if execute_task.done() and not execute_task.cancelled():
                    self.l.exception("execute_task_failed", exc_info=execute_task.exception())
                    break

                if self._shutdown_event.is_set():
                    break

                await asyncio.sleep(0.5)

        except Exception as exc:
            self.l.exception("run_failed", exc_info=exc)
        finally:
            await self._cleanup()
            self.l.info("app_shutdown")
            await self.shutdown()

    def run(self):
        setproctitle(self.get_name())
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, lambda: self._handle_signal(sig))

        try:
            loop.run_until_complete(self._run())
        finally:
            loop.close()


class BaseSupervisorApp(BaseApp):
    def __init__(self):
        super().__init__()

        self._worker_cls: type[BaseWorker]

        self._workers: set[BaseWorker] = set()
        self._trading_symbols: set[str] = set()
        self._common_cache: CommonCache = CommonCache(settings.REDIS_HOST, settings.REDIS_PORT)

    def get_worker_map(self) -> dict[Exchange, type[BaseWorker]]:
        raise NotImplementedError

    async def _load_trading_symbols(self):
        self._trading_symbols = await self._common_cache.get_trading_symbols(
            self.args.exchange,
            ExchangeCategory.SPOT,  # TODO: fix categories call
        )
        if not self._trading_symbols:
            raise RuntimeError("Failed to fetch trading symbols")

        self.l.info("loaded_trading_symbols", count=len(self._trading_symbols))

    async def _start_single_worker(self, symbols: tuple):
        if not symbols:
            self.l.warning("symbols_tuple_empty")
            return

        worker = self._worker_cls(
            exchange=self.args.exchange, symbols=symbols, name=self.get_name(), daemon=True
        )
        worker.start()
        self._workers.add(worker)

    async def _kill_single_worker(self, worker: BaseWorker):
        if not worker.pid:
            self.l.warning("worker_pid_is_none")
            return

        os.kill(worker.pid, signal.SIGINT)
        worker.join(timeout=1)
        self._workers.remove(worker)

    async def _start_workers(self):
        trading_symbols_chunk_list: list[set[str]] = []
        trading_symbols_list = list(self._trading_symbols)

        for _ in range(3):
            random.shuffle(trading_symbols_list)

        step = len(self._trading_symbols) // self.args.workers
        chunk: set[str] = set()
        for i in range(0, len(self._trading_symbols), step):
            chunk = set(trading_symbols_list[i : i + step])

            if chunk and len(chunk) < step:
                break

            trading_symbols_chunk_list.append(chunk)

        for ts in trading_symbols_chunk_list:
            if not chunk:
                break

            ts.add(chunk.pop())

        for symbols_set in trading_symbols_chunk_list:
            if not symbols_set:
                return

            symbols_list = list(symbols_set)
            symbols_list.sort()
            symbols_tuple = tuple(symbols_list)
            await self._start_single_worker(symbols_tuple)

    async def _check_workers_expire(self):
        for worker in self._workers:
            if (dt.datetime.now() - worker.created_at) < dt.timedelta(hours=3):
                continue

            self.l.info("worker_expired", pid=worker.pid)
            await self._kill_single_worker(worker)
            await self._start_single_worker(worker.symbols)

    async def _check_workers_alive(self):
        workers_to_remove: set[BaseWorker] = set()
        workers_to_add: set[BaseWorker] = set()

        for worker in self._workers:
            if worker.is_alive():
                continue

            self.l.info("worker_dead", pid=worker.pid)
            workers_to_remove.add(worker)

            new_worker = self._worker_cls(
                exchange=self.args.exchange,
                symbols=worker.symbols,
                name=self.get_name(),
                daemon=True,
            )
            new_worker.start()
            workers_to_add.add(new_worker)

        if not workers_to_remove:
            return

        for w in workers_to_remove:
            self._workers.remove(w)

        for w in workers_to_add:
            self._workers.add(w)

    def add_args(self, parser: argparse.ArgumentParser):
        parser.add_argument("-e", "--exchange", help="Exchange", type=Exchange, required=True)
        parser.add_argument("-n", "--workers", help="Workers count", type=int, default=1)

    async def startup(self):
        worker_map = self.get_worker_map()

        worker_cls: type[BaseWorker] | None = worker_map.get(self.args.exchange)
        if not worker_cls:
            raise NotImplementedError(
                f"Worker class for exchange {self.args.exchange} not implemented"
            )

        self._worker_cls = worker_cls

        await self._load_trading_symbols()
        await self._start_workers()

    async def shutdown(self):
        await self._common_cache.close()

    async def execute(self):
        while True:
            await self._check_workers_expire()
            await self._check_workers_alive()
            await asyncio.sleep(1)
