from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import math
from typing import Any, Mapping

from pydantic import TypeAdapter, ValidationError

_DATETIME = TypeAdapter(datetime)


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
    """HTTP 402. `code` tells `payment_required` from `row_limit_reached`.

    `checkout_url` is where to upgrade, if that helps. `resets_at` is when you get
    new rows, if you used those of this month.
    """

    def __init__(
        self,
        message: str,
        checkout_url: str | None = None,
        code: str | None = None,
        resets_at: datetime | None = None,
    ) -> None:
        super().__init__(message=message, status=402, code=code or "payment_required")
        self.checkout_url = checkout_url
        self.resets_at = resets_at


class RateLimitError(DataForStartupsError):
    def __init__(
        self,
        message: str,
        retry_after_seconds: int | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message=message, status=429, code=code or "rate_limited")
        self.retry_after_seconds = retry_after_seconds


class NotFoundError(DataForStartupsError):
    def __init__(self, message: str, code: str | None = None) -> None:
        super().__init__(message=message, status=404, code=code or "not_found")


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


def _parse_datetime(value: Any) -> datetime | None:
    try:
        return _DATETIME.validate_python(value)
    except ValidationError:
        return None


def create_api_error(
    status: int,
    payload: Any,
    headers: Mapping[str, str] | None = None,
) -> DataForStartupsError:
    code: str | None = None
    message: str | None = None
    checkout_url: str | None = None
    resets_at: datetime | None = None

    if isinstance(payload, dict):
        if isinstance(payload.get("error"), str):
            code = payload["error"]
        if isinstance(payload.get("message"), str):
            message = payload["message"]
        if isinstance(payload.get("checkout_url"), str):
            checkout_url = payload["checkout_url"]
        resets_at = _parse_datetime(payload.get("resets_at"))

    safe_message = message or f"DataForStartups API request failed with status {status}."

    if status in (401, 403):
        return AuthenticationError(safe_message, status=status, code=code)
    if status == 402:
        return PaymentRequiredError(
            safe_message,
            checkout_url=checkout_url,
            code=code,
            resets_at=resets_at,
        )
    if status == 429:
        retry_after = None
        if headers is not None:
            retry_after = parse_retry_after_seconds(
                headers.get("retry-after") or headers.get("Retry-After")
            )
        return RateLimitError(safe_message, retry_after_seconds=retry_after, code=code)
    if status == 404:
        return NotFoundError(safe_message, code=code)
    if status == 400:
        return InvalidRequestError(safe_message, code=code or "invalid_request")

    return DataForStartupsError(safe_message, status=status, code=code or "api_error")
