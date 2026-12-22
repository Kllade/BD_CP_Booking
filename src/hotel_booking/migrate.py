import argparse
import asyncio
import logging
import os
from importlib.resources import files
from importlib.resources.abc import Traversable

import asyncpg

from hotel_booking.db import get_database_url

LOGGER: logging.Logger = logging.getLogger(__name__)
MIGRATIONS: Traversable = files('hotel_booking').joinpath('migrations')
APP_ROLE: str = 'hotel_app'


def list_migrations() -> list[Traversable]:
    return sorted((item for item in MIGRATIONS.iterdir() if item.name.endswith('.sql')), key=lambda item: item.name)


async def apply_migrations(*, connection: asyncpg.Connection, target: str | None = None) -> list[str]:
    """Apply pending migrations in name order, each in its own transaction."""
    await connection.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp()
        )
        """
    )
    applied: list[str] = []
    for migration in list_migrations():
        version = migration.name.removesuffix('.sql')
        if target is not None and version > target:
            break
        async with connection.transaction():
            await connection.execute('LOCK TABLE schema_migrations IN SHARE ROW EXCLUSIVE MODE')
            versions = {row['version'] for row in await connection.fetch('SELECT version FROM schema_migrations')}
            # Existing installations already have the objects of the consolidated schema.
            if version == '001_schema' and '001_initial' in versions:
                if '006_query_indexes' not in versions:
                    raise RuntimeError('Сначала завершите старые миграции до 006_query_indexes включительно')
                continue
            if version in versions:
                continue
            await connection.execute(migration.read_text('utf-8'))
            await connection.execute('INSERT INTO schema_migrations (version) VALUES ($1)', version)
        applied.append(version)
    return applied


async def set_app_password(*, connection: asyncpg.Connection, password: str) -> None:
    """Allow the application role to log in once the role migration has created it."""
    statement = await connection.fetchval(
        "SELECT format('ALTER ROLE %I WITH LOGIN PASSWORD %L', rolname, $2::text) FROM pg_roles WHERE rolname = $1",
        APP_ROLE,
        password,
    )
    if statement is not None:
        await connection.execute(statement)


async def _migrate(target: str | None) -> None:
    connection = await asyncpg.connect(get_database_url())
    try:
        for version in await apply_migrations(connection=connection, target=target):
            LOGGER.info('Applied migration %s', version)
        password = os.environ.get('APP_DB_PASSWORD')
        if password:
            await set_app_password(connection=connection, password=password)
    finally:
        await connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description='Apply database migrations as the database owner.')
    parser.add_argument('target', nargs='?', help='last migration to apply, for example 002_room_history')
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_migrate(arguments.target))
