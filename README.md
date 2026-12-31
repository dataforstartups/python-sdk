# dataforstartups

Official Python SDK for the [DataForStartups](https://dataforstartups.io) REST API, backed by HTTPX (sync & async) and Pydantic v2 models generated with [Hey API](https://heyapi.dev) (`@hey-api/openapi-python@0.0.24`) from the versioned OpenAPI 3.1 contract (`openapi/openapi.json`).

## Installation

The package is not on PyPI yet. Install it from GitHub:

```bash
pip install git+https://github.com/dataforstartups/python-sdk
# or
uv add git+https://github.com/dataforstartups/python-sdk
```

## Quickstart (sync)

```python
import os
from dataforstartups import DataForStartups, PaymentRequiredError

with DataForStartups(token=os.environ["DATAFORSTARTUPS_API_KEY"]) as dfs:
    datasets = dfs.list_datasets()  # 11 datasets
    schema = dfs.describe_dataset("startup-directories")

    page = dfs.query_directories(
        "startup-directories",
        filters={"status": "live", "cost": "free"},
        sort="domain_rating",
        limit=25,
    )

    # Goes through every page. Rows you got before an error are yours to keep
    credits = []
    try:
        for row in dfs.iter_query("startup-credits", sort="value_usd", limit=50):
            credits.append(row)
    except PaymentRequiredError as err:
        print(err.code, err.message, "New rows on:", err.resets_at)
    print(len(credits))

    try:
        export = dfs.export_dataset(
            "startup-directories",
            format="csv",
            filters={"status": "live"},
        )
        # The link works for 15 minutes and 3 downloads
        print("Download:", export.url, "Expires:", export.expires_at)
    except PaymentRequiredError as err:
        print(err.code, err.message, err.checkout_url)
```

## Quickstart (async)

```python
import asyncio
import os
from dataforstartups import AsyncDataForStartups

async def main() -> None:
    async with AsyncDataForStartups(token=os.environ["DATAFORSTARTUPS_API_KEY"]) as dfs:
        async for row in dfs.aiter_query("oss-perks", sort="value_usd", limit=25):
            print(row["provider"], row["program"])

asyncio.run(main())
```

## Rows a month

| Plan                 | Rows a month |
| -------------------- | ------------ |
| Free                 | 300          |
| Founder and Lifetime | 3,000        |
| Team                 | 10,000       |

Every row the API sends counts, also one you got before. The Free plan reads every dataset, but only 25 rows each of `founder-posts` and `ugc-posts`. Exports need a paid plan.

When your rows run out in the middle of a query, you get the ones that were left, with a `next_cursor`. The next call raises `row_limit_reached`. `iter_query` and `aiter_query` ask for one page at a time and hand you its rows before they ask for the next, so an error never takes back rows you already have. Append them in a loop as above: `list(...)` and comprehensions drop them when they raise.

## New datasets

The API can add datasets, schema families, access values and error codes. The SDK passes them on as plain strings. The enums still compare equal, so `dataset.id == DatasetSummaryId.STARTUP_DIRECTORIES` works.

## Error handling & retries

All API errors inherit from `DataForStartupsError`, have the `status`, `code` and `message` of the API, and never include `Authorization` headers or tokens:

- `AuthenticationError` (`401` / `403`)
- `PaymentRequiredError` (`402`, with `checkout_url` and `resets_at` when the API sends them). Its `code` is `payment_required` when you need a paid plan, or `row_limit_reached` when you used the rows of this month or a file has more rows than you have left
- `RateLimitError` (`429`, includes `retry_after_seconds`)
- `NotFoundError` (`404`)
- `InvalidRequestError` (`400`)

Safe read operations automatically retry on `429` / `502` / `503` / `504` while honoring `Retry-After`. The API allows 60 calls a minute and then asks for 60 seconds. That is longer than the default `max_retry_delay` of 10 seconds, so you get a `RateLimitError` at once. Set it to `60` to wait instead. `export_dataset` is never retried, because the rows of each file count.

## Regenerating from OpenAPI

Generated code lives under `src/dataforstartups/_generated/` and is never edited by hand.

```bash
python scripts/verify_contract.py
pnpm run generate
uv run pytest
```

`bash scripts/check-contract.sh` compares the bundled contract with the live API.

## License

MIT
