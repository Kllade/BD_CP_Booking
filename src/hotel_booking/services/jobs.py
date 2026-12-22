from dataclasses import dataclass

import asyncpg
from pydantic import TypeAdapter

from hotel_booking.domain import BookingRequest, BookingReservation
from hotel_booking.queue import enqueue
from hotel_booking.repositories import bookings as booking_repo
from hotel_booking.repositories import reports as report_repo
from hotel_booking.services import bookings

NOTIFY_BOOKING_RESERVED_ENTRYPOINT: str = 'notify_booking_reserved'
REFRESH_STATISTICS_ENTRYPOINT: str = 'refresh_hotel_daily_stats'
REFRESH_STATISTICS_SCHEDULE: str = '*/5 * * * *'
REFRESH_REVENUE_ENTRYPOINT: str = 'refresh_monthly_revenue'
REFRESH_REVENUE_SCHEDULE: str = '*/15 * * * *'


@dataclass(frozen=True, slots=True)
class BookingReservedPayload:
    """Reference to a booking committed together with this job."""

    booking_id: int
    """Identifier of the reserved booking."""


BOOKING_RESERVED_PAYLOAD: TypeAdapter[BookingReservedPayload] = TypeAdapter(BookingReservedPayload)


async def submit_booking(*, connection: asyncpg.Connection, request: BookingRequest) -> BookingReservation:
    async with connection.transaction(isolation='read_committed'):
        reservation = await bookings.reserve_booking(connection=connection, request=request)
        payload = BOOKING_RESERVED_PAYLOAD.dump_json(BookingReservedPayload(booking_id=reservation.booking_id))
        await enqueue(connection=connection, entrypoint=NOTIFY_BOOKING_RESERVED_ENTRYPOINT, payload=payload)
        return reservation


async def process_booking_reserved(*, connection: asyncpg.Connection, payload: bytes) -> None:
    job = BOOKING_RESERVED_PAYLOAD.validate_json(payload)
    await booking_repo.notify_booking_reserved(connection=connection, booking_id=job.booking_id)


async def refresh_statistics(connection: asyncpg.Connection) -> None:
    """Rebuild the daily hotel statistics used by the performance report."""
    await report_repo.refresh_daily_stats(connection)


async def refresh_revenue(connection: asyncpg.Connection) -> None:
    """Rebuild the monthly revenue snapshot and record the refresh in its journal."""
    await report_repo.refresh_monthly_revenue(connection=connection, triggered_by='worker')
