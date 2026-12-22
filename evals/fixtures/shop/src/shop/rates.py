"""Fetch exchange rates from the rates service."""

from decimal import Decimal

import httpx2

from shop.settings import Settings


class RateError(RuntimeError):
    """The rates service failed or answered with something unusable."""


async def fetch_rate(
    client: httpx2.AsyncClient, settings: Settings, currency: str
) -> Decimal:
    """The rate from USD to `currency`, from GET {rates_url}/v1/rates/{currency}."""
    response = await client.get(
        f"{settings.rates_url}/v1/rates/{currency}",
        headers={
            "Authorization": f"Bearer {settings.rates_api_key.get_secret_value()}"
        },
        timeout=settings.timeout_s,
    )
    if response.status_code != 200:
        raise RateError(f"rates service answered {response.status_code} for {currency}")
    body = response.json()
    if "rate" not in body:
        raise RateError(f"no rate in the answer for {currency}")
    return Decimal(str(body["rate"]))
