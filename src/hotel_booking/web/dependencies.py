from collections.abc import AsyncIterator
from typing import Annotated, cast

import asyncpg
from fastapi import Depends, Path, Query, Request

from hotel_booking.domain import Page


async def get_pool(request: Request) -> asyncpg.Pool:
    return cast(asyncpg.Pool, request.app.state.pool)


Pool = Annotated[asyncpg.Pool, Depends(get_pool)]


async def get_connection(pool: Pool) -> AsyncIterator[asyncpg.Connection]:
    async with pool.acquire() as connection:
        yield connection


Connection = Annotated[asyncpg.Connection, Depends(get_connection)]
PathId = Annotated[int, Path(ge=1, le=9223372036854775807)]


def get_page(
    limit: Annotated[int, Query(ge=1, le=500, description='Сколько записей вернуть.')] = 100,
    offset: Annotated[int, Query(ge=0, le=2147483647, description='Сколько записей пропустить.')] = 0,
) -> Page:
    return Page(limit=limit, offset=offset)


Pagination = Annotated[Page, Depends(get_page)]
