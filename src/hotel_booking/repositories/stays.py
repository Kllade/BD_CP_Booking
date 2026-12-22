import asyncpg

from hotel_booking.domain import HousekeepingStatus, HousekeepingTask, Page, RoomReadiness, RoomStay
from hotel_booking.repositories.mappers import housekeeping_task_mapper, room_stay_mapper

HOUSEKEEPING_FIELDS: str = 'task.*, stay.booking_id, stay.room_id, room.hotel_id'
HOUSEKEEPING_JOINS: str = """
    JOIN room_stays AS stay ON stay.id = task.room_stay_id
    JOIN rooms AS room ON room.id = stay.room_id
"""
HOUSEKEEPING_SQL: str = f'SELECT {HOUSEKEEPING_FIELDS} FROM housekeeping_tasks AS task {HOUSEKEEPING_JOINS}'


async def get_stay(*, connection: asyncpg.Connection, booking_id: int, room_id: int) -> RoomStay | None:
    row = await connection.fetchrow(
        'SELECT * FROM room_stays WHERE booking_id = $1 AND room_id = $2',
        booking_id,
        room_id,
    )
    return room_stay_mapper(row) if row is not None else None


async def get_room_readiness(*, connection: asyncpg.Connection, room_id: int) -> RoomReadiness:
    value = await connection.fetchval(
        """
        SELECT CASE
            WHEN EXISTS (SELECT 1 FROM room_stays WHERE room_id = $1 AND checked_out_at IS NULL) THEN 'occupied'
            WHEN EXISTS (
                SELECT 1 FROM housekeeping_tasks AS task
                JOIN room_stays AS stay ON stay.id = task.room_stay_id
                WHERE stay.room_id = $1 AND task.status <> 'done'
            ) THEN 'cleaning_required'
            ELSE 'ready'
        END
        """,
        room_id,
    )
    return RoomReadiness(value)


async def create_stay(*, connection: asyncpg.Connection, booking_id: int, room_id: int, staff_id: int) -> RoomStay:
    row = await connection.fetchrow(
        'INSERT INTO room_stays (booking_id, room_id, checked_in_by) VALUES ($1, $2, $3) RETURNING *',
        booking_id,
        room_id,
        staff_id,
    )
    return room_stay_mapper(row)


async def close_stay(*, connection: asyncpg.Connection, stay_id: int, staff_id: int) -> RoomStay:
    row = await connection.fetchrow(
        'UPDATE room_stays SET checked_out_at = statement_timestamp(), checked_out_by = $2 WHERE id = $1 RETURNING *',
        stay_id,
        staff_id,
    )
    return room_stay_mapper(row)


async def create_cleaning_task(*, connection: asyncpg.Connection, stay_id: int) -> int:
    return await connection.fetchval('INSERT INTO housekeeping_tasks (room_stay_id) VALUES ($1) RETURNING id', stay_id)


async def notify_cleaning_required(*, connection: asyncpg.Connection, task_id: int) -> None:
    """Skip delayed notifications if housekeeping has already taken the task."""
    await connection.execute(
        """
        SELECT pg_notify('cleaning_required', id::text)
        FROM housekeeping_tasks WHERE id = $1 AND status = 'pending'
        """,
        task_id,
    )


async def get_cleaning_task(*, connection: asyncpg.Connection, task_id: int) -> HousekeepingTask | None:
    row = await connection.fetchrow(f'{HOUSEKEEPING_SQL} WHERE task.id = $1', task_id)
    return housekeeping_task_mapper(row) if row is not None else None


async def list_cleaning_tasks(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    status: HousekeepingStatus | None,
    page: Page,
) -> list[HousekeepingTask]:
    rows = await connection.fetch(
        f"""
        {HOUSEKEEPING_SQL}
        WHERE room.hotel_id = $1 AND ($2::housekeeping_status IS NULL OR task.status = $2)
        ORDER BY task.created_at, task.id
        LIMIT $3 OFFSET $4
        """,
        hotel_id,
        status,
        page.limit,
        page.offset,
    )
    return [housekeeping_task_mapper(row) for row in rows]


async def update_cleaning_status(
    *,
    connection: asyncpg.Connection,
    task_id: int,
    status: HousekeepingStatus,
    staff_id: int,
) -> HousekeepingTask:
    row = await connection.fetchrow(
        f"""
        WITH updated AS (
            UPDATE housekeeping_tasks SET status = $2::housekeeping_status,
                started_at = CASE WHEN $2 = 'in_progress' THEN statement_timestamp() ELSE started_at END,
                assigned_to = CASE WHEN $2 = 'in_progress' THEN $3 ELSE assigned_to END,
                completed_at = CASE WHEN $2 = 'done' THEN statement_timestamp() ELSE completed_at END
            WHERE id = $1
            RETURNING *
        )
        SELECT {HOUSEKEEPING_FIELDS}
        FROM updated AS task
        {HOUSEKEEPING_JOINS}
        """,
        task_id,
        status,
        staff_id,
    )
    return housekeeping_task_mapper(row)
