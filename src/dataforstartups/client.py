from __future__ import annotations

import asyncio
import os
import time
from typing import Any, AsyncIterator, Awaitable, Callable, Iterator, Literal
from urllib.parse import quote

import httpx

from ._generated.pydantic_gen import (
    AuthProvidersResponse,
    ExportRequest,
    ExportRequestFormat,
    ExportResponse,
    QueryRequest,
    QueryResponse,
)
from .errors import create_api_error, parse_retry_after_seconds
from .models import DatasetDescription, DatasetSummary

DEFAULT_BASE_URL = "https://api.dataforstartups.io"
DEFAULT_TIMEOUT = 30.0
DEFAULT_MAX_RETRIES = 2
# The API asks for 60 seconds on HTTP 429, so by default that error is raised at once.
DEFAULT_MAX_RETRY_DELAY = 10.0
RETRYABLE_READ_STATUSES = frozenset({429, 502, 503, 504})

DirectoryDatasetId = Literal[
    "startup-directories",
    "mcp-directories",
    "design-directories",
    "mac-app-directories",
]


def _resolve_token(token: str | None, api_key: str | None) -> str | None:
    return (
        token
        or api_key
        or os.environ.get("DATAFORSTARTUPS_API_KEY")
        or os.environ.get("DFS_TOKEN")
        or os.environ.get("DATAFORSTARTUPS_TOKEN")
        or None
    )


def _build_headers(token: str | None) -> dict[str, str]:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _parse_json_safe(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def _raise_for_response(response: httpx.Response) -> None:
    if response.is_success:
        return
    raise create_api_error(
        status=response.status_code,
        payload=_parse_json_safe(response),
        headers=response.headers,
    )


def _compute_retry_delay(
    response: httpx.Response,
    attempt: int,
    max_retry_delay: float,
) -> float | None:
    retry_after = parse_retry_after_seconds(response.headers.get("retry-after"))
    if retry_after is not None:
        if float(retry_after) > max_retry_delay:
            return None
        return float(retry_after)
    return min(0.5 * (2**attempt), max_retry_delay)


def _build_query_payload(
    *,
    filters: dict[str, Any] | None = None,
    sort: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
) -> dict[str, Any]:
    req = QueryRequest(
        filters=filters,
        sort=sort,
        limit=limit if limit is not None else 25,
        cursor=cursor,
    )
    return req.model_dump(exclude_none=True)


def _build_export_payload(
    *,
    format: Literal["csv", "json"] | ExportRequestFormat,
    filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    fmt = format if isinstance(format, ExportRequestFormat) else ExportRequestFormat(format)
    req = ExportRequest(format=fmt, filters=filters)
    return req.model_dump(mode="json", exclude_none=True)


class DataForStartups:
    """Synchronous DataForStartups API client backed by HTTPX and Hey API Pydantic models."""

    def __init__(
        self,
        *,
        token: str | None = None,
        api_key: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        max_retry_delay: float = DEFAULT_MAX_RETRY_DELAY,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self._token = _resolve_token(token, api_key)
        self.base_url = base_url.rstrip("/")
        self._max_retries = max(0, max_retries)
        self._max_retry_delay = max(0.0, max_retry_delay)
        self._sleep = sleep or time.sleep
        self._client = httpx.Client(
            base_url=self.base_url,
            headers=_build_headers(self._token),
            timeout=timeout,
            transport=transport,
        )

    def __enter__(self) -> DataForStartups:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _safe_read(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        attempt = 0
        while True:
            response = self._client.request(method, path, json=json)
            if (
                response.status_code in RETRYABLE_READ_STATUSES
                and attempt < self._max_retries
            ):
                delay = _compute_retry_delay(response, attempt, self._max_retry_delay)
                if delay is not None:
                    self._sleep(delay)
                    attempt += 1
                    continue
            _raise_for_response(response)
            return response

    def list_datasets(self) -> list[DatasetSummary]:
        response = self._safe_read("GET", "/v1/datasets")
        payload = response.json()
        raw = payload.get("datasets", []) if isinstance(payload, dict) else []
        return [DatasetSummary.model_validate(item) for item in raw]

    def describe_dataset(self, dataset: str) -> DatasetDescription:
        response = self._safe_read("GET", f"/v1/datasets/{quote(dataset, safe='')}")
        return DatasetDescription.model_validate(response.json())

    def query_dataset(
        self,
        dataset: str,
        *,
        filters: dict[str, Any] | None = None,
        sort: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> QueryResponse:
        payload = _build_query_payload(
            filters=filters,
            sort=sort,
            limit=limit,
            cursor=cursor,
        )
        response = self._safe_read(
            "POST",
            f"/v1/datasets/{quote(dataset, safe='')}/query",
            json=payload,
        )
        return QueryResponse.model_validate(response.json())

    def query_directories(
        self,
        dataset: DirectoryDatasetId,
        *,
        filters: dict[str, Any] | None = None,
        sort: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> QueryResponse:
        return self.query_dataset(
            dataset,
            filters=filters,
            sort=sort,
            limit=limit,
            cursor=cursor,
        )

    def iter_query(
        self,
        dataset: str,
        *,
        filters: dict[str, Any] | None = None,
        sort: str | None = None,
        limit: int | None = None,
    ) -> Iterator[dict[str, Any]]:
        """Yield every matching row, one page at a time.

        Rows count towards the month of your plan, so each page is only asked for
        when you get to it. When a later page fails, for example with
        `row_limit_reached`, the error is raised after you got every row before it.
        Append rows in a loop to keep them: `list(...)` and comprehensions drop
        them when they raise.
        """
        cursor: str | None = None
        while True:
            page = self.query_dataset(
                dataset,
                filters=filters,
                sort=sort,
                limit=limit,
                cursor=cursor,
            )
            for row in page.rows:
                yield row
            if not page.next_cursor or page.next_cursor == cursor:
                break
            cursor = page.next_cursor

    def export_dataset(
        self,
        dataset: str,
        *,
        format: Literal["csv", "json"] | ExportRequestFormat = "csv",
        filters: dict[str, Any] | None = None,
    ) -> ExportResponse:
        """Create a CSV or JSON file (paid plans).

        The link works for 15 minutes and 3 downloads. Its rows count when the file
        is made, so this is never retried.
        """
        payload = _build_export_payload(format=format, filters=filters)
        response = self._client.post(
            f"/v1/datasets/{quote(dataset, safe='')}/export",
            json=payload,
        )
        _raise_for_response(response)
        return ExportResponse.model_validate(response.json())

    def download_export(self, export_id: str) -> str:
        response = self._safe_read("GET", f"/v1/exports/{quote(export_id, safe='')}")
        return response.text

    def get_auth_providers(self) -> AuthProvidersResponse:
        response = self._safe_read("GET", "/v1/auth/providers")
        return AuthProvidersResponse.model_validate(response.json())


class AsyncDataForStartups:
    """Asynchronous DataForStartups API client backed by HTTPX and Hey API Pydantic models."""

    def __init__(
        self,
        *,
        token: str | None = None,
        api_key: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        max_retry_delay: float = DEFAULT_MAX_RETRY_DELAY,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self._token = _resolve_token(token, api_key)
        self.base_url = base_url.rstrip("/")
        self._max_retries = max(0, max_retries)
        self._max_retry_delay = max(0.0, max_retry_delay)
        self._sleep = sleep or asyncio.sleep
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            headers=_build_headers(self._token),
            timeout=timeout,
            transport=transport,
        )

    async def __aenter__(self) -> AsyncDataForStartups:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _safe_read(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        attempt = 0
        while True:
            response = await self._client.request(method, path, json=json)
            if (
                response.status_code in RETRYABLE_READ_STATUSES
                and attempt < self._max_retries
            ):
                delay = _compute_retry_delay(response, attempt, self._max_retry_delay)
                if delay is not None:
                    await self._sleep(delay)
                    attempt += 1
                    continue
            _raise_for_response(response)
            return response

    async def list_datasets(self) -> list[DatasetSummary]:
        response = await self._safe_read("GET", "/v1/datasets")
        payload = response.json()
        raw = payload.get("datasets", []) if isinstance(payload, dict) else []
        return [DatasetSummary.model_validate(item) for item in raw]

    async def describe_dataset(self, dataset: str) -> DatasetDescription:
        response = await self._safe_read("GET", f"/v1/datasets/{quote(dataset, safe='')}")
        return DatasetDescription.model_validate(response.json())

    async def query_dataset(
        self,
        dataset: str,
        *,
        filters: dict[str, Any] | None = None,
        sort: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> QueryResponse:
        payload = _build_query_payload(
            filters=filters,
            sort=sort,
            limit=limit,
            cursor=cursor,
        )
        response = await self._safe_read(
            "POST",
            f"/v1/datasets/{quote(dataset, safe='')}/query",
            json=payload,
        )
        return QueryResponse.model_validate(response.json())

    async def query_directories(
        self,
        dataset: DirectoryDatasetId,
        *,
        filters: dict[str, Any] | None = None,
        sort: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> QueryResponse:
        return await self.query_dataset(
            dataset,
            filters=filters,
            sort=sort,
            limit=limit,
            cursor=cursor,
        )

    async def aiter_query(
        self,
        dataset: str,
        *,
        filters: dict[str, Any] | None = None,
        sort: str | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield every matching row, one page at a time.

        Rows count towards the month of your plan, so each page is only asked for
        when you get to it. When a later page fails, for example with
        `row_limit_reached`, the error is raised after you got every row before it.
        Append rows in a loop to keep them: `list(...)` and comprehensions drop
        them when they raise.
        """
        cursor: str | None = None
        while True:
            page = await self.query_dataset(
                dataset,
                filters=filters,
                sort=sort,
                limit=limit,
                cursor=cursor,
            )
            for row in page.rows:
                yield row
            if not page.next_cursor or page.next_cursor == cursor:
                break
            cursor = page.next_cursor

    async def export_dataset(
        self,
        dataset: str,
        *,
        format: Literal["csv", "json"] | ExportRequestFormat = "csv",
        filters: dict[str, Any] | None = None,
    ) -> ExportResponse:
        """Create a CSV or JSON file (paid plans).

        The link works for 15 minutes and 3 downloads. Its rows count when the file
        is made, so this is never retried.
        """
        payload = _build_export_payload(format=format, filters=filters)
        response = await self._client.post(
            f"/v1/datasets/{quote(dataset, safe='')}/export",
            json=payload,
        )
        _raise_for_response(response)
        return ExportResponse.model_validate(response.json())

    async def download_export(self, export_id: str) -> str:
        response = await self._safe_read("GET", f"/v1/exports/{quote(export_id, safe='')}")
        return response.text

    async def get_auth_providers(self) -> AuthProvidersResponse:
        response = await self._safe_read("GET", "/v1/auth/providers")
        return AuthProvidersResponse.model_validate(response.json())
