import asyncpg
import pytest

from tests_functional.support import TestDatabase


@pytest.mark.parametrize(
    ('query', 'error'),
    [
        pytest.param(
            """
            INSERT INTO booking_rooms
                (booking_id, room_id, room_type_id, hotel_id, check_in, check_out, agreed_nightly_rate)
            VALUES (2, 1, 1, 1, '2030-07-14', '2030-07-15', 3500)
            """,
            asyncpg.ExclusionViolationError,
            id='overlapping-room-dates',
        ),
        pytest.param(
            "INSERT INTO payments (booking_id, amount, method) VALUES (2, 100, 'card')",
            asyncpg.CheckViolationError,
            id='card-payment-without-reference',
        ),
        pytest.param(
            "INSERT INTO payments (booking_id, amount, method, accepted_by) VALUES (2, 100, 'cash', 1)",
            asyncpg.CheckViolationError,
            id='pending-cash-payment',
        ),
        pytest.param(
            "INSERT INTO refunds (booking_id, payment_id, amount, reason) VALUES (2, 1, 100, 'overpayment')",
            asyncpg.ForeignKeyViolationError,
            id='payment-belongs-to-another-booking',
        ),
        pytest.param(
            'UPDATE housekeeping_tasks SET completed_at = NULL WHERE id = 1',
            asyncpg.CheckViolationError,
            id='completed-cleaning-without-time',
        ),
        pytest.param(
            "INSERT INTO refunds (booking_id, payment_id, amount, reason) VALUES (1, 1, 99999, 'overpayment')",
            asyncpg.CheckViolationError,
            id='refunds-above-payment',
        ),
        pytest.param(
            "INSERT INTO refunds (booking_id, payment_id, amount, reason) VALUES (4, 4, 100, 'overpayment')",
            asyncpg.CheckViolationError,
            id='refund-of-pending-payment',
        ),
        pytest.param(
            'UPDATE refunds SET processed_by = NULL WHERE id = 1',
            asyncpg.CheckViolationError,
            id='completed-refund-without-employee',
        ),
        pytest.param(
            "UPDATE refunds SET completed_at = '2000-01-01' WHERE id = 1",
            asyncpg.CheckViolationError,
            id='refund-completed-before-creation',
        ),
        pytest.param(
            "INSERT INTO guests (full_name, email) VALUES ('Анна', 'Anna@Example.org')",
            asyncpg.CheckViolationError,
            id='email-not-lower-case',
        ),
        pytest.param(
            "INSERT INTO room_rates (room_id, valid_from, nightly_rate) VALUES (1, '2020-01-01', 100)",
            asyncpg.CheckViolationError,
            id='backdated-rate',
        ),
        pytest.param(
            "UPDATE booking_rooms SET check_out = '9999-12-30' WHERE booking_id = 2",
            asyncpg.CheckViolationError,
            id='stay-longer-than-ninety-nights',
        ),
        pytest.param(
            """
            INSERT INTO booking_rooms
                (booking_id, room_id, room_type_id, hotel_id, check_in, check_out, agreed_nightly_rate)
            VALUES (2, 1, 1, 1, '2030-07-16', '2030-07-17', 3500);
            INSERT INTO room_stays (booking_id, room_id, checked_in_by) VALUES (2, 1, 1);
            UPDATE room_stays SET checked_out_at = NULL, checked_out_by = NULL WHERE id = 1;
            """,
            asyncpg.UniqueViolationError,
            id='two-open-stays-in-one-room',
        ),
    ],
)
def test_database_rejects_inconsistent_data(
    *, database: TestDatabase, query: str, error: type[asyncpg.PostgresError]
) -> None:
    with pytest.raises(error):
        database.execute(query)


@pytest.mark.parametrize(
    ('room_id', 'check_in', 'check_out'),
    [
        pytest.param(1, '2030-07-16', '2030-07-17', id='same-day-as-previous-checkout'),
        pytest.param(2, '2030-07-14', '2030-07-15', id='overlaps-only-cancelled-position'),
    ],
)
def test_database_accepts_non_conflicting_reservations(
    *, database: TestDatabase, room_id: int, check_in: str, check_out: str
) -> None:
    database.execute(f"""
        INSERT INTO booking_rooms
            (booking_id, room_id, room_type_id, hotel_id, check_in, check_out, agreed_nightly_rate)
        VALUES (2, {room_id}, 1, 1, '{check_in}', '{check_out}', 3500)
    """)

    assert database.fetch(query='SELECT room_id FROM booking_rooms WHERE booking_id = 2 ORDER BY room_id') == [
        {'room_id': room_id},
        {'room_id': 3},
    ]
