from datetime import date
from importlib.resources import files

import asyncpg

from hotel_booking.domain import (
    BookingValueByRoomType,
    DailyBookingStatusChanges,
    DailyOccupancy,
    DailyPerformance,
    DerivedRefresh,
    GuestCancellations,
    MonthlyRoomTypeRevenue,
    StaffActivity,
)
from hotel_booking.finance import DailyPayments
from hotel_booking.repositories.mappers import (
    booking_value_mapper,
    daily_payments_mapper,
    derived_refresh_mapper,
    guest_cancellations_mapper,
    monthly_revenue_mapper,
    occupancy_mapper,
    performance_mapper,
    staff_activity_mapper,
    status_changes_mapper,
)

OCCUPANCY_SQL: str = files('hotel_booking.repositories').joinpath('queries/occupancy_by_day.sql').read_text('utf-8')
BOOKING_VALUE_SQL: str = (
    files('hotel_booking.repositories').joinpath('queries/booking_value_by_room_type.sql').read_text('utf-8')
)
STATUS_CHANGES_SQL: str = (
    files('hotel_booking.repositories').joinpath('queries/booking_status_changes_by_day.sql').read_text('utf-8')
)
PAYMENTS_SQL: str = files('hotel_booking.repositories').joinpath('queries/payments_by_day.sql').read_text('utf-8')
STAFF_ACTIVITY_SQL: str = files('hotel_booking.repositories').joinpath('queries/staff_activity.sql').read_text('utf-8')
PERFORMANCE_SQL: str = files('hotel_booking.repositories').joinpath('queries/daily_performance.sql').read_text('utf-8')
CANCELLATIONS_SQL: str = (
    files('hotel_booking.repositories').joinpath('queries/repeat_cancellations.sql').read_text('utf-8')
)
MONTHLY_REVENUE_SQL: str = (
    files('hotel_booking.repositories').joinpath('queries/monthly_revenue_by_room_type.sql').read_text('utf-8')
)


async def occupancy_by_day(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    date_from: date,
    date_to: date,
) -> list[DailyOccupancy]:
    rows = await connection.fetch(OCCUPANCY_SQL, hotel_id, date_from, date_to)
    return [occupancy_mapper(row) for row in rows]


async def booking_value_by_room_type(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    date_from: date,
    date_to: date,
) -> list[BookingValueByRoomType]:
    rows = await connection.fetch(BOOKING_VALUE_SQL, hotel_id, date_from, date_to)
    return [booking_value_mapper(row) for row in rows]


async def booking_status_changes_by_day(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    date_from: date,
    date_to: date,
) -> list[DailyBookingStatusChanges]:
    rows = await connection.fetch(STATUS_CHANGES_SQL, hotel_id, date_from, date_to)
    return [status_changes_mapper(row) for row in rows]


async def payments_by_day(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date
) -> list[DailyPayments]:
    rows = await connection.fetch(PAYMENTS_SQL, hotel_id, date_from, date_to)
    return [daily_payments_mapper(row) for row in rows]


async def staff_activity(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date
) -> list[StaffActivity]:
    rows = await connection.fetch(STAFF_ACTIVITY_SQL, hotel_id, date_from, date_to)
    return [staff_activity_mapper(row) for row in rows]


async def daily_performance(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date
) -> list[DailyPerformance]:
    rows = await connection.fetch(PERFORMANCE_SQL, hotel_id, date_from, date_to)
    return [performance_mapper(row) for row in rows]


async def repeat_cancellations(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date, min_cancellations: int
) -> list[GuestCancellations]:
    rows = await connection.fetch(CANCELLATIONS_SQL, hotel_id, date_from, date_to, min_cancellations)
    return [guest_cancellations_mapper(row) for row in rows]


async def refresh_daily_stats(connection: asyncpg.Connection) -> None:
    await connection.execute('CALL refresh_hotel_daily_stats()')


async def monthly_revenue_by_room_type(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date
) -> list[MonthlyRoomTypeRevenue]:
    rows = await connection.fetch(MONTHLY_REVENUE_SQL, hotel_id, date_from, date_to)
    return [monthly_revenue_mapper(row) for row in rows]


async def refresh_monthly_revenue(*, connection: asyncpg.Connection, triggered_by: str) -> DerivedRefresh:
    """Rebuild the revenue snapshot and return its journal entry."""
    row = await connection.fetchrow('SELECT * FROM refresh_monthly_revenue($1)', triggered_by)
    return derived_refresh_mapper(row)


async def last_monthly_revenue_refresh(connection: asyncpg.Connection) -> DerivedRefresh | None:
    row = await connection.fetchrow(
        """
        SELECT object_name, refreshed_at, duration_ms, row_count, triggered_by
        FROM derived_refresh_log
        WHERE object_name = 'monthly_room_type_revenue'
        ORDER BY refreshed_at DESC
        LIMIT 1
        """
    )
    return derived_refresh_mapper(row) if row is not None else None
