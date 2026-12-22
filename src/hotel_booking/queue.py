import asyncio

import asyncpg
from pgqueuer import AsyncpgDriver, Queries

from hotel_booking.db import get_database_url

QUEUE_TABLES: tuple[str, ...] = ('pgqueuer', 'pgqueuer_log', 'pgqueuer_statistics', 'pgqueuer_schedules')


async def enqueue(*, connection: asyncpg.Connection, entrypoint: str, payload: bytes) -> None:
    await Queries(AsyncpgDriver(connection)).enqueue(entrypoint, payload)


async def _install() -> None:
    connection = await asyncpg.connect(get_database_url())
    try:
        queries = Queries(AsyncpgDriver(connection))
        async with connection.transaction():
            if not await queries.schema_is_installed():
                await queries.install()
            await queries.verify_schema()
            await _grant_queue_access(connection)
    finally:
        await connection.close()


async def _grant_queue_access(connection: asyncpg.Connection) -> None:
    """Let the application role process jobs in tables created by the database owner."""
    tables = ', '.join(QUEUE_TABLES)
    sequences = ', '.join(f'{table}_id_seq' for table in QUEUE_TABLES)
    await connection.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON {tables} TO hotel_app')
    await connection.execute(f'GRANT USAGE ON SEQUENCE {sequences} TO hotel_app')


def initialize() -> None:
    asyncio.run(_install())
