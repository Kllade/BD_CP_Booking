import asyncpg

from hotel_booking.domain import StaffMember, StaffRole


async def list_staff(*, connection: asyncpg.Connection, hotel_id: int, active: bool | None) -> list[StaffMember]:
    rows = await connection.fetch(
        """
        SELECT * FROM staff_members
        WHERE hotel_id = $1 AND ($2::boolean IS NULL OR (dismissed_at IS NULL) = $2)
        ORDER BY id
        """,
        hotel_id,
        active,
    )
    return [_staff_mapper(row) for row in rows]


async def create_staff(
    *, connection: asyncpg.Connection, hotel_id: int, full_name: str, role: StaffRole
) -> StaffMember:
    row = await connection.fetchrow(
        'INSERT INTO staff_members (hotel_id, full_name, role) VALUES ($1, $2, $3) RETURNING *',
        hotel_id,
        full_name,
        role,
    )
    return _staff_mapper(row)


async def dismiss_staff(*, connection: asyncpg.Connection, staff_id: int) -> StaffMember | None:
    row = await connection.fetchrow(
        'UPDATE staff_members SET dismissed_at = COALESCE(dismissed_at, statement_timestamp()) '
        'WHERE id = $1 RETURNING *',
        staff_id,
    )
    return _staff_mapper(row) if row is not None else None


async def lock_staff(*, connection: asyncpg.Connection, staff_id: int) -> StaffMember | None:
    row = await connection.fetchrow('SELECT * FROM staff_members WHERE id = $1 FOR SHARE', staff_id)
    return _staff_mapper(row) if row is not None else None


async def set_actor(*, connection: asyncpg.Connection, staff_id: int) -> None:
    """Attribute the status journal and audit entries of the current transaction to the employee."""
    await connection.execute("SELECT set_config('app.staff_id', $1::bigint::text, true)", staff_id)


def _staff_mapper(row: asyncpg.Record) -> StaffMember:
    return StaffMember(
        id=row['id'],
        hotel_id=row['hotel_id'],
        full_name=row['full_name'],
        role=StaffRole(row['role']),
        hired_at=row['hired_at'],
        dismissed_at=row['dismissed_at'],
    )
