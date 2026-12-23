# Changelog

All notable changes to `dataforstartups` are documented here.

## 0.1.0 — 2026-12-23

- Generated Pydantic v2 models and HTTPX client artifacts from DataForStartups OpenAPI 3.1.0 (`openapi/openapi.json`, SHA-256 `3d0e960f0dfbfde843a4298f5843976e06bbd53f77ca9cbb05f1fee71192dbbb`) using pinned `@hey-api/openapi-python@0.0.24`.
- Added handwritten sync (`DataForStartups`) and async (`AsyncDataForStartups`) HTTPX clients with cursor pagination (`iter_query` / `aiter_query`), typed error hierarchy, and `Retry-After` handling on safe reads only.
