import argparse
import asyncio
import csv
import logging
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg

from hotel_booking.db import get_database_url

LOGGER: logging.Logger = logging.getLogger(__name__)
CSV_COLUMNS: tuple[str, ...] = ('full_name', 'email', 'phone')
IMPORT_GUESTS_SQL: str = files('hotel_booking.repositories').joinpath('queries/import_guests.sql').read_text('utf-8')


@dataclass(frozen=True, slots=True)
class ImportResult:
    """Outcome of one CSV batch."""

    batch_id: UUID
    """Identifier of the batch in the error journal."""
    staged_rows: int
    """Rows read from the file."""
    imported_rows: int
    """Rows inserted into ``guests``."""
    rejected_rows: int
    """Rows recorded in ``guest_import_errors``."""


def read_rows(path: Path) -> list[tuple[int | str, ...]]:
    """Read numbered guest rows, including files saved by Excel with a byte order mark."""
    with path.open(newline='', encoding='utf-8-sig') as source:
        reader = csv.DictReader(source)
        missing = set(CSV_COLUMNS) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f'CSV is missing columns: {", ".join(sorted(missing))}')
        return [
            (line_number, *((row[column] or '').strip() for column in CSV_COLUMNS))
            for line_number, row in enumerate(reader, start=1)
        ]


async def import_guests(*, connection: asyncpg.Connection, rows: list[tuple[int | str, ...]]) -> ImportResult:
    """Copy the rows into a staging table, then load the valid ones and journal the rest in one transaction."""
    batch_id = uuid4()
    async with connection.transaction():
        await connection.execute(
            """
            CREATE TEMP TABLE guest_import_staging (line_number BIGINT, full_name TEXT, email TEXT, phone TEXT)
            ON COMMIT DROP
            """
        )
        await connection.copy_records_to_table(
            'guest_import_staging', records=rows, columns=['line_number', *CSV_COLUMNS]
        )
        counts = await connection.fetchrow(IMPORT_GUESTS_SQL, batch_id)
    return ImportResult(
        batch_id=batch_id,
        staged_rows=counts['staged_rows'],
        imported_rows=counts['imported_rows'],
        rejected_rows=counts['rejected_rows'],
    )


async def _run(rows: list[tuple[int | str, ...]]) -> None:
    connection = await asyncpg.connect(get_database_url())
    try:
        result = await import_guests(connection=connection, rows=rows)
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
    parser.add_argument('csv_path', type=Path, help='UTF-8 CSV file with full_name, email and phone columns')
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        rows = read_rows(arguments.csv_path)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    asyncio.run(_run(rows))


if __name__ == '__main__':
    main()
