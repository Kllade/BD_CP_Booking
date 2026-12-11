import argparse
import asyncio
import csv
import logging
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import asyncpg

from hotel_booking.db import get_database_url
from hotel_booking.sql_paths import sql_dir

LOGGER: logging.Logger = logging.getLogger(__name__)

STAGING_COLUMNS: tuple[str, ...] = ('full_name', 'email', 'phone')


@dataclass(frozen=True, slots=True)
class ImportResult:
    """Outcome of one CSV batch."""

    batch_id: str
    """Identifier shared by the accepted rows and the error log entries."""
    staged_rows: int
    """Rows read from the file."""
    imported_rows: int
    """Rows inserted into ``guests``."""
    rejected_rows: int
    """Rows recorded in ``guest_import_errors``."""


def read_rows(path: Path) -> list[tuple[str | None, ...]]:
    """Read the CSV file into tuples matching ``STAGING_COLUMNS``."""
    with path.open(newline='', encoding='utf-8') as source:
        reader = csv.DictReader(source)
        missing = set(STAGING_COLUMNS) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f'CSV is missing columns: {", ".join(sorted(missing))}')
        return [tuple(row.get(column) for column in STAGING_COLUMNS) for row in reader]


async def load(*, connection: asyncpg.Connection, rows: list[tuple[str | None, ...]]) -> ImportResult:
    """Copy rows into a staging table and validate them in one transaction."""
    batch_id = str(uuid4())
    async with connection.transaction():
        await connection.execute("SELECT set_config('app.import_batch_id', $1, true)", batch_id)
        await connection.execute(
            'CREATE TEMP TABLE guest_import_staging (full_name TEXT, email TEXT, phone TEXT) ON COMMIT DROP'
        )
        await connection.copy_records_to_table('guest_import_staging', records=rows, columns=list(STAGING_COLUMNS))
        script = (sql_dir() / 'import' / 'load_guests.sql').read_text(encoding='utf-8')
        row = await connection.fetchrow(script)
    return ImportResult(
        batch_id=batch_id,
        staged_rows=row['staged_rows'],
        imported_rows=row['imported_rows'],
        rejected_rows=row['rejected_rows'],
    )


async def _run(path: Path) -> None:
    connection = await asyncpg.connect(get_database_url())
    try:
        result = await load(connection=connection, rows=read_rows(path))
    finally:
        await connection.close()
    LOGGER.info(
        'Batch %s: staged %d, imported %d, rejected %d',
        result.batch_id,
        result.staged_rows,
        result.imported_rows,
        result.rejected_rows,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description='Load guests from a CSV file with validation')
    parser.add_argument('csv_path', type=Path, help='CSV file with full_name, email and phone columns')
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_run(arguments.csv_path))


if __name__ == '__main__':
    main()
