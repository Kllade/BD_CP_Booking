from asyncio import TaskGroup
from datetime import date
from decimal import Decimal

import asyncpg

from hotel_booking.domain import (
    AvailableRoom,
    Conflict,
    Guest,
    Hotel,
    InvalidRequest,
    NotFound,
    Page,
    Rate,
    RateHistoryEntry,
    RateVersion,
    Room,
    RoomSort,
    RoomType,
)
from hotel_booking.repositories import bookings as booking_repo
from hotel_booking.repositories import catalog as catalog_repo
from hotel_booking.services.validation import require_found, validate_dates


async def list_hotels(connection: asyncpg.Connection) -> list[Hotel]:
    return await catalog_repo.list_hotels(connection)


async def create_hotel(*, connection: asyncpg.Connection, name: str, city: str) -> Hotel:
    return await catalog_repo.create_hotel(connection=connection, name=name, city=city)


async def get_hotel(*, connection: asyncpg.Connection, hotel_id: int) -> Hotel:
    hotel = await catalog_repo.get_hotel(db=connection, hotel_id=hotel_id)
    return require_found(result=hotel, message='Гостиница не найдена')


async def update_hotel(*, connection: asyncpg.Connection, hotel_id: int, name: str, city: str) -> Hotel:
    hotel = await catalog_repo.update_hotel(connection=connection, hotel_id=hotel_id, name=name, city=city)
    return require_found(result=hotel, message='Гостиница не найдена')


async def list_room_types(connection: asyncpg.Connection) -> list[RoomType]:
    return await catalog_repo.list_room_types(connection)


async def create_room_type(*, connection: asyncpg.Connection, name: str, capacity: int) -> RoomType:
    try:
        return await catalog_repo.create_room_type(connection=connection, name=name, capacity=capacity)
    except asyncpg.UniqueViolationError as exc:
        raise Conflict(code='duplicate_room_type', message='Тип номера с таким названием уже существует') from exc


async def get_room_type(*, connection: asyncpg.Connection, type_id: int) -> RoomType:
    room_type = await catalog_repo.get_room_type(db=connection, type_id=type_id)
    return require_found(result=room_type, message='Тип номера не найден')


async def update_room_type(*, connection: asyncpg.Connection, type_id: int, name: str, capacity: int) -> RoomType:
    async with connection.transaction():
        await catalog_repo.lock_rooms_of_type(connection=connection, type_id=type_id)
        if await booking_repo.has_bookings_over_capacity(
            connection=connection, room_type_id=type_id, capacity=capacity
        ):
            raise Conflict(code='capacity_below_bookings', message='В действующих бронях больше гостей, чем мест')
        try:
            room_type = await catalog_repo.update_room_type(
                connection=connection, type_id=type_id, name=name, capacity=capacity
            )
        except asyncpg.UniqueViolationError as exc:
            raise Conflict(code='duplicate_room_type', message='Тип номера с таким названием уже существует') from exc
        return require_found(result=room_type, message='Тип номера не найден')


async def delete_room_type(*, connection: asyncpg.Connection, type_id: int) -> None:
    try:
        deleted = await catalog_repo.delete_room_type(connection=connection, type_id=type_id)
    except asyncpg.ForeignKeyViolationError as exc:
        raise Conflict(code='room_type_in_use', message='Этот тип есть у номеров или в бронях') from exc
    if not deleted:
        raise NotFound(code='not_found', message='Тип номера не найден')


async def list_rooms(*, connection: asyncpg.Connection, hotel_id: int) -> list[Room]:
    await require_hotel(connection=connection, hotel_id=hotel_id)
    return await catalog_repo.list_rooms(connection=connection, hotel_id=hotel_id)


async def create_room(
    *,
    pool: asyncpg.Pool,
    hotel_id: int,
    room_type_id: int,
    number: str,
) -> Room:
    async with TaskGroup() as group:
        hotel_task = group.create_task(catalog_repo.get_hotel(db=pool, hotel_id=hotel_id))
        room_type_task = group.create_task(catalog_repo.get_room_type(db=pool, type_id=room_type_id))
    require_found(result=hotel_task.result(), message='Гостиница не найдена')
    require_found(result=room_type_task.result(), message='Тип номера не найден')

    async with pool.acquire() as connection:
        try:
            return await catalog_repo.create_room(
                connection=connection,
                hotel_id=hotel_id,
                room_type_id=room_type_id,
                number=number,
            )
        except asyncpg.UniqueViolationError as exc:
            raise Conflict(code='duplicate_room_number', message='Такой номер уже есть в гостинице') from exc


async def get_room(*, connection: asyncpg.Connection, hotel_id: int, room_id: int) -> Room:
    room = await catalog_repo.get_room(connection=connection, room_id=room_id)
    if room is None or room.hotel_id != hotel_id:
        raise NotFound(code='not_found', message='Номер гостиницы не найден')
    return room


async def update_room(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    room_id: int,
    room_type_id: int,
    number: str,
) -> Room:
    await _require_room_type(connection=connection, type_id=room_type_id)
    try:
        room = await catalog_repo.update_room(
            connection=connection,
            hotel_id=hotel_id,
            room_id=room_id,
            room_type_id=room_type_id,
            number=number,
        )
    except asyncpg.UniqueViolationError as exc:
        raise Conflict(code='duplicate_room_number', message='Такой номер уже есть в гостинице') from exc
    return require_found(result=room, message='Номер гостиницы не найден')


async def delete_room(*, connection: asyncpg.Connection, hotel_id: int, room_id: int) -> None:
    try:
        deleted = await catalog_repo.delete_room(connection=connection, hotel_id=hotel_id, room_id=room_id)
    except asyncpg.ForeignKeyViolationError as exc:
        raise Conflict(code='room_in_use', message='Номер уже бронировали, выведите его из фонда') from exc
    if not deleted:
        raise NotFound(code='not_found', message='Номер гостиницы не найден')


async def decommission_room(
    *, connection: asyncpg.Connection, hotel_id: int, room_id: int, decommissioned_on: date | None
) -> Room:
    async with connection.transaction():
        room = await catalog_repo.lock_hotel_room(connection=connection, hotel_id=hotel_id, room_id=room_id)
        require_found(result=room, message='Номер гостиницы не найден')
        if decommissioned_on is not None and await booking_repo.has_bookings_from(
            connection=connection, room_id=room_id, from_date=decommissioned_on
        ):
            raise Conflict(code='room_has_bookings', message='На этот период у номера есть действующие брони')
        return await catalog_repo.set_decommissioned_on(
            connection=connection, room_id=room_id, decommissioned_on=decommissioned_on
        )


async def list_rates(*, connection: asyncpg.Connection, room_id: int) -> list[RateHistoryEntry]:
    room = await catalog_repo.get_room(connection=connection, room_id=room_id)
    require_found(result=room, message='Номер не найден')
    return await catalog_repo.list_rates(connection=connection, room_id=room_id)


async def get_rate(*, connection: asyncpg.Connection, room_id: int, on_date: date) -> Rate:
    rate = await catalog_repo.get_rate(connection=connection, room_id=room_id, on_date=on_date)
    return require_found(result=rate, message='Тариф на выбранную дату не найден')


async def add_rate(
    *,
    connection: asyncpg.Connection,
    room_id: int,
    valid_from: date,
    nightly_rate: Decimal,
) -> RateVersion:
    async with connection.transaction():
        if not await catalog_repo.lock_rooms(connection=connection, room_ids=[room_id]):
            raise NotFound(code='not_found', message='Номер не найден')
        try:
            rate = await catalog_repo.add_rate(
                connection=connection,
                room_id=room_id,
                valid_from=valid_from,
                nightly_rate=nightly_rate,
            )
        except asyncpg.CheckViolationError as exc:
            if exc.constraint_name != 'room_rates_not_backdated':
                raise
            raise InvalidRequest(code='rate_in_past', message='Тариф нельзя ввести задним числом') from exc
        if rate is None:
            raise Conflict(code='duplicate_rate', message='Тариф с такой датой начала уже существует')
        return rate


async def list_available_rooms(
    *,
    connection: asyncpg.Connection,
    city: str,
    check_in: date,
    check_out: date,
    guest_count: int,
    sort: RoomSort,
    page: Page,
) -> list[AvailableRoom]:
    validate_dates(check_in=check_in, check_out=check_out)
    if guest_count < 1:
        raise InvalidRequest(code='invalid_guest_count', message='Укажите количество гостей')
    return await catalog_repo.list_available_rooms(
        connection=connection,
        city=city,
        check_in=check_in,
        check_out=check_out,
        guest_count=guest_count,
        sort=sort,
        page=page,
    )


async def create_guest(*, connection: asyncpg.Connection, full_name: str, email: str, phone: str | None) -> Guest:
    guest = await catalog_repo.create_guest(
        connection=connection, full_name=full_name, email=email.lower(), phone=phone
    )
    if guest is None:
        raise Conflict(code='duplicate_guest', message='Гость с такой электронной почтой уже зарегистрирован')
    return guest


async def get_guest(*, connection: asyncpg.Connection, guest_id: int) -> Guest:
    guest = await catalog_repo.get_guest(connection=connection, guest_id=guest_id)
    return require_found(result=guest, message='Гость не найден')


async def update_guest(
    *, connection: asyncpg.Connection, guest_id: int, full_name: str, email: str, phone: str | None
) -> Guest:
    try:
        guest = await catalog_repo.update_guest(
            connection=connection, guest_id=guest_id, full_name=full_name, email=email.lower(), phone=phone
        )
    except asyncpg.UniqueViolationError as exc:
        raise Conflict(code='duplicate_guest', message='Гость с такой электронной почтой уже зарегистрирован') from exc
    return require_found(result=guest, message='Гость не найден')


async def delete_guest(*, connection: asyncpg.Connection, guest_id: int) -> None:
    try:
        deleted = await catalog_repo.delete_guest(connection=connection, guest_id=guest_id)
    except asyncpg.ForeignKeyViolationError as exc:
        raise Conflict(code='guest_in_use', message='У гостя есть брони, удалить его нельзя') from exc
    if not deleted:
        raise NotFound(code='not_found', message='Гость не найден')


async def require_guest(*, connection: asyncpg.Connection, guest_id: int) -> None:
    guest = await catalog_repo.get_guest(connection=connection, guest_id=guest_id)
    require_found(result=guest, message='Гость не найден')


async def require_hotel(*, connection: asyncpg.Connection, hotel_id: int) -> None:
    hotel = await catalog_repo.get_hotel(db=connection, hotel_id=hotel_id)
    require_found(result=hotel, message='Гостиница не найдена')


async def _require_room_type(*, connection: asyncpg.Connection, type_id: int) -> None:
    room_type = await catalog_repo.get_room_type(db=connection, type_id=type_id)
    require_found(result=room_type, message='Тип номера не найден')
