import asyncio

import asyncpg
import httpx
import pytest

from tests_functional.support import TestDatabase

API: str = '/api/v1'


@pytest.mark.parametrize(
    ('actor_sql', 'changed_by'),
    [
        pytest.param('', None, id='without-employee'),
        pytest.param("SELECT set_config('app.staff_id', '5', true);", 5, id='employee-from-transaction'),
    ],
)
def test_direct_status_update_is_journaled(*, database: TestDatabase, actor_sql: str, changed_by: int | None) -> None:
    database.execute(f"BEGIN; {actor_sql} UPDATE bookings SET status = 'confirmed' WHERE id = 4; COMMIT;")

    assert database.fetch(
        query="""
        SELECT previous_status, new_status, changed_by
        FROM booking_status_history
        WHERE booking_id = 4
        ORDER BY id
        """
    ) == [
        {'previous_status': None, 'new_status': 'pending', 'changed_by': None},
        {'previous_status': 'pending', 'new_status': 'confirmed', 'changed_by': changed_by},
    ]


def test_staff_actions_are_audited_with_employee_and_application_role(
    *, api: httpx.Client, database: TestDatabase
) -> None:
    response = api.post(f'{API}/bookings/2/payments', json={'amount': '1000.00', 'method': 'cash', 'staff_id': 1})
    assert response.status_code == 201

    assert database.fetch(
        query="""
        SELECT table_name, operation, db_user, staff_id, (new_row ->> 'amount')::numeric AS amount
        FROM audit_log
        ORDER BY id
        """
    ) == [{'table_name': 'payments', 'operation': 'INSERT', 'db_user': 'hotel_app', 'staff_id': 1, 'amount': 1000}]


def test_catalog_changes_keep_old_and_new_rows(*, api: httpx.Client, database: TestDatabase) -> None:
    assert api.put(f'{API}/hotels/1/rooms/1', json={'number': '101', 'room_type_id': 2}).status_code == 200

    assert database.fetch(
        query="""
        SELECT operation, old_row ->> 'room_type_id' AS old_type, new_row ->> 'room_type_id' AS new_type
        FROM audit_log
        WHERE table_name = 'rooms'
        """
    ) == [{'operation': 'UPDATE', 'old_type': '1', 'new_type': '2'}]


def test_rate_import_loads_valid_rows_and_explains_rejected_ones(database: TestDatabase) -> None:
    database.execute("""
        INSERT INTO room_rate_import (hotel_id, room_number, valid_from, nightly_rate) VALUES
            ('1', '101', '2030-08-01', '3900.00'),
            ('1', '999', '2030-08-01', '3900.00'),
            ('1', '102', 'first of August', '3900.00'),
            ('1', '102', '2030-08-01', '-5'),
            ('1', '102', '2030-07-15', '4300.00'),
            ('1', '102', '2020-08-01', '4300.00'),
            ('2', '101', NULL, '4000.00'),
            ('2', '101', '01.09.2030', '4000.00');
    """)

    result = database.fetch(query='SELECT * FROM import_room_rates()')

    assert result == [{'imported_count': 1, 'rejected_count': 7}]
    assert [
        (row['line_no'], row['imported_at'] is not None, (row['error'] or '').split(':')[0])
        for row in database.fetch(query='SELECT line_no, imported_at, error FROM room_rate_import ORDER BY line_no')
    ] == [
        (1, True, ''),
        (2, False, 'Номер не найден'),
        (3, False, 'Неверный формат значения'),
        (4, False, 'Нарушено ограничение'),
        (5, False, 'Версия тарифа с этой датой уже есть'),
        (6, False, 'Нарушено ограничение'),
        (7, False, 'Не заполнено обязательное поле'),
        (8, False, 'Неверный формат значения'),
    ]
    imported = database.fetch(
        query="SELECT nightly_rate FROM room_rates WHERE room_id = 1 AND valid_from = '2030-08-01'"
    )
    assert imported == [{'nightly_rate': 3900}]


@pytest.mark.parametrize(
    'query',
    [
        pytest.param('CREATE TABLE application_notes (id BIGINT)', id='ddl'),
        pytest.param('DELETE FROM payments WHERE id = 1', id='delete-money'),
        pytest.param('SELECT * FROM audit_log', id='read-audit'),
        pytest.param(
            "INSERT INTO booking_status_history (booking_id, new_status) VALUES (4, 'confirmed')",
            id='forge-journal',
        ),
        pytest.param('REFRESH MATERIALIZED VIEW hotel_daily_stats', id='refresh-without-function'),
    ],
)
def test_application_role_has_only_the_privileges_it_needs(*, database: TestDatabase, query: str) -> None:
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        asyncio.run(_execute(dsn=database.app_dsn, query=query))


def test_application_role_can_refresh_statistics_through_the_function(database: TestDatabase) -> None:
    asyncio.run(_execute(dsn=database.app_dsn, query='SELECT refresh_hotel_daily_stats()'))


async def _execute(*, dsn: str, query: str) -> None:
    connection = await asyncpg.connect(dsn)
    try:
        await connection.execute(query)
    finally:
        await connection.close()
