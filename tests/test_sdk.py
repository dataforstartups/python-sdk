from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any

import httpx
import pytest

from dataforstartups import (
    AsyncDataForStartups,
    AuthenticationError,
    DataForStartups,
    DataForStartupsError,
    DatasetSummaryId,
    InvalidRequestError,
    NotFoundError,
    PaymentRequiredError,
    RateLimitError,
)


def test_sync_list_and_describe_decode_pydantic_and_send_auth() -> None:
    seen_auth: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_auth.append(request.headers.get("authorization"))
        if request.url.path == "/v1/datasets":
            return httpx.Response(
                200,
                json={
                    "datasets": [
                        {
                            "id": "startup-directories",
                            "title": "Startup Directories",
                            "description": "Launch directories",
                            "schema_family": "directory",
                            "access": "free",
                            "fields": ["name", "submit_url"],
                            "updated_at": "2026-12-22",
                        }
                    ]
                },
            )
        if request.url.path == "/v1/datasets/startup-directories":
            return httpx.Response(
                200,
                json={
                    "dataset": "startup-directories",
                    "title": "Startup Directories",
                    "description": "Launch directories",
                    "schema_family": "directory",
                    "access": "free",
                    "updated_at": "2026-12-22",
                    "fields": [
                        {
                            "name": "name",
                            "type": "string",
                            "description": "Directory name",
                        }
                    ],
                },
            )
        return httpx.Response(404, json={"error": "not_found", "message": "Not found"})

    transport = httpx.MockTransport(handler)
    with DataForStartups(
        token="dfs_sync_secret_token",
        base_url="https://api.example.test",
        transport=transport,
    ) as client:
        datasets = client.list_datasets()
        assert len(datasets) == 1
        assert datasets[0].id == DatasetSummaryId.STARTUP_DIRECTORIES

        schema = client.describe_dataset("startup-directories")
        assert schema.dataset == "startup-directories"
        assert len(schema.fields) == 1

    assert seen_auth == [
        "Bearer dfs_sync_secret_token",
        "Bearer dfs_sync_secret_token",
    ]


def test_sync_empty_page_and_multipage_cursor_pagination() -> None:
    cursors: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        cursors.append(body.get("cursor"))
        if request.url.path == "/v1/datasets/design-directories/query":
            return httpx.Response(200, json={"rows": [], "next_cursor": None})
        if body.get("cursor") is None:
            return httpx.Response(
                200,
                json={
                    "rows": [{"name": "Dir A"}, {"name": "Dir B"}],
                    "next_cursor": "cur_2",
                },
            )
        if body.get("cursor") == "cur_2":
            return httpx.Response(
                200,
                json={"rows": [{"name": "Dir C"}], "next_cursor": None},
            )
        raise AssertionError(f"Unexpected cursor: {body.get('cursor')}")

    transport = httpx.MockTransport(handler)
    with DataForStartups(
        token="dfs_token",
        base_url="https://api.example.test",
        transport=transport,
    ) as client:
        empty = client.query_directories("design-directories", filters={"status": "live"})
        assert empty.rows == []
        assert empty.next_cursor is None

        names = [
            row["name"]
            for row in client.iter_query(
                "startup-directories",
                filters={"status": "live"},
                limit=2,
            )
        ]

    assert names == ["Dir A", "Dir B", "Dir C"]
    assert cursors == [None, None, "cur_2"]


def test_errors_never_leak_token_and_distinguish_auth_plan_validation() -> None:
    secret = "dfs_super_secret_token_never_leak"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/datasets":
            return httpx.Response(
                401,
                json={
                    "error": "unauthorized",
                    "message": "Missing or invalid Bearer token.",
                },
            )
        if request.url.path.endswith("/export"):
            return httpx.Response(
                402,
                json={
                    "error": "payment_required",
                    "message": "Exports require a paid plan.",
                    "checkout_url": "https://app.dataforstartups.io/billing",
                },
            )
        if "missing" in request.url.path:
            return httpx.Response(
                404, json={"error": "not_found", "message": "Dataset not found."}
            )
        return httpx.Response(
            400, json={"error": "invalid_filter", "message": "Unknown filter: foo"}
        )

    transport = httpx.MockTransport(handler)
    with DataForStartups(
        token=secret,
        base_url="https://api.example.test",
        transport=transport,
    ) as client:
        with pytest.raises(AuthenticationError) as auth_exc:
            client.list_datasets()
        assert auth_exc.value.status == 401
        rendered = f"{auth_exc.value} {vars(auth_exc.value)}"
        assert secret not in rendered
        assert "authorization" not in rendered.lower()

        with pytest.raises(PaymentRequiredError) as pay_exc:
            client.export_dataset("startup-directories", format="csv")
        assert pay_exc.value.status == 402
        assert pay_exc.value.code == "payment_required"
        assert pay_exc.value.resets_at is None
        assert pay_exc.value.checkout_url == "https://app.dataforstartups.io/billing"

        with pytest.raises(NotFoundError):
            client.describe_dataset("missing")

        with pytest.raises(InvalidRequestError) as bad_exc:
            client.query_dataset("startup-directories", filters={"foo": "bar"})
        assert bad_exc.value.code == "invalid_filter"


def test_sync_retries_safe_reads_with_retry_after_and_never_retries_exports() -> None:
    delays: list[float] = []
    read_calls = 0
    export_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal read_calls, export_calls
        if request.url.path.endswith("/export"):
            export_calls += 1
            return httpx.Response(
                429,
                headers={"Retry-After": "4"},
                json={"error": "rate_limited", "message": "Rate limited"},
            )
        read_calls += 1
        if read_calls == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "2"},
                json={"error": "rate_limited", "message": "Too many requests"},
            )
        return httpx.Response(200, json={"rows": [{"name": "OK"}], "next_cursor": None})

    transport = httpx.MockTransport(handler)
    with DataForStartups(
        token="dfs_token",
        base_url="https://api.example.test",
        max_retries=2,
        transport=transport,
        sleep=delays.append,
    ) as client:
        res = client.query_dataset("startup-directories", limit=1)
        assert len(res.rows) == 1
        assert read_calls == 2
        assert delays == [2.0]

        with pytest.raises(RateLimitError) as rl_exc:
            client.export_dataset("startup-directories", format="json")
        assert rl_exc.value.retry_after_seconds == 4
        assert export_calls == 1


@pytest.mark.asyncio
async def test_async_client_pagination_and_retry_after() -> None:
    delays: list[float] = []
    attempts = 0

    async def fake_sleep(seconds: float) -> None:
        delays.append(seconds)

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        body = json.loads(request.content.decode("utf-8"))
        attempts += 1
        if attempts == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "1"},
                json={"error": "rate_limited", "message": "Slow down"},
            )
        if body.get("cursor") is None:
            return httpx.Response(
                200,
                json={"rows": [{"provider": "AWS"}], "next_cursor": "p2"},
            )
        return httpx.Response(
            200,
            json={"rows": [{"provider": "Cloudflare"}], "next_cursor": None},
        )

    transport = httpx.MockTransport(handler)
    async with AsyncDataForStartups(
        token="dfs_async_token",
        base_url="https://api.example.test",
        transport=transport,
        sleep=fake_sleep,
    ) as client:
        providers = [
            row["provider"]
            async for row in client.aiter_query("startup-credits", limit=1)
        ]

    assert providers == ["AWS", "Cloudflare"]
    assert delays == [1.0]


def test_fails_fast_when_retry_after_exceeds_cap_and_pages_across_empty_page() -> None:
    rl_calls = 0

    def rl_handler(_: httpx.Request) -> httpx.Response:
        nonlocal rl_calls
        rl_calls += 1
        return httpx.Response(
            429,
            headers={"Retry-After": "30"},
            json={"error": "rate_limited", "message": "Rate limited"},
        )

    def no_sleep(_: float) -> None:
        raise AssertionError("should not sleep when Retry-After exceeds max_retry_delay")

    with DataForStartups(
        token="dfs_token",
        base_url="https://api.example.test",
        max_retries=2,
        max_retry_delay=5.0,
        transport=httpx.MockTransport(rl_handler),
        sleep=no_sleep,
    ) as client:
        with pytest.raises(RateLimitError) as exc:
            client.list_datasets()
        assert exc.value.retry_after_seconds == 30
    assert rl_calls == 1

    def page_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if body.get("cursor") is None:
            return httpx.Response(200, json={"rows": [], "next_cursor": "after_empty"})
        return httpx.Response(
            200, json={"rows": [{"name": "After Empty"}], "next_cursor": None}
        )

    with DataForStartups(
        token="dfs_token",
        base_url="https://api.example.test",
        transport=httpx.MockTransport(page_handler),
    ) as client:
        rows = [row["name"] for row in client.iter_query("startup-directories")]
    assert rows == ["After Empty"]


def test_keeps_values_it_does_not_know() -> None:
    future = {
        "title": "Future",
        "description": "Added after this version",
        "schema_family": "future",
        "access": "invite",
        "updated_at": "2027-01-01",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/datasets":
            summary = {**future, "id": "future-dataset", "fields": ["id"]}
            return httpx.Response(200, json={"datasets": [summary]})
        if path == "/v1/datasets/future-dataset":
            field = {"name": "id", "type": "future_type", "description": "Id"}
            return httpx.Response(
                200, json={**future, "dataset": "future-dataset", "fields": [field]}
            )
        return httpx.Response(
            int(path.split("/")[3]), json={"error": "future_code", "message": "New."}
        )

    with DataForStartups(
        token="dfs_token",
        base_url="https://api.example.test",
        max_retries=0,
        transport=httpx.MockTransport(handler),
    ) as client:
        [summary] = client.list_datasets()
        assert (summary.id, summary.schema_family, summary.access) == (
            "future-dataset",
            "future",
            "invite",
        )
        assert json.loads(summary.model_dump_json())["id"] == "future-dataset"

        description = client.describe_dataset("future-dataset")
        assert (
            description.dataset,
            description.schema_family,
            description.access,
        ) == ("future-dataset", "future", "invite")

        for status in (400, 401, 402, 403, 404, 409, 429):
            with pytest.raises(DataForStartupsError) as exc:
                client.describe_dataset(str(status))
            assert (exc.value.status, exc.value.code, exc.value.message) == (
                status,
                "future_code",
                "New.",
            )


def _runs_out_of_rows(request: httpx.Request) -> httpx.Response:
    if json.loads(request.content).get("cursor") is None:
        return httpx.Response(
            200, json={"rows": [{"id": "a"}, {"id": "b"}], "next_cursor": "p2"}
        )
    return httpx.Response(
        402,
        json={
            "error": "row_limit_reached",
            "message": "You used the 3,000 rows of this month.",
            "checkout_url": "https://app.dataforstartups.io/billing",
            "resets_at": "2027-01-01T00:00:00.000Z",
        },
    )


def _assert_row_limit(err: PaymentRequiredError) -> None:
    assert err.code == "row_limit_reached"
    assert err.message == "You used the 3,000 rows of this month."
    assert err.checkout_url == "https://app.dataforstartups.io/billing"
    assert err.resets_at == datetime(2027, 1, 1, tzinfo=timezone.utc)


def test_iter_query_gives_every_row_before_row_limit_error() -> None:
    rows: list[dict[str, Any]] = []
    with DataForStartups(
        token="dfs_token",
        base_url="https://api.example.test",
        transport=httpx.MockTransport(_runs_out_of_rows),
    ) as client:
        with pytest.raises(PaymentRequiredError) as exc:
            for row in client.iter_query("future-dataset"):
                rows.append(row)
    assert rows == [{"id": "a"}, {"id": "b"}]
    _assert_row_limit(exc.value)


async def test_aiter_query_gives_every_row_before_row_limit_error() -> None:
    rows: list[dict[str, Any]] = []
    async with AsyncDataForStartups(
        token="dfs_token",
        base_url="https://api.example.test",
        transport=httpx.MockTransport(_runs_out_of_rows),
    ) as client:
        with pytest.raises(PaymentRequiredError) as exc:
            async for row in client.aiter_query("future-dataset"):
                rows.append(row)
    assert rows == [{"id": "a"}, {"id": "b"}]
    _assert_row_limit(exc.value)
