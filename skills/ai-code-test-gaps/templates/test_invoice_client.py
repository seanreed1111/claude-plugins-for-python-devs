"""Tests that catch the gaps in invoice_client_before.py and pass on invoice_client.py.

Copy to src/<pkg>/tests/test_invoice_client.py (tests live beside the code; see the pytest
skill). Each test names the gap (by its number in SKILL.md) it guards. Checked with
pytest 9.2.0, anyio 4.16.0, httpx2 2.18.1 and hypothesis 6.173.0.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx2
import pytest
from hypothesis import given
from hypothesis import strategies as st

from yourpkg.invoice_client import (
    InvoiceNotFoundError,
    Line,
    UpstreamError,
    fetch_invoice,
    invoice_total,
    is_overdue,
    pay_invoice,
)

Handler = Callable[[httpx2.Request], httpx2.Response]


class Upstream:
    """In-memory fake at the HTTP boundary: answers from a script and records every request.

    The client under test is a real httpx2.AsyncClient, so a wrong argument fails here the way
    it would in production (gaps 2 and 3); only the transport is fake.
    """

    def __init__(self, *responses: httpx2.Response | Exception) -> None:
        self.responses = list(responses)
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        answer = self.responses.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def client(self) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(
            base_url="https://billing.test", transport=httpx2.MockTransport(self)
        )


def timeout() -> httpx2.ConnectTimeout:
    return httpx2.ConnectTimeout("timed out")


# --- fetch_invoice -----------------------------------------------------------------------


@pytest.mark.anyio
async def test_fetch_invoice_returns_the_invoice_body() -> None:
    upstream = Upstream(
        httpx2.Response(200, json={"invoice": {"id": "inv_1", "total": "42.00"}})
    )

    async with upstream.client() as client:
        invoice = await fetch_invoice(client, "inv_1")

    assert invoice == {"id": "inv_1", "total": "42.00"}
    assert upstream.requests[0].url.path == "/invoices/inv_1"


@pytest.mark.anyio
async def test_fetch_invoice_raises_not_found_on_404() -> (
    None
):  # gap 5: None for two meanings
    upstream = Upstream(httpx2.Response(404, json={"error": "no such invoice"}))

    async with upstream.client() as client:
        with pytest.raises(InvoiceNotFoundError):
            await fetch_invoice(client, "inv_1")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("answer", "retryable"),
    [
        pytest.param(httpx2.Response(503), True, id="503"),
        pytest.param(httpx2.Response(400), False, id="400"),
        pytest.param(timeout(), True, id="timeout"),
    ],
)
async def test_fetch_invoice_reports_upstream_failures(  # gap 5: swallowed errors
    answer: httpx2.Response | Exception, retryable: bool
) -> None:
    upstream = Upstream(answer)

    async with upstream.client() as client:
        with pytest.raises(UpstreamError) as excinfo:
            await fetch_invoice(client, "inv_1")

    assert excinfo.value.retryable is retryable
    assert "/invoices/inv_1" in str(excinfo.value)  # the error names what failed


@pytest.mark.anyio
@pytest.mark.parametrize(
    "invoice_id",
    [
        pytest.param("../admin", id="traversal"),
        pytest.param("inv_1/../../users", id="nested-traversal"),
        pytest.param("", id="empty"),
        pytest.param("inv_" + "a" * 33, id="too-long"),
    ],
)
async def test_fetch_invoice_rejects_bad_ids_without_calling_upstream(  # gaps 4 and 9
    invoice_id: str,
) -> None:
    upstream = Upstream()

    async with upstream.client() as client:
        with pytest.raises(ValueError, match="invalid invoice id"):
            await fetch_invoice(client, invoice_id)

    assert upstream.requests == []


# --- invoice_total -------------------------------------------------------------------------


def test_invoice_total_of_no_lines_is_zero() -> None:  # gap 4: empty input
    assert invoice_total([]) == Decimal("0.00")


def test_invoice_total_rounds_half_up_to_the_cent() -> None:  # gap 8: rounding rule
    assert invoice_total([Line(Decimal("0.125"), 1)]) == Decimal("0.13")


cents = st.integers(min_value=0, max_value=10_000_000)
lines = st.lists(
    st.tuples(cents, st.integers(min_value=1, max_value=1_000)), max_size=50
)


@given(lines)
def test_invoice_total_matches_integer_cents(
    raw: list[tuple[int, int]],
) -> None:  # gaps 1, 8
    # The oracle is independent of the code: plain integer arithmetic in cents.
    expected_cents = sum(price * qty for price, qty in raw)

    total = invoice_total([Line(Decimal(price) / 100, qty) for price, qty in raw])

    assert isinstance(total, Decimal)
    assert total * 100 == expected_cents


# --- pay_invoice ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_pay_invoice_retries_transient_failures_with_one_idempotency_key() -> (
    None
):  # 6
    upstream = Upstream(
        timeout(), httpx2.Response(503), httpx2.Response(201, json={"id": "pay_1"})
    )

    async with upstream.client() as client:
        payment = await pay_invoice(
            client, "inv_1", Decimal("42.00"), idempotency_key="k-1"
        )

    assert payment == {"id": "pay_1"}
    assert len(upstream.requests) == 3  # gap 11: count the calls
    assert {r.headers["Idempotency-Key"] for r in upstream.requests} == {"k-1"}
    assert json.loads(upstream.requests[0].content) == {"amount": "42.00"}


@pytest.mark.anyio
async def test_pay_invoice_does_not_retry_a_client_error() -> None:  # gap 6
    upstream = Upstream(httpx2.Response(400, json={"error": "amount"}))

    async with upstream.client() as client:
        with pytest.raises(UpstreamError) as excinfo:
            await pay_invoice(client, "inv_1", Decimal("42.00"), idempotency_key="k-1")

    assert not excinfo.value.retryable
    assert len(upstream.requests) == 1


@pytest.mark.anyio
async def test_pay_invoice_never_reports_success_after_failing() -> None:  # gap 5
    upstream = Upstream(
        httpx2.Response(503), httpx2.Response(503), httpx2.Response(503)
    )

    async with upstream.client() as client:
        with pytest.raises(UpstreamError):
            await pay_invoice(client, "inv_1", Decimal("42.00"), idempotency_key="k-1")

    assert len(upstream.requests) == 3


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("attempts", "calls"),
    [pytest.param(1, 1, id="one"), pytest.param(2, 2, id="two")],
)
async def test_pay_invoice_makes_exactly_the_attempts_asked_for(  # gaps 4 and 11
    attempts: int, calls: int
) -> None:
    upstream = Upstream(*[httpx2.Response(503) for _ in range(calls)])

    async with upstream.client() as client:
        with pytest.raises(UpstreamError):
            await pay_invoice(
                client, "inv_1", Decimal(1), idempotency_key="k-1", attempts=attempts
            )

    assert len(upstream.requests) == calls


@pytest.mark.anyio
async def test_pay_invoice_rejects_zero_attempts() -> None:  # gap 4
    async with Upstream().client() as client:
        with pytest.raises(ValueError, match="attempts"):
            await pay_invoice(
                client, "inv_1", Decimal(1), idempotency_key="k-1", attempts=0
            )


# --- is_overdue ----------------------------------------------------------------------------

NEW_YORK = ZoneInfo("America/New_York")


def test_is_overdue_compares_instants_across_time_zones() -> None:  # gap 8
    due = datetime(2026, 3, 8, 7, 0, tzinfo=UTC)  # 02:00 in New York, the DST change
    now = datetime(2026, 3, 8, 3, 30, tzinfo=NEW_YORK)  # 07:30 UTC

    assert is_overdue(due, now=now)


def test_is_overdue_rejects_naive_datetimes() -> None:  # gap 8
    with pytest.raises(ValueError, match="timezone-aware"):
        is_overdue(datetime(2026, 1, 1), now=datetime(2026, 1, 2, tzinfo=UTC))
