from __future__ import annotations

from typing import cast

from .http import WebClient
from .models import WorksopInfo
from .sources import WorkshopApi


class WorkshopClient(WebClient):
    async def workshops(self, workshop_id: str) -> WorksopInfo:
        """Fetch Workshop item details by id."""
        resp = await self._request(
            url=WorkshopApi,
            method="POST",
            json_body=[int(workshop_id)],
            expect_json=True,
        )
        if not isinstance(resp, dict):
            raise TypeError("请求创意工坊失败")

        if (
            "result" in resp
            and isinstance(resp["result"], list)
            and len(resp["result"]) > 0
        ):
            return cast(WorksopInfo, resp["result"][0])
        if len(resp) > 0:
            return cast(WorksopInfo, resp)
        raise ValueError("没有找到创意工坊内容")
