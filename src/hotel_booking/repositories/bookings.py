from datetime import date

import asyncpg

from hotel_booking.domain import (
    BookingDetails,
    BookingPosition,
    BookingPositionCounts,
    BookingStatus,
    BookingStatusChange,
    BookingSummary,
    Conflict,
    LockedBooking,
    RoomPrice,
)
from hotel_booking.repositories.mappers import (
    booking_history_mapper,
    booking_position_counts_mapper,
    booking_position_mapper,
    booking_room_mapper,
    booking_summary_mapper,
    locked_booking_mapper,
)

BOOKING_SUMMARY_SQL: str = """
    SELECT booking.id, booking.guest_id, booking.hotel_id, booking.guest_count, booking.status, booking.created_at,
           COALESCE((
               SELECT sum(agreed_nightly_rate * (check_out - check_in))
               FROM booking_rooms
               WHERE booking_id = booking.id AND cancelled_at IS NULL
           ), 0.00) AS total_amount
    FROM bookings AS booking
"""


async def has_bookings_from(*, connection: asyncpg.Connection, room_id: int, from_date: date) -> bool:
    return await connection.fetchval(
        'SELECT EXISTS (SELECT 1 FROM booking_rooms WHERE room_id = $1 AND cancelled_at IS NULL AND check_out > $2)',
        room_id,
        from_date,
    )


async def create_booking(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    guest_id: int,
    guest_count: int,
) -> int:
    return await connection.fetchval(
        """
        WITH inserted AS (
            INSERT INTO bookings (hotel_id, guest_id, guest_count)
            VALUES ($1, $2, $3)
            RETURNING id
        )
        INSERT INTO booking_status_history (booking_id, previous_status, new_status, changed_by)
        SELECT id, NULL, 'pending', NULL FROM inserted
        RETURNING booking_id
        """,
        hotel_id,
        guest_id,
        guest_count,
    )


async def notify_booking_reserved(*, connection: asyncpg.Connection, booking_id: int) -> None:
    """Publish the reserved booking ID to active PostgreSQL listeners."""
    await connection.execute("SELECT pg_notify('booking_reserved', $1::bigint::text)", booking_id)


async def create_positions(
    *,
    connection: asyncpg.Connection,
    booking_id: int,
    hotel_id: int,
    check_in: date,
    check_out: date,
    prices: list[RoomPrice],
) -> None:
    query = """
        INSERT INTO booking_rooms
            (booking_id, hotel_id, check_in, check_out, room_id, room_type_id, agreed_nightly_rate)
        SELECT $1, $2, $3, $4, quote.room_id, room.room_type_id, quote.nightly_rate
        FROM unnest($5::bigint[], $6::numeric[]) AS quote(room_id, nightly_rate)
        JOIN rooms AS room ON room.id = quote.room_id
    """
    try:
        await connection.execute(
            query,
            booking_id,
            hotel_id,
            check_in,
            check_out,
            [price.room_id for price in prices],
            [price.nightly_rate for price in prices],
        )
    except asyncpg.ExclusionViolationError as exc:
        raise Conflict(code='rooms_unavailable', message='Один из номеров уже занят на выбранные даты') from exc


async def append_history(
    *,
    connection: asyncpg.Connection,
    booking_id: int,
    previous_status: BookingStatus | None,
    new_status: BookingStatus,
    changed_by: int | None,
) -> None:
    await connection.execute(
        'INSERT INTO booking_status_history (booking_id, previous_status, new_status, changed_by) '
        'VALUES ($1, $2, $3, $4)',
        booking_id,
        previous_status,
        new_status,
        changed_by,
    )


async def lock_booking(*, connection: asyncpg.Connection, booking_id: int) -> LockedBooking | None:
    row = await connection.fetchrow('SELECT hotel_id, status FROM bookings WHERE id = $1 FOR UPDATE', booking_id)
    return locked_booking_mapper(row) if row is not None else None


async def get_booking_details(*, connection: asyncpg.Connection, booking_id: int) -> BookingDetails | None:
    rows = await connection.fetch(
        f"""
        SELECT summary.*, position.room_id, position.check_in, position.check_out,
               position.agreed_nightly_rate, position.cancelled_at, room.number AS room_number,
               stay.checked_in_at, stay.checked_out_at
        FROM ({BOOKING_SUMMARY_SQL} WHERE booking.id = $1) AS summary
        LEFT JOIN booking_rooms AS position ON position.booking_id = summary.id
        LEFT JOIN rooms AS room ON room.id = position.room_id
        LEFT JOIN room_stays AS stay ON (stay.booking_id, stay.room_id) = (position.booking_id, position.room_id)
        ORDER BY position.room_id
        """,
        booking_id,
    )
    if not rows:
        return None
    return BookingDetails(
        booking=booking_summary_mapper(rows[0]),
        rooms=[booking_room_mapper(row) for row in rows if row['room_id'] is not None],
    )


async def list_bookings(
    *,
    connection: asyncpg.Connection,
    guest_id: int | None = None,
    hotel_id: int | None = None,
    status: BookingStatus | None = None,
) -> list[BookingSummary]:
    rows = await connection.fetch(
        f"""
        {BOOKING_SUMMARY_SQL}
        WHERE ($1::bigint IS NULL OR booking.guest_id = $1)
          AND ($2::bigint IS NULL OR booking.hotel_id = $2)
          AND ($3::booking_status IS NULL OR booking.status = $3)
        ORDER BY booking.id DESC
        """,
        guest_id,
        hotel_id,
        status,
    )
    return [booking_summary_mapper(row) for row in rows]


async def list_active_room_ids(*, connection: asyncpg.Connection, booking_id: int) -> list[int]:
    rows = await connection.fetch(
        'SELECT room_id FROM booking_rooms WHERE booking_id = $1 AND cancelled_at IS NULL ORDER BY room_id',
        booking_id,
    )
    return [row['room_id'] for row in rows]


async def get_position(*, connection: asyncpg.Connection, booking_id: int, room_id: int) -> BookingPosition | None:
    row = await connection.fetchrow(
        'SELECT room_id, cancelled_at FROM booking_rooms WHERE booking_id = $1 AND room_id = $2',
        booking_id,
        room_id,
    )
    return booking_position_mapper(row) if row is not None else None


async def list_history(*, connection: asyncpg.Connection, booking_id: int) -> list[BookingStatusChange] | None:
    rows = await connection.fetch(
        """
        SELECT history.*
        FROM bookings AS booking
        LEFT JOIN booking_status_history AS history ON history.booking_id = booking.id
        WHERE booking.id = $1
        ORDER BY history.id
        """,
        booking_id,
    )
    return [booking_history_mapper(row) for row in rows if row['id'] is not None] if rows else None


async def update_status(*, connection: asyncpg.Connection, booking_id: int, status: BookingStatus) -> None:
    await connection.execute('UPDATE bookings SET status = $2 WHERE id = $1', booking_id, status)


async def cancel_positions(*, connection: asyncpg.Connection, booking_id: int, room_ids: list[int]) -> None:
    await connection.execute(
        """
        UPDATE booking_rooms SET cancelled_at = statement_timestamp()
        WHERE booking_id = $1 AND room_id = ANY($2::bigint[]) AND cancelled_at IS NULL
        """,
        booking_id,
        room_ids,
    )


async def get_position_counts(*, connection: asyncpg.Connection, booking_id: int) -> BookingPositionCounts:
    row = await connection.fetchrow(
        """
        SELECT count(*) AS active, count(*) FILTER (WHERE stay.checked_out_at IS NULL) AS unfinished
        FROM booking_rooms AS position
        LEFT JOIN room_stays AS stay USING (booking_id, room_id)
        WHERE position.booking_id = $1 AND position.cancelled_at IS NULL
        """,
        booking_id,
    )
    return booking_position_counts_mapper(row)
