"""The fixed invoice client: the version of invoice_client_before.py that the review suggests.

Copy to src/<pkg>/invoice_client.py. Checked with httpx2 2.18.1 on Python 3.12+.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

import httpx2

CENT = Decimal("0.01")
INVOICE_ID = re.compile(r"inv_[A-Za-z0-9]{1,32}")
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class InvoiceNotFoundError(Exception):
    """The upstream answered 404: the invoice does not exist."""


class UpstreamError(Exception):
    """The upstream failed; `retryable` says whether trying again can help."""

    def __init__(self, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class Line:
    amount: Decimal
    qty: int


def _check_id(invoice_id: str) -> str:
    if not INVOICE_ID.fullmatch(invoice_id):
        raise ValueError(f"invalid invoice id: {invoice_id!r}")
    return invoice_id


async def fetch_invoice(client: httpx2.AsyncClient, invoice_id: str) -> dict:
    """Return the invoice, or raise InvoiceNotFoundError or UpstreamError. Never returns None."""
    path = f"/invoices/{_check_id(invoice_id)}"
    try:
        response = await client.get(path)
    except httpx2.RequestError as exc:
        raise UpstreamError(f"GET {path} failed: {exc!r}", retryable=True) from exc
    if response.status_code == 404:
        raise InvoiceNotFoundError(invoice_id)
    if response.is_error:
        raise UpstreamError(
            f"GET {path} returned {response.status_code}",
            retryable=response.status_code in RETRYABLE_STATUS,
        )
    return response.json()["invoice"]


def invoice_total(lines: Sequence[Line]) -> Decimal:
    """Sum of amount * qty, rounded half up to the cent."""
    total = sum((line.amount * line.qty for line in lines), Decimal(0))
    return total.quantize(CENT, rounding=ROUND_HALF_UP)


async def pay_invoice(
    client: httpx2.AsyncClient,
    invoice_id: str,
    amount: Decimal,
    *,
    idempotency_key: str,
    attempts: int = 3,
) -> dict:
    """Pay once, retrying only transient failures, always with the same idempotency key."""
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    path = f"/invoices/{_check_id(invoice_id)}/payments"
    headers = {"Idempotency-Key": idempotency_key}
    for attempt in range(1, attempts + 1):
        try:
            response = await client.post(
                path, json={"amount": str(amount)}, headers=headers
            )
        except httpx2.RequestError as exc:
            error = UpstreamError(f"POST {path} failed: {exc!r}", retryable=True)
            error.__cause__ = exc
        else:
            if response.is_success:
                return response.json()
            error = UpstreamError(
                f"POST {path} returned {response.status_code}",
                retryable=response.status_code in RETRYABLE_STATUS,
            )
        if not error.retryable or attempt == attempts:
            raise error
    raise AssertionError("unreachable")  # the loop always returns or raises


def is_overdue(due: datetime, *, now: datetime) -> bool:
    """Compare two aware datetimes; the caller passes the clock, so tests need no patching."""
    if due.tzinfo is None or now.tzinfo is None:
        raise ValueError("due and now must be timezone-aware")
    return now > due
