import aiohttp


class BaseRESTAPI:
    def __init__(self, host: str):
        self.host = host

        self._session = aiohttp.ClientSession(base_url=host)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args, **kwargs):
        await self.close()
        return

    async def close(self):
        await self._session.close()
