"""HTTP connection pool owned by the plugin, closed on NoneBot shutdown."""

from __future__ import annotations

from typing import Any

from bs4 import BeautifulSoup
from httpx import AsyncClient, Timeout


class WebClient:
    _client: AsyncClient | None = None
    ssl_verify = True

    async def aclose(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.aclose()

    async def _request(
        self,
        url: str,
        method: str = "GET",
        *,
        json_body: Any = None,
        expect_json: bool = True,
    ) -> Any:
        if self._client is None:
            self._client = AsyncClient(
                verify=self.ssl_verify,
                timeout=Timeout(15, connect=5),
                follow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0 (compatible; L4D2 server list)"},
            )
        response = await self._client.request(method, url, json=json_body)
        response.raise_for_status()
        if expect_json:
            return response.json()
        return BeautifulSoup(response.content, "lxml")
