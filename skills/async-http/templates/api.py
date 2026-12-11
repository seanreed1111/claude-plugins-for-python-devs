"""Async FastAPI app that calls an upstream API through one shared httpx.AsyncClient.

Copy to src/<pkg>/api.py and rename yourpkg. Checked with fastapi 0.167.0 and httpx 0.29.0.
"""

from collections.abc import AsyncGenerator
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel

# Always set timeouts: 10 s overall, 5 s to connect. httpx's default is 5 s for each.
UPSTREAM_TIMEOUT = httpx.Timeout(10.0, connect=5.0)


def upstream_base_url() -> str:
    # In a real project, read this from the Settings object instead.
    return "https://api.github.com"


async def http_client(
    base_url: Annotated[str, Depends(upstream_base_url, scope="lifespan")],
) -> AsyncGenerator[httpx.AsyncClient]:
    # Created once at startup, closed at shutdown; every request reuses its connection pool.
    async with httpx.AsyncClient(base_url=base_url, timeout=UPSTREAM_TIMEOUT) as client:
        yield client


HttpClient = Annotated[httpx.AsyncClient, Depends(http_client, scope="lifespan")]


class Release(BaseModel):
    tag_name: str


app = FastAPI()


@app.get("/version")
async def read_version(client: HttpClient) -> Release:
    try:
        response = await client.get("/repos/fastapi/fastapi/releases/latest")
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            f"Upstream returned {exc.response.status_code}",
        ) from exc
    except httpx.RequestError as exc:  # timeouts, DNS and connection errors
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Upstream unreachable"
        ) from exc
    return Release.model_validate(response.json())
