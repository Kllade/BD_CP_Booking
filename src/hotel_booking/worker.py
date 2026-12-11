import asyncio
import logging
from datetime import timedelta
from functools import partial

import asyncpg
from pgqueuer import AsyncpgDriver, DatabaseRetryEntrypointExecutor, Job, PgQueuer, Schedule

from hotel_booking.db import get_database_url, open_pool
from hotel_booking.services import reports
from hotel_booking.services.jobs import NOTIFY_BOOKING_RESERVED_ENTRYPOINT, process_booking_reserved

LOGGER: logging.Logger = logging.getLogger(__name__)
DEQUEUE_TIMEOUT: timedelta = timedelta(seconds=2)
REVENUE_REFRESH_SCHEDULE: str = '*/15 * * * *'


async def run_worker() -> None:
    pool = await open_pool()
    try:
        await _run_queue(pool)
    finally:
        await pool.close()


async def _run_queue(pool: asyncpg.Pool) -> None:
    connection = await asyncpg.connect(get_database_url())
    queue = PgQueuer(AsyncpgDriver(connection))
    retry_executor = partial(DatabaseRetryEntrypointExecutor, max_attempts=2, initial_delay=timedelta(seconds=5))

    @queue.entrypoint(NOTIFY_BOOKING_RESERVED_ENTRYPOINT, on_failure='hold', executor_factory=retry_executor)
    async def handle_booking_reserved(job: Job) -> None:
        if job.payload is None:
            raise ValueError('Booking notification payload is missing')
        async with pool.acquire() as booking_connection:
            await process_booking_reserved(connection=booking_connection, payload=job.payload)

    @queue.schedule('refresh_revenue_snapshot', REVENUE_REFRESH_SCHEDULE)
    async def refresh_revenue_snapshot(schedule: Schedule) -> None:
        async with pool.acquire() as refresh_connection:
            refresh = await reports.refresh_revenue_snapshot(connection=refresh_connection, triggered_by='worker')
        LOGGER.info('Refreshed %s in %s ms', refresh.object_name, refresh.duration_ms)

    try:
        await queue.run(dequeue_timeout=DEQUEUE_TIMEOUT, shutdown_on_listener_failure=True)
    finally:
        await connection.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(run_worker())
    except KeyboardInterrupt:
        LOGGER.info('Booking worker stopped')


if __name__ == '__main__':
    main()
