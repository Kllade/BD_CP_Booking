from datetime import date

import asyncpg

from hotel_booking.domain import (
    BookingPosition,
    BookingStatus,
    Conflict,
    HousekeepingStatus,
    HousekeepingTask,
    LockedBooking,
    Page,
    RoomReadiness,
    RoomStay,
)
from hotel_booking.repositories import catalog as catalog_repo
from hotel_booking.repositories import stays as stay_repo
from hotel_booking.services import bookings, catalog, jobs, staff
from hotel_booking.services.validation import require_found, require_locked_booking

CLEANING_TRANSITIONS: frozenset[tuple[HousekeepingStatus, HousekeepingStatus]] = frozenset(
    {
        (HousekeepingStatus.pending, HousekeepingStatus.in_progress),
        (HousekeepingStatus.in_progress, HousekeepingStatus.done),
    }
)


async def check_in(*, connection: asyncpg.Connection, booking_id: int, room_id: int, staff_id: int) -> RoomStay:
    async with connection.transaction():
        booking = await _lock_reception_booking(connection=connection, booking_id=booking_id, staff_id=staff_id)
        current = booking.status
        position = await _lock_active_position(connection=connection, booking_id=booking_id, room_id=room_id)
        stay = await stay_repo.get_stay(connection=connection, booking_id=booking_id, room_id=room_id)
        if stay is not None and stay.checked_out_at is None:
            return stay
        if stay is not None or current not in {BookingStatus.confirmed, BookingStatus.checked_in}:
            raise Conflict(code='check_in_not_allowed', message='В этот номер по данной брони заселиться нельзя')
        if not position.check_in <= date.today() < position.check_out:
            raise Conflict(code='outside_stay_dates', message='Заселить гостя можно только в даты брони')
        await _require_ready_room(connection=connection, room_id=room_id)
        result = await stay_repo.create_stay(
            connection=connection, booking_id=booking_id, room_id=room_id, staff_id=staff_id
        )
        if current == BookingStatus.confirmed:
            await bookings.change_status(connection=connection, booking_id=booking_id, status=BookingStatus.checked_in)
        return result


async def check_out(*, connection: asyncpg.Connection, booking_id: int, room_id: int, staff_id: int) -> RoomStay:
    async with connection.transaction():
        booking = await _lock_reception_booking(connection=connection, booking_id=booking_id, staff_id=staff_id)
        current = booking.status
        await _lock_active_position(connection=connection, booking_id=booking_id, room_id=room_id)
        stay = await stay_repo.get_stay(connection=connection, booking_id=booking_id, room_id=room_id)
        if stay is None:
            raise Conflict(code='check_out_not_allowed', message='Гость ещё не заселён в номер')
        if stay.checked_out_at is not None:
            return stay
        if current != BookingStatus.checked_in:
            raise Conflict(code='check_out_not_allowed', message='Бронь должна быть в статусе проживания')
        closed = await stay_repo.close_stay(connection=connection, stay_id=stay.id, staff_id=staff_id)
        task_id = await stay_repo.create_cleaning_task(connection=connection, stay_id=stay.id)
        await jobs.enqueue_cleaning_required(connection=connection, task_id=task_id)
        await bookings.reconcile_status(connection=connection, booking_id=booking_id, current=current)
        return closed


async def list_cleaning_tasks(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    status: HousekeepingStatus | None,
    page: Page,
) -> list[HousekeepingTask]:
    await catalog.require_hotel(connection=connection, hotel_id=hotel_id)
    return await stay_repo.list_cleaning_tasks(connection=connection, hotel_id=hotel_id, status=status, page=page)


async def change_cleaning_status(
    *,
    connection: asyncpg.Connection,
    task_id: int,
    status: HousekeepingStatus,
    staff_id: int,
) -> HousekeepingTask:
    async with connection.transaction():
        task = await _get_cleaning_task(connection=connection, task_id=task_id)
        await require_locked_booking(connection=connection, booking_id=task.booking_id)
        await catalog_repo.lock_rooms(connection=connection, room_ids=[task.room_id])
        await staff.require_staff(
            connection=connection, staff_id=staff_id, hotel_id=task.hotel_id, roles=staff.HOUSEKEEPING_ROLES
        )
        task = await _get_cleaning_task(connection=connection, task_id=task_id)
        current = task.status
        if task.assigned_to is not None and task.assigned_to != staff_id:
            raise Conflict(code='cleaning_assigned_to_other', message='Уборку ведёт другой сотрудник')
        if current == status:
            return task
        if (current, status) not in CLEANING_TRANSITIONS:
            raise Conflict(code='invalid_cleaning_state', message='Уборку нужно начать перед завершением')
        return await stay_repo.update_cleaning_status(
            connection=connection,
            task_id=task_id,
            status=status,
            staff_id=staff_id,
        )


async def _lock_active_position(*, connection: asyncpg.Connection, booking_id: int, room_id: int) -> BookingPosition:
    position = await bookings.require_position(connection=connection, booking_id=booking_id, room_id=room_id)
    if position.cancelled_at is not None:
        raise Conflict(code='room_cancelled', message='Номер отменён в этой брони')
    await catalog_repo.lock_rooms(connection=connection, room_ids=[room_id])
    return position


async def _lock_reception_booking(*, connection: asyncpg.Connection, booking_id: int, staff_id: int) -> LockedBooking:
    booking = await require_locked_booking(connection=connection, booking_id=booking_id)
    await staff.require_staff(
        connection=connection, staff_id=staff_id, hotel_id=booking.hotel_id, roles=staff.RECEPTION_ROLES
    )
    return booking


async def _require_ready_room(*, connection: asyncpg.Connection, room_id: int) -> None:
    readiness = await stay_repo.get_room_readiness(connection=connection, room_id=room_id)
    if readiness == RoomReadiness.occupied:
        raise Conflict(code='room_occupied', message='В номере ещё проживает другой гость')
    if readiness == RoomReadiness.cleaning_required:
        raise Conflict(code='cleaning_required', message='Сначала завершите уборку номера')


async def _get_cleaning_task(*, connection: asyncpg.Connection, task_id: int) -> HousekeepingTask:
    task = await stay_repo.get_cleaning_task(connection=connection, task_id=task_id)
    return require_found(result=task, message='Задача на уборку не найдена')
