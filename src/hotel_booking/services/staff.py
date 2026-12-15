import asyncpg

from hotel_booking.domain import Conflict, StaffMember, StaffRole
from hotel_booking.repositories import staff as staff_repo
from hotel_booking.services import catalog
from hotel_booking.services.validation import require_found

RECEPTION_ROLES: frozenset[StaffRole] = frozenset({StaffRole.administrator, StaffRole.manager})
HOUSEKEEPING_ROLES: frozenset[StaffRole] = frozenset({StaffRole.housekeeper, StaffRole.manager})


async def list_staff(*, connection: asyncpg.Connection, hotel_id: int, active: bool | None) -> list[StaffMember]:
    await catalog.require_hotel(connection=connection, hotel_id=hotel_id)
    return await staff_repo.list_staff(connection=connection, hotel_id=hotel_id, active=active)


async def create_staff(
    *, connection: asyncpg.Connection, hotel_id: int, full_name: str, role: StaffRole
) -> StaffMember:
    await catalog.require_hotel(connection=connection, hotel_id=hotel_id)
    return await staff_repo.create_staff(connection=connection, hotel_id=hotel_id, full_name=full_name, role=role)


async def dismiss_staff(*, connection: asyncpg.Connection, staff_id: int) -> StaffMember:
    employee = await staff_repo.dismiss_staff(connection=connection, staff_id=staff_id)
    return require_found(result=employee, message='Сотрудник не найден')


async def require_staff(
    *,
    connection: asyncpg.Connection,
    staff_id: int,
    hotel_id: int,
    roles: frozenset[StaffRole],
) -> None:
    employee = await staff_repo.lock_staff(connection=connection, staff_id=staff_id)
    employee = require_found(result=employee, message='Сотрудник не найден')
    if employee.dismissed_at is not None:
        raise Conflict(code='staff_inactive', message='Сотрудник уволен')
    if employee.hotel_id != hotel_id:
        raise Conflict(code='staff_wrong_hotel', message='Сотрудник работает в другой гостинице')
    if employee.role not in roles:
        raise Conflict(code='staff_role_forbidden', message='Роль сотрудника не позволяет выполнить операцию')
    await staff_repo.set_actor(connection=connection, staff_id=staff_id)
