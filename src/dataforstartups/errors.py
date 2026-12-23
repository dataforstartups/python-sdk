from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import math
from typing import Any, Mapping


class DataForStartupsError(Exception):
    """Base error for DataForStartups API failures. Never includes Authorization headers."""

    def __init__(
        self,
        message: str,
        status: int,
        code: str = "api_error",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


class AuthenticationError(DataForStartupsError):
    def __init__(
        self,
        message: str,
        status: int = 401,
        code: str | None = None,
    ) -> None:
        resolved_code = code or ("insufficient_scope" if status == 403 else "unauthorized")
        super().__init__(message=message, status=status, code=resolved_code)


class PaymentRequiredError(DataForStartupsError):
    def __init__(
        self,
        message: str,
        checkout_url: str | None = None,
    ) -> None:
        super().__init__(message=message, status=402, code="payment_required")
        self.checkout_url = checkout_url


class RateLimitError(DataForStartupsError):
    def __init__(
        self,
        message: str,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(message=message, status=429, code="rate_limited")
        self.retry_after_seconds = retry_after_seconds


class NotFoundError(DataForStartupsError):
    def __init__(self, message: str) -> None:
        super().__init__(message=message, status=404, code="not_found")


class InvalidRequestError(DataForStartupsError):
    def __init__(self, message: str, code: str = "invalid_request") -> None:
        super().__init__(message=message, status=400, code=code)


def parse_retry_after_seconds(
    header_value: str | None,
    *,
    now: datetime | None = None,
) -> int | None:
    if not header_value:
        return None
    trimmed = header_value.strip()
    if not trimmed:
        return None

    if trimmed.isdigit():
        return max(0, int(trimmed))

    try:
        target = parsedate_to_datetime(trimmed)
    except (TypeError, ValueError):
        return None

    if target.tzinfo is None:
        target = target.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    delta = (target - current).total_seconds()
    return max(0, math.ceil(delta))


def create_api_error(
    status: int,
    payload: Any,
    headers: Mapping[str, str] | None = None,
) -> DataForStartupsError:
    code: str | None = None
    message: str | None = None
    checkout_url: str | None = None

    if isinstance(payload, dict):
        if isinstance(payload.get("error"), str):
            code = payload["error"]
        if isinstance(payload.get("message"), str):
            message = payload["message"]
        if isinstance(payload.get("checkout_url"), str):
            checkout_url = payload["checkout_url"]

    safe_message = message or f"DataForStartups API request failed with status {status}."

    if status in (401, 403):
        return AuthenticationError(safe_message, status=status, code=code)
    if status == 402:
        return PaymentRequiredError(safe_message, checkout_url=checkout_url)
    if status == 429:
        retry_after = None
        if headers is not None:
            retry_after = parse_retry_after_seconds(
                headers.get("retry-after") or headers.get("Retry-After")
            )
        return RateLimitError(safe_message, retry_after_seconds=retry_after)
    if status == 404:
        return NotFoundError(safe_message)
    if status == 400:
        return InvalidRequestError(safe_message, code=code or "invalid_request")

    return DataForStartupsError(safe_message, status=status, code=code or "api_error")
