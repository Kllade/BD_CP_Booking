import asyncio
import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

import asyncpg

from hotel_booking.db import get_database_url
from hotel_booking.sql_paths import sql_dir

LOGGER: logging.Logger = logging.getLogger(__name__)

LOCK_KEY: int = 0x686F74656C  # 'hotel' as an advisory lock key


@dataclass(frozen=True, slots=True)
class Migration:
    """One numbered schema migration file."""

    version: str
    """File name without the extension, for example ``001_rooms_commissioned_on``."""
    path: Path
    """Location of the SQL script."""
    checksum: str
    """SHA-256 of the script, used to detect edits to an applied migration."""


def discover(directory: Path | None = None) -> list[Migration]:
    """Return migrations ordered by their numeric prefix."""
    source = directory or sql_dir() / 'migrations'
    migrations = [
        Migration(
            version=path.stem,
            path=path,
            checksum=hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        for path in sorted(source.glob('[0-9][0-9][0-9]_*.sql'))
    ]
    return migrations


def _without_transaction(sql: str) -> str:
    """Drop the script's own BEGIN/COMMIT so the runner controls the transaction."""
    lines = [line for line in sql.splitlines() if line.strip().upper() not in {'BEGIN;', 'COMMIT;'}]
    return '\n'.join(lines)


async def apply(*, connection: asyncpg.Connection, directory: Path | None = None) -> list[str]:
    """Apply pending migrations and return the versions that were executed."""
    await connection.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            checksum TEXT NOT NULL,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp()
        )
        """
    )
    applied = {
        row['version']: row['checksum']
        for row in await connection.fetch('SELECT version, checksum FROM schema_migrations')
    }
    executed: list[str] = []
    for migration in discover(directory):
        known = applied.get(migration.version)
        if known is not None:
            if known != migration.checksum:
                raise RuntimeError(f'Migration {migration.version} was modified after it was applied')
            continue
        script = _without_transaction(migration.path.read_text(encoding='utf-8'))
        async with connection.transaction():
            await connection.execute(script)
            await connection.execute(
                'INSERT INTO schema_migrations (version, checksum) VALUES ($1, $2)',
                migration.version,
                migration.checksum,
            )
        LOGGER.info('Applied migration %s', migration.version)
        executed.append(migration.version)
    return executed


async def _run() -> None:
    connection = await asyncpg.connect(get_database_url())
    try:
        await connection.execute('SELECT pg_advisory_lock($1)', LOCK_KEY)
        try:
            executed = await apply(connection=connection)
        finally:
            await connection.execute('SELECT pg_advisory_unlock($1)', LOCK_KEY)
    finally:
        await connection.close()
    LOGGER.info('Migrations applied: %s', ', '.join(executed) if executed else 'none')


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_run())


if __name__ == '__main__':
    main()
