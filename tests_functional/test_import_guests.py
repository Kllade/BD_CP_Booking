import asyncio
import csv
from pathlib import Path

import asyncpg
import pytest

from hotel_booking.import_guests import ImportResult, load, read_rows
from tests_functional.support import TestDatabase


def _write_csv(path: Path, rows: list[dict[str, str]]) -> Path:
    with path.open('w', newline='', encoding='utf-8') as target:
        writer = csv.DictWriter(target, fieldnames=['full_name', 'email', 'phone'])
        writer.writeheader()
        writer.writerows(rows)
    return path


def _run_import(*, database: TestDatabase, path: Path) -> ImportResult:
    async def run() -> ImportResult:
        connection = await asyncpg.connect(database.dsn)
        try:
            return await load(connection=connection, rows=read_rows(path))
        finally:
            await connection.close()

    return asyncio.run(run())


def test_import_accepts_valid_rows_and_logs_rejections(*, database: TestDatabase, tmp_path: Path) -> None:
    source = _write_csv(
        tmp_path / 'guests.csv',
        [
            {'full_name': 'Новый Гость', 'email': 'New.Guest@Example.org', 'phone': '+79001234567'},
            {'full_name': 'Без Телефона', 'email': 'no-phone@example.org', 'phone': ''},
            {'full_name': '', 'email': 'no-name@example.org', 'phone': ''},
            {'full_name': 'Плохой Телефон', 'email': 'bad-phone@example.org', 'phone': '123'},
            {'full_name': 'Повтор', 'email': 'new.guest@example.org', 'phone': ''},
            {'full_name': 'Уже Есть', 'email': 'anna@example.org', 'phone': ''},
        ],
    )

    result = _run_import(database=database, path=source)

    assert (result.staged_rows, result.imported_rows, result.rejected_rows) == (6, 2, 4)
    assert database.fetch('SELECT email FROM guests WHERE id > 3 ORDER BY email') == [
        {'email': 'new.guest@example.org'},
        {'email': 'no-phone@example.org'},
    ]
    assert database.fetch(
        f"SELECT line_number, reason FROM guest_import_errors WHERE batch_id = '{result.batch_id}' ORDER BY line_number"
    ) == [
        {'line_number': 3, 'reason': 'empty_full_name'},
        {'line_number': 4, 'reason': 'invalid_phone'},
        {'line_number': 5, 'reason': 'duplicate_in_file'},
        {'line_number': 6, 'reason': 'duplicate_email'},
    ]


def test_import_rejects_a_file_without_required_columns(*, tmp_path: Path) -> None:
    source = tmp_path / 'broken.csv'
    source.write_text('name,mail\nГость,guest@example.org\n', encoding='utf-8')

    with pytest.raises(ValueError, match='CSV is missing columns'):
        read_rows(source)
