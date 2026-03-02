import uuid
import signal
import asyncio
import datetime as dt
import multiprocessing as mp

import structlog
from setproctitle import setproctitle

from src.core.schemas import Exchange


class BaseWorker(mp.Process):
    def __init__(self, exchange: Exchange, symbols: tuple, *args, **kwargs):
        self.worker_id = uuid.uuid4().hex
        self.exchange = exchange
        self.symbols = symbols
        self.created_at = dt.datetime.now()

        super().__init__(*args, **kwargs)

        self.l = structlog.get_logger(self.get_name())
        self._shutdown_event = asyncio.Event()

    def __hash__(self):
        return hash(self.symbols)

    def get_name(self) -> str:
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

    def _handle_signal(self, signum):
        if self._shutdown_event.is_set():
            return

        signal_name = signal.Signals(signum).name
        self.l.debug("received_exit_signal", signal_name=signal_name)
        self._shutdown_event.set()

    async def _run(self):
        try:
            self.l.info("app_startup")
            await self.startup()

            execute_task = asyncio.create_task(self.execute())

            while 1:
                if self._shutdown_event.is_set() or execute_task.done():
                    break
                await asyncio.sleep(0.5)

        except Exception as exc:
            self.l.info("app_error")
            self.l.exception(exc)
            raise RuntimeError("Runtime application failure") from exc
        finally:
            await self._cleanup()
            self.l.info("app_shutdown")
            await self.shutdown()

    def run(self):
        setproctitle(f"{self.get_name()}_{self.worker_id}")
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, lambda: self._handle_signal(sig))

        try:
            loop.run_until_complete(self._run())
        finally:
            loop.close()
