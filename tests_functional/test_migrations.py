from pathlib import Path

from tests_functional.support import TestDatabase

MIGRATIONS = Path(__file__).resolve().parents[1] / 'sql' / 'migrations'


def test_room_history_migration_backfills_existing_rows(empty_database: TestDatabase) -> None:
    empty_database.execute((MIGRATIONS / '001_schema.sql').read_text(encoding='utf-8'))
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

    empty_database.execute((MIGRATIONS / '002_room_history.sql').read_text(encoding='utf-8'))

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
