from datetime import date
from decimal import Decimal

import asyncpg

from hotel_booking.domain import (
    BookingDetails,
    BookingPosition,
    BookingPositionCounts,
    BookingSort,
    BookingStatus,
    BookingStatusChange,
    BookingSummary,
    Conflict,
    InvalidRequest,
    LockedBooking,
    Page,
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
           booking.total_amount
    FROM booking_summary AS booking
"""
BOOKING_ORDER: dict[BookingSort, str] = {
    BookingSort.newest: 'booking.id DESC',
    BookingSort.oldest: 'booking.id',
    BookingSort.highest_total: 'booking.total_amount DESC, booking.id DESC',
    BookingSort.lowest_total: 'booking.total_amount, booking.id',
}


async def has_bookings_from(*, connection: asyncpg.Connection, room_id: int, from_date: date) -> bool:
    return await connection.fetchval(
        'SELECT EXISTS (SELECT 1 FROM booking_rooms WHERE room_id = $1 AND cancelled_at IS NULL AND check_out > $2)',
        room_id,
        from_date,
    )


async def has_bookings_over_capacity(*, connection: asyncpg.Connection, room_type_id: int, capacity: int) -> bool:
    """Check whether active bookings of the room type would exceed the rooms' capacity."""
    return await connection.fetchval(
        """
        SELECT EXISTS (
            SELECT 1
            FROM bookings AS booking
            JOIN booking_rooms AS position ON position.booking_id = booking.id AND position.cancelled_at IS NULL
            JOIN room_types AS room_type ON room_type.id = position.room_type_id
            WHERE booking.status IN ('pending', 'confirmed', 'checked_in')
            GROUP BY booking.id
            HAVING bool_or(position.room_type_id = $1)
               AND booking.guest_count > sum(
                   CASE WHEN position.room_type_id = $1 THEN $2::integer ELSE room_type.capacity END
               )
        )
        """,
        room_type_id,
        capacity,
    )


async def create_booking(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    guest_id: int,
    guest_count: int,
) -> int:
    return await connection.fetchval(
        'INSERT INTO bookings (hotel_id, guest_id, guest_count) VALUES ($1, $2, $3) RETURNING id',
        hotel_id,
        guest_id,
        guest_count,
    )


async def get_total(*, connection: asyncpg.Connection, booking_id: int) -> Decimal:
    return await connection.fetchval('SELECT booking_total($1)', booking_id)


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
        SELECT $1, $2, $3, $4, room.id, room.room_type_id, quote.nightly_rate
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
    except asyncpg.CheckViolationError as exc:
        if exc.constraint_name != 'booking_rooms_stay_length':
            raise
        raise InvalidRequest(code='stay_too_long', message='Бронь не может быть длиннее 90 ночей') from exc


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
    sort: BookingSort,
    page: Page,
) -> list[BookingSummary]:
    rows = await connection.fetch(
        f"""
        {BOOKING_SUMMARY_SQL}
        WHERE ($1::bigint IS NULL OR booking.guest_id = $1)
          AND ($2::bigint IS NULL OR booking.hotel_id = $2)
          AND ($3::booking_status IS NULL OR booking.status = $3)
        ORDER BY {BOOKING_ORDER[sort]}
        LIMIT $4 OFFSET $5
        """,
        guest_id,
        hotel_id,
        status,
        page.limit,
        page.offset,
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
        'SELECT room_id, check_in, check_out, cancelled_at FROM booking_rooms WHERE booking_id = $1 AND room_id = $2',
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
