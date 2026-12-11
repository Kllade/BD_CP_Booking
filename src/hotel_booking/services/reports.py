from datetime import date

import asyncpg

from hotel_booking.domain import (
    BookingValueByRoomType,
    DailyBookingStatusChanges,
    DailyOccupancy,
    DerivedRefresh,
    InvalidRequest,
    MonthlyRoomTypeRevenue,
    StaffActivity,
)
from hotel_booking.finance import DailyPayments, DailyRevenueMetrics, RoomTypeRanking
from hotel_booking.repositories import reports as report_repo
from hotel_booking.services import catalog


async def occupancy_by_day(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    date_from: date,
    date_to: date,
) -> list[DailyOccupancy]:
    await _validate_report(connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to)
    return await report_repo.occupancy_by_day(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )


async def booking_value_by_room_type(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    date_from: date,
    date_to: date,
) -> list[BookingValueByRoomType]:
    await _validate_report(connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to)
    return await report_repo.booking_value_by_room_type(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )


async def booking_status_changes_by_day(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    date_from: date,
    date_to: date,
) -> list[DailyBookingStatusChanges]:
    await _validate_report(connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to)
    return await report_repo.booking_status_changes_by_day(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )


async def payments_by_day(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date
) -> list[DailyPayments]:
    await _validate_report(connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to)
    return await report_repo.payments_by_day(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )


async def staff_activity(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date
) -> list[StaffActivity]:
    await _validate_report(connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to)
    return await report_repo.staff_activity(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )


async def monthly_revenue_by_room_type(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    date_from: date,
    date_to: date,
) -> list[MonthlyRoomTypeRevenue]:
    await _validate_report(connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to)
    return await report_repo.monthly_revenue_by_room_type(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )


async def revenue_metrics_by_day(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date
) -> list[DailyRevenueMetrics]:
    await _validate_report(connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to)
    return await report_repo.revenue_metrics_by_day(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )


async def room_type_ranking(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date
) -> list[RoomTypeRanking]:
    await _validate_report(connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to)
    return await report_repo.room_type_ranking(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )


async def refresh_revenue_snapshot(*, connection: asyncpg.Connection, triggered_by: str) -> DerivedRefresh:
    """Rebuild the revenue materialized view and return the refresh record."""
    return await report_repo.refresh_revenue_materialized_view(connection=connection, triggered_by=triggered_by)


async def revenue_snapshot_status(*, connection: asyncpg.Connection) -> DerivedRefresh | None:
    return await report_repo.last_revenue_refresh(connection=connection)


async def _validate_report(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    date_from: date,
    date_to: date,
) -> None:
    if not date.min < date_from < date_to < date.max:
        raise InvalidRequest(code='invalid_report_period', message='Конец периода должен быть позже начала')
    await catalog.require_hotel(connection=connection, hotel_id=hotel_id)
