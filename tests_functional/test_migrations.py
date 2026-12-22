from tests_functional.support import TestDatabase, run_command


def test_room_history_migration_backfills_existing_rows(empty_database: TestDatabase) -> None:
    run_command(database=empty_database, command='hotel-booking-migrate', arguments=('001_schema',))
    empty_database.execute("""
        INSERT INTO hotels (name, city) VALUES ('Волга', 'Казань');
        INSERT INTO room_types (name, capacity) VALUES ('Стандарт', 2), ('Семейный', 4);
        INSERT INTO rooms (hotel_id, room_type_id, number) VALUES (1, 1, '101'), (1, 2, '201'), (1, 1, '102');
        INSERT INTO rooms (hotel_id, room_type_id, number, decommissioned_on) VALUES (1, 1, '103', '2026-01-01');
        INSERT INTO room_rates (room_id, valid_from, nightly_rate)
        VALUES (1, '2030-07-01', 3500), (2, '2030-06-20', 6100);
        INSERT INTO guests (full_name, email) VALUES ('Анна Волкова', 'Anna@Example.org');
        INSERT INTO bookings (hotel_id, guest_id, guest_count) VALUES (1, 1, 2);
        INSERT INTO booking_rooms (booking_id, room_id, hotel_id, check_in, check_out, agreed_nightly_rate)
        VALUES (1, 2, 1, '2030-06-10', '2030-06-12', 6100);
    """)

    run_command(database=empty_database, command='hotel-booking-migrate')

    assert empty_database.fetch(query='SELECT id, commissioned_on::text FROM rooms ORDER BY id') == [
        {'id': 1, 'commissioned_on': '2030-07-01'},
        {'id': 2, 'commissioned_on': '2030-06-10'},
        {'id': 3, 'commissioned_on': empty_database.fetch(query='SELECT current_date::text AS today')[0]['today']},
        {'id': 4, 'commissioned_on': '2025-12-31'},
    ]
    assert empty_database.fetch(query='SELECT room_id, room_type_id FROM booking_rooms') == [
        {'room_id': 2, 'room_type_id': 2}
    ]
    assert empty_database.fetch(query='SELECT email FROM guests') == [{'email': 'anna@example.org'}]
    assert empty_database.fetch(query='SELECT id, total_amount FROM booking_summary') == [
        {'id': 1, 'total_amount': 12200}
    ]


def test_migrations_are_applied_once(database: TestDatabase) -> None:
    before = database.fetch(query='SELECT version, applied_at FROM schema_migrations ORDER BY version')

    run_command(database=database, command='hotel-booking-migrate')

    assert database.fetch(query='SELECT version, applied_at FROM schema_migrations ORDER BY version') == before
    assert [row['version'] for row in before] == ['001_schema', '002_room_history']


def test_previous_six_migrations_are_not_replayed(database: TestDatabase) -> None:
    database.execute("""
        UPDATE schema_migrations SET version = '001_initial' WHERE version = '001_schema';
        INSERT INTO schema_migrations (version) VALUES
            ('003_integrity'), ('004_server_logic'), ('005_app_role'), ('006_query_indexes');
    """)
    run_command(database=database, command='hotel-booking-migrate')
    assert database.fetch(query='SELECT count(*) AS n FROM schema_migrations') == [{'n': 6}]
    assert database.fetch(query='SELECT count(*) AS n FROM bookings') == [{'n': 4}]
