"""An AI-written invoice client with the gaps the ai-code-test-gaps skill looks for.

Every function here passes a mock-based test, and every one is wrong. The comments name the gap
by its number in SKILL.md; invoice_client.py is the fixed version, and test_invoice_client.py
fails against this file and passes against that one.
"""

from datetime import datetime

import httpx2


async def fetch_invoice(client: httpx2.AsyncClient, invoice_id: str) -> dict | None:
    try:
        # Gap 3: httpx2 has no `retries` argument, so this raises TypeError on every real call.
        # Gap 9: the id goes into the path unchecked, so "../admin" reaches another endpoint.
        response = await client.get(f"/invoices/{invoice_id}", retries=3)
        # Gap 5: no raise_for_status(), so a 404 or 500 body is parsed as an invoice.
        return response.json()["invoice"]
    except Exception:
        # Gap 5: every failure, including the TypeError above, becomes None, the same value
        # a caller would read as "no such invoice".
        return None


def invoice_total(lines: list[dict]) -> float:
    # Gap 8: float money; the result is a float that only looks like cents.
    return round(sum(line["amount"] * line["qty"] for line in lines), 2)


async def pay_invoice(
    client: httpx2.AsyncClient, invoice_id: str, amount: float
) -> dict:
    for _ in range(3):
        try:
            # Gap 6: retries a POST with no idempotency key, so a timeout after the server
            # took the payment charges the customer twice.
            response = await client.post(
                f"/invoices/{invoice_id}/payments", json={"amount": amount}
            )
            response.raise_for_status()
            return response.json()
        except httpx2.HTTPError:
            # Gap 6: also retries a 400, which will never succeed.
            continue
    # Gap 5: reports success after every attempt failed.
    return {"status": "paid"}


def is_overdue(due: datetime) -> bool:
    # Gap 8: naive local time; wrong across time zones and raises TypeError for an aware `due`.
    return datetime.now() > due
