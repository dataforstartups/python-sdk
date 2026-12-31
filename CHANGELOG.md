# Changelog

All notable changes to `dataforstartups` are documented here.

## 0.2.0 — 2026-12-31

- Updated to version 1.1.0 of the API: 11 datasets, with the new `ambassador-programs`, `founder-posts`, `ugc-posts` and `angel-investors`, and `access` on every dataset.
- Fixed `list_datasets()` and `describe_dataset()` raising `ValidationError` for a dataset or schema family that this version does not know. The `id`, `dataset`, `schema_family` and `access` of a dataset and the `error` of `ErrorResponse` are now plain strings, so drop `.value` where you used it.
- `PaymentRequiredError` now has the real `code` (`payment_required` or `row_limit_reached`) and `resets_at`. `RateLimitError` and `NotFoundError` keep the code of the API too.
- `QueryResponse` can have `preview_limited`.
- Documented the rows a month of each plan, that `iter_query` and `aiter_query` hand over every row before an error, and that export links work for 15 minutes and 3 downloads.

## 0.1.0 — 2026-12-23

- Generated Pydantic v2 models and HTTPX client artifacts from DataForStartups OpenAPI 3.1.0 (`openapi/openapi.json`, SHA-256 `3d0e960f0dfbfde843a4298f5843976e06bbd53f77ca9cbb05f1fee71192dbbb`) using pinned `@hey-api/openapi-python@0.0.24`.
- Added handwritten sync (`DataForStartups`) and async (`AsyncDataForStartups`) HTTPX clients with cursor pagination (`iter_query` / `aiter_query`), typed error hierarchy, and `Retry-After` handling on safe reads only.
