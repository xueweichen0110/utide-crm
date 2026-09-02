from __future__ import annotations

import os
from typing import Any

import requests


DEFAULT_ENDPOINT = "https://cloud-iqs.aliyuncs.com/search/unified"


class SearchNotConfigured(RuntimeError):
    pass


class AliyunWebSearch:
    def __init__(self, api_key: str | None = None, endpoint: str | None = None):
        self.api_key = api_key or os.getenv("ALIYUN_SEARCH_API_KEY")
        self.endpoint = endpoint or os.getenv("ALIYUN_SEARCH_ENDPOINT", DEFAULT_ENDPOINT)

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        if not self.api_key:
            raise SearchNotConfigured(
                "阿里云联网搜索尚未配置。请在 .env 中设置 ALIYUN_SEARCH_API_KEY。"
            )
        limit = min(max(limit, 1), 10)
        response = requests.post(
            self.endpoint,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "query": query,
                "engineType": os.getenv("ALIYUN_SEARCH_ENGINE", "LiteAdvanced"),
                "contents": {
                    "mainText": True,
                    "markdownText": False,
                    "summary": True,
                    "rerankScore": True,
                },
                "advancedParams": {"numResults": limit},
            },
            timeout=30,
        )
        response.raise_for_status()
        return self._normalize(response.json(), limit)

    @staticmethod
    def _normalize(payload: dict[str, Any], limit: int) -> list[dict[str, Any]]:
        result = payload.get("result") or payload.get("data") or payload
        candidates = (
            result.get("pageItems")
            or result.get("page_items")
            or result.get("search_result")
            or result.get("items")
            or []
        )
        rows = []
        for item in candidates[:limit]:
            rows.append(
                {
                    "title": item.get("title") or item.get("name") or "未命名结果",
                    "url": item.get("link") or item.get("url") or item.get("pageUrl") or "",
                    "snippet": (
                        item.get("summary")
                        or item.get("snippet")
                        or item.get("mainText")
                        or item.get("content")
                        or ""
                    )[:1200],
                    "source": "aliyun_web_search",
                }
            )
        return rows
