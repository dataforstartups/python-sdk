# DataForStartups Python SDK implementation plan

## Generation boundary

Generate a HTTPX client using `@hey-api/openapi-python` from the versioned public OpenAPI artifact. Pin the generator version and contract digest. Keep generated code separate from handwritten exports and never patch generated files directly. Regenerate in CI and review changes to public signatures before release.

Expose dataset listing, directory searches and exports. Accept a caller-provided access token and configurable base URL. Preserve pagination cursors and distinguish authentication failure, plan restrictions and rate limiting. Respect `Retry-After` for safe reads; do not retry operations that could duplicate an export without an idempotency guarantee.

## Release checks

Install the built wheel into a clean virtual environment. Exercise synchronous and asynchronous requests and validate Pydantic model decoding. Test empty pages, multi-page results, invalid credentials and denied exports. Check that exceptions never include authorization headers. Publish to PyPI from a reviewed release tag, with a changelog identifying the contract version.
