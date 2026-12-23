# dataforstartups

Official Python SDK for the [DataForStartups](https://dataforstartups.io) REST API, backed by HTTPX (sync & async) and Pydantic v2 models generated with [Hey API](https://heyapi.dev) (`@hey-api/openapi-python@0.0.24`) from the versioned OpenAPI 3.1 contract (`openapi/openapi.json`).

## Installation

```bash
pip install dataforstartups
# or
uv add dataforstartups
```

## Quickstart (sync)

```python
import os
from dataforstartups import DataForStartups, PaymentRequiredError

with DataForStartups(token=os.environ["DATAFORSTARTUPS_API_KEY"]) as dfs:
    datasets = dfs.list_datasets()
    schema = dfs.describe_dataset("startup-directories")

    page = dfs.query_directories(
        "startup-directories",
        filters={"status": "live", "cost": "free"},
        sort="domain_rating",
        limit=25,
    )

    for row in dfs.iter_query("startup-credits", sort="value_usd", limit=50):
        print(row["provider"], row["value_text"])

    try:
        export = dfs.export_dataset(
            "startup-directories",
            format="csv",
            filters={"status": "live"},
        )
        print("Download:", export.url)
    except PaymentRequiredError as err:
        print("Upgrade required:", err.checkout_url)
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

## Error handling & retries

All API errors inherit from `DataForStartupsError` and never include `Authorization` headers or tokens:

- `AuthenticationError` (`401` / `403`)
- `PaymentRequiredError` (`402`, includes `checkout_url`)
- `RateLimitError` (`429`, includes `retry_after_seconds`)
- `NotFoundError` (`404`)
- `InvalidRequestError` (`400`)

Safe read operations automatically retry on `429` / `502` / `503` / `504` while honoring `Retry-After`. `export_dataset` is never auto-retried to prevent duplicate exports.

## Regenerating from OpenAPI

Generated code lives under `src/dataforstartups/_generated/` and is never edited by hand.

```bash
python scripts/verify_contract.py
pnpm run generate
uv run pytest
```

## License

MIT
