from datetime import date
from importlib.resources import files

import asyncpg

from hotel_booking.domain import (
    BookingValueByRoomType,
    DailyBookingStatusChanges,
    DailyOccupancy,
    DerivedRefresh,
    MonthlyRoomTypeRevenue,
    StaffActivity,
)
from hotel_booking.finance import DailyPayments, DailyRevenueMetrics, RoomTypeRanking
from hotel_booking.repositories.mappers import (
    booking_value_mapper,
    daily_payments_mapper,
    derived_refresh_mapper,
    monthly_revenue_mapper,
    occupancy_mapper,
    revenue_metrics_mapper,
    room_type_ranking_mapper,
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
MONTHLY_REVENUE_SQL: str = (
    files('hotel_booking.repositories').joinpath('queries/monthly_revenue_by_room_type.sql').read_text('utf-8')
)
REVENUE_METRICS_SQL: str = (
    files('hotel_booking.repositories').joinpath('queries/revenue_metrics_by_day.sql').read_text('utf-8')
)
ROOM_TYPE_RANKING_SQL: str = (
    files('hotel_booking.repositories').joinpath('queries/room_type_ranking.sql').read_text('utf-8')
)

REVENUE_MATERIALIZED_VIEW: str = 'mv_monthly_room_type_revenue'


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


async def monthly_revenue_by_room_type(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date
) -> list[MonthlyRoomTypeRevenue]:
    rows = await connection.fetch(MONTHLY_REVENUE_SQL, hotel_id, date_from, date_to)
    return [monthly_revenue_mapper(row) for row in rows]


async def revenue_metrics_by_day(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date
) -> list[DailyRevenueMetrics]:
    rows = await connection.fetch(REVENUE_METRICS_SQL, hotel_id, date_from, date_to)
    return [revenue_metrics_mapper(row) for row in rows]


async def room_type_ranking(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date
) -> list[RoomTypeRanking]:
    rows = await connection.fetch(ROOM_TYPE_RANKING_SQL, hotel_id, date_from, date_to)
    return [room_type_ranking_mapper(row) for row in rows]


async def refresh_revenue_materialized_view(*, connection: asyncpg.Connection, triggered_by: str) -> DerivedRefresh:
    """Refresh the revenue snapshot concurrently and record the outcome."""
    async with connection.transaction():
        await connection.execute(f'REFRESH MATERIALIZED VIEW CONCURRENTLY {REVENUE_MATERIALIZED_VIEW}')
        row = await connection.fetchrow(
            f"""
            INSERT INTO derived_refresh_log (object_name, duration_ms, row_count, triggered_by)
            SELECT '{REVENUE_MATERIALIZED_VIEW}',
                   extract(epoch FROM clock_timestamp() - statement_timestamp()) * 1000,
                   count(*),
                   $1
            FROM {REVENUE_MATERIALIZED_VIEW}
            RETURNING object_name, refreshed_at, duration_ms, row_count
            """,
            triggered_by,
        )
    return derived_refresh_mapper(row)


async def last_revenue_refresh(*, connection: asyncpg.Connection) -> DerivedRefresh | None:
    row = await connection.fetchrow(
        """
        SELECT object_name, refreshed_at, duration_ms, row_count
        FROM derived_refresh_log
        WHERE object_name = $1
        ORDER BY refreshed_at DESC
        LIMIT 1
        """,
        REVENUE_MATERIALIZED_VIEW,
    )
    return derived_refresh_mapper(row) if row is not None else None
