import asyncio
from pathlib import Path

import asyncpg
import httpx
import pytest

from hotel_booking.import_guests import ImportResult, import_guests, read_rows
from tests_functional.support import TestDatabase

EXAMPLE_CSV: Path = Path(__file__).resolve().parents[1] / 'sql' / 'guests_example.csv'


def test_import_accepts_valid_rows_and_journals_the_rest(*, api: httpx.Client, database: TestDatabase) -> None:
    result = _import(dsn=database.app_dsn, path=EXAMPLE_CSV)

    assert (result.staged_rows, result.imported_rows, result.rejected_rows) == (7, 2, 5)
    assert api.get('/api/v1/guests/4').json() == {
        'id': 4,
        'full_name': 'Дарья Соколова',
        'email': 'darya@example.org',
        'phone': '+79001234567',
    }
    assert database.fetch(query='SELECT email, phone FROM guests WHERE id > 4') == [
        {'email': 'pavel@example.org', 'phone': None}
    ]
    assert database.fetch(
        query=f"SELECT line_number, reason FROM guest_import_errors WHERE batch_id = '{result.batch_id}' ORDER BY id"
    ) == [
        {'line_number': 3, 'reason': 'empty_full_name'},
        {'line_number': 4, 'reason': 'invalid_email'},
        {'line_number': 5, 'reason': 'invalid_phone'},
        {'line_number': 6, 'reason': 'duplicate_in_file'},
        {'line_number': 7, 'reason': 'duplicate_email'},
    ]


def test_invalid_row_does_not_block_the_corrected_one(*, database: TestDatabase, tmp_path: Path) -> None:
    source = tmp_path / 'corrected.csv'
    source.write_text(
        'full_name,email,phone\nОльга Лис,olga@example.org,8-900\nОльга Лис,olga@example.org,+79001234567\n',
        encoding='utf-8',
    )

    result = _import(dsn=database.app_dsn, path=source)

    assert (result.imported_rows, result.rejected_rows) == (1, 1)
    assert database.fetch(query="SELECT phone FROM guests WHERE email = 'olga@example.org'") == [
        {'phone': '+79001234567'}
    ]
    assert database.fetch(query='SELECT line_number, reason FROM guest_import_errors') == [
        {'line_number': 1, 'reason': 'invalid_phone'}
    ]


def test_repeated_import_adds_no_duplicates(database: TestDatabase) -> None:
    _import(dsn=database.app_dsn, path=EXAMPLE_CSV)

    repeated = _import(dsn=database.app_dsn, path=EXAMPLE_CSV)

    assert (repeated.imported_rows, repeated.rejected_rows) == (0, 7)
    assert database.fetch(query='SELECT count(*) AS n FROM guests') == [{'n': 5}]


def test_failed_import_leaves_neither_guests_nor_journal(database: TestDatabase) -> None:
    database.execute("""
        CREATE FUNCTION fail_test_import() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'intentional import failure';
        END;
        $$;
        CREATE TRIGGER fail_test_import BEFORE INSERT ON guests
        FOR EACH ROW WHEN (NEW.email = 'pavel@example.org') EXECUTE FUNCTION fail_test_import();
    """)

    with pytest.raises(asyncpg.RaiseError, match='intentional import failure'):
        _import(dsn=database.app_dsn, path=EXAMPLE_CSV)

    assert database.fetch(query='SELECT count(*) AS n FROM guests') == [{'n': 3}]
    assert database.fetch(query='SELECT count(*) AS n FROM guest_import_errors') == [{'n': 0}]


def test_file_saved_by_excel_is_readable(tmp_path: Path) -> None:
    source = tmp_path / 'excel.csv'
    source.write_text('full_name,email,phone\r\n Анна , a@example.org ,\r\n', encoding='utf-8-sig')

    assert read_rows(source) == [(1, 'Анна', 'a@example.org', '')]


def test_file_without_required_columns_is_rejected(tmp_path: Path) -> None:
    source = tmp_path / 'broken.csv'
    source.write_text('name,mail\nГость,guest@example.org\n', encoding='utf-8')

    with pytest.raises(ValueError, match='CSV is missing columns: email, full_name, phone'):
        read_rows(source)


def _import(*, dsn: str, path: Path) -> ImportResult:
    async def run() -> ImportResult:
        connection = await asyncpg.connect(dsn)
        try:
            return await import_guests(connection=connection, rows=read_rows(path))
        finally:
            await connection.close()

    return asyncio.run(run())
