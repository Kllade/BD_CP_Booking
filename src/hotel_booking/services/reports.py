from datetime import date

import asyncpg

from hotel_booking.domain import (
    BookingValueByRoomType,
    DailyBookingStatusChanges,
    DailyOccupancy,
    DailyPerformance,
    DerivedRefresh,
    GuestCancellations,
    InvalidRequest,
    MonthlyRoomTypeRevenue,
    StaffActivity,
)
from hotel_booking.finance import DailyPayments
from hotel_booking.repositories import reports as report_repo
from hotel_booking.services import catalog

MAX_REPORT_DAYS: int = 366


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


async def daily_performance(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date
) -> list[DailyPerformance]:
    await _validate_report(connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to)
    return await report_repo.daily_performance(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )


async def repeat_cancellations(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date, min_cancellations: int
) -> list[GuestCancellations]:
    await _validate_report(connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to)
    return await report_repo.repeat_cancellations(
        connection=connection,
        hotel_id=hotel_id,
        date_from=date_from,
        date_to=date_to,
        min_cancellations=min_cancellations,
    )


async def monthly_revenue_by_room_type(
    *, connection: asyncpg.Connection, hotel_id: int, date_from: date, date_to: date
) -> list[MonthlyRoomTypeRevenue]:
    await _validate_report(connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to)
    return await report_repo.monthly_revenue_by_room_type(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )


async def refresh_monthly_revenue(*, connection: asyncpg.Connection, hotel_id: int) -> DerivedRefresh:
    """Rebuild the revenue snapshot, which is shared by all hotels."""
    await catalog.require_hotel(connection=connection, hotel_id=hotel_id)
    return await report_repo.refresh_monthly_revenue(connection=connection, triggered_by='api')


async def last_monthly_revenue_refresh(*, connection: asyncpg.Connection, hotel_id: int) -> DerivedRefresh | None:
    await catalog.require_hotel(connection=connection, hotel_id=hotel_id)
    return await report_repo.last_monthly_revenue_refresh(connection)


async def _validate_report(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    date_from: date,
    date_to: date,
) -> None:
    if not date.min < date_from < date_to < date.max:
        raise InvalidRequest(code='invalid_report_period', message='Конец периода должен быть позже начала')
    if (date_to - date_from).days > MAX_REPORT_DAYS:
        raise InvalidRequest(code='report_period_too_long', message='Период отчёта не может быть длиннее года')
    await catalog.require_hotel(connection=connection, hotel_id=hotel_id)
