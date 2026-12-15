from datetime import date

import asyncpg

from hotel_booking.domain import (
    BookingDetails,
    BookingPosition,
    BookingRequest,
    BookingReservation,
    BookingSort,
    BookingStatus,
    BookingStatusChange,
    BookingSummary,
    Conflict,
    InvalidRequest,
    Page,
    RoomPrice,
)
from hotel_booking.finance import RefundReason
from hotel_booking.repositories import bookings as booking_repo
from hotel_booking.repositories import catalog as catalog_repo
from hotel_booking.repositories import stays as stay_repo
from hotel_booking.services import catalog, refunds, staff
from hotel_booking.services.validation import require_found, require_locked_booking, validate_dates

CANCELLABLE_BOOKING_STATUSES: frozenset[BookingStatus] = frozenset({BookingStatus.pending, BookingStatus.confirmed})
CANCELLABLE_ROOM_STATUSES: frozenset[BookingStatus] = CANCELLABLE_BOOKING_STATUSES | {BookingStatus.checked_in}


def validate_request(request: BookingRequest) -> None:
    validate_dates(check_in=request.check_in, check_out=request.check_out)
    if request.check_in < date.today():
        raise InvalidRequest(code='past_check_in', message='Дата заезда уже прошла')
    if not request.room_ids or len(set(request.room_ids)) != len(request.room_ids):
        raise InvalidRequest(code='invalid_room_ids', message='Выберите номера без повторов')
    if request.guest_count < 1:
        raise InvalidRequest(code='invalid_guest_count', message='Укажите количество гостей')


async def quote_available_rooms(*, connection: asyncpg.Connection, request: BookingRequest) -> list[RoomPrice]:
    quotes = await catalog_repo.get_room_quotes(
        connection=connection,
        hotel_id=request.hotel_id,
        room_ids=request.room_ids,
        check_in=request.check_in,
        check_out=request.check_out,
    )
    if len(quotes) != len(request.room_ids):
        raise InvalidRequest(code='invalid_rooms', message='Все выбранные номера должны быть в указанной гостинице')
    if any(quote.commissioned_on > request.check_in for quote in quotes):
        raise Conflict(code='room_not_commissioned', message='Один из номеров ещё не введён в фонд на выбранные даты')
    if any(quote.decommissioned_on is not None and request.check_out > quote.decommissioned_on for quote in quotes):
        raise Conflict(code='room_decommissioned', message='Один из номеров выведен из продажи на выбранные даты')
    if sum(quote.capacity for quote in quotes) < request.guest_count:
        raise InvalidRequest(code='insufficient_capacity', message='В выбранных номерах недостаточно мест')
    prices: list[RoomPrice] = []
    for quote in quotes:
        if quote.nightly_rate is None:
            raise Conflict(code='rate_unavailable', message='Для одного из номеров нет тарифа на дату заезда')
        prices.append(RoomPrice(room_id=quote.room_id, nightly_rate=quote.nightly_rate))
    if any(quote.has_conflict for quote in quotes):
        raise Conflict(code='rooms_unavailable', message='Один из номеров уже занят на выбранные даты')
    return prices


async def reserve_booking(*, connection: asyncpg.Connection, request: BookingRequest) -> BookingReservation:
    """Reserve rooms in the caller's transaction."""
    validate_request(request)
    await catalog.require_guest(connection=connection, guest_id=request.guest_id)
    await catalog_repo.lock_rooms(connection=connection, room_ids=request.room_ids)
    prices = await quote_available_rooms(connection=connection, request=request)
    booking_id = await booking_repo.create_booking(
        connection=connection,
        hotel_id=request.hotel_id,
        guest_id=request.guest_id,
        guest_count=request.guest_count,
    )
    await booking_repo.create_positions(
        connection=connection,
        booking_id=booking_id,
        hotel_id=request.hotel_id,
        check_in=request.check_in,
        check_out=request.check_out,
        prices=prices,
    )
    total_amount = await booking_repo.get_total(connection=connection, booking_id=booking_id)
    return BookingReservation(booking_id=booking_id, total_amount=total_amount)


async def get_booking(*, connection: asyncpg.Connection, booking_id: int) -> BookingDetails:
    return await _get_details(connection=connection, booking_id=booking_id)


async def guest_bookings(
    *, connection: asyncpg.Connection, guest_id: int, sort: BookingSort, page: Page
) -> list[BookingSummary]:
    await catalog.require_guest(connection=connection, guest_id=guest_id)
    return await booking_repo.list_bookings(connection=connection, guest_id=guest_id, sort=sort, page=page)


async def hotel_bookings(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    status: BookingStatus | None,
    sort: BookingSort,
    page: Page,
) -> list[BookingSummary]:
    await catalog.require_hotel(connection=connection, hotel_id=hotel_id)
    return await booking_repo.list_bookings(
        connection=connection, hotel_id=hotel_id, status=status, sort=sort, page=page
    )


async def get_history(*, connection: asyncpg.Connection, booking_id: int) -> list[BookingStatusChange]:
    history = await booking_repo.list_history(connection=connection, booking_id=booking_id)
    return require_found(result=history, message='Бронь не найдена')


async def change_status(*, connection: asyncpg.Connection, booking_id: int, status: BookingStatus) -> None:
    """Change the status; a trigger journals it with the employee verified in this transaction."""
    await booking_repo.update_status(connection=connection, booking_id=booking_id, status=status)


async def decide_booking(
    *, connection: asyncpg.Connection, booking_id: int, decision: BookingStatus, staff_id: int
) -> BookingDetails:
    if decision not in {BookingStatus.confirmed, BookingStatus.cancelled}:
        raise InvalidRequest(code='invalid_decision', message='Заявку можно подтвердить или отклонить')
    async with connection.transaction():
        booking = await require_locked_booking(connection=connection, booking_id=booking_id)
        current = booking.status
        await staff.require_staff(
            connection=connection, staff_id=staff_id, hotel_id=booking.hotel_id, roles=staff.RECEPTION_ROLES
        )
        if current == decision:
            return await _get_details(connection=connection, booking_id=booking_id)
        if current != BookingStatus.pending:
            raise Conflict(code='invalid_booking_state', message='Решение можно принять только по новой заявке')
        if decision == BookingStatus.cancelled:
            await _cancel_all_positions(connection=connection, booking_id=booking_id)
            await refunds.settle_overpayment(
                connection=connection, booking_id=booking_id, reason=RefundReason.booking_cancelled
            )
        await change_status(connection=connection, booking_id=booking_id, status=decision)
        return await _get_details(connection=connection, booking_id=booking_id)


async def cancel_booking(*, connection: asyncpg.Connection, booking_id: int, staff_id: int | None) -> BookingDetails:
    async with connection.transaction():
        booking = await require_locked_booking(connection=connection, booking_id=booking_id)
        current = booking.status
        await _require_cancelling_staff(connection=connection, hotel_id=booking.hotel_id, staff_id=staff_id)
        if current == BookingStatus.cancelled:
            return await _get_details(connection=connection, booking_id=booking_id)
        if current not in CANCELLABLE_BOOKING_STATUSES:
            raise Conflict(code='invalid_booking_state', message='Бронь целиком можно отменить до заселения')
        await _cancel_all_positions(connection=connection, booking_id=booking_id)
        await change_status(connection=connection, booking_id=booking_id, status=BookingStatus.cancelled)
        await refunds.settle_overpayment(
            connection=connection, booking_id=booking_id, reason=RefundReason.booking_cancelled
        )
        return await _get_details(connection=connection, booking_id=booking_id)


async def cancel_room(
    *, connection: asyncpg.Connection, booking_id: int, room_id: int, staff_id: int | None
) -> BookingDetails:
    async with connection.transaction():
        booking = await require_locked_booking(connection=connection, booking_id=booking_id)
        current = booking.status
        await _require_cancelling_staff(connection=connection, hotel_id=booking.hotel_id, staff_id=staff_id)
        position = await require_position(connection=connection, booking_id=booking_id, room_id=room_id)
        if position.cancelled_at is not None:
            return await _get_details(connection=connection, booking_id=booking_id)
        await catalog_repo.lock_rooms(connection=connection, room_ids=[room_id])
        stay = await stay_repo.get_stay(connection=connection, booking_id=booking_id, room_id=room_id)
        if stay is not None or current not in CANCELLABLE_ROOM_STATUSES:
            raise Conflict(code='invalid_booking_state', message='Отменить номер можно до заселения')
        await booking_repo.cancel_positions(connection=connection, booking_id=booking_id, room_ids=[room_id])
        await reconcile_status(connection=connection, booking_id=booking_id, current=current)
        await refunds.settle_overpayment(
            connection=connection, booking_id=booking_id, reason=RefundReason.room_cancelled, room_id=room_id
        )
        return await _get_details(connection=connection, booking_id=booking_id)


async def reconcile_status(*, connection: asyncpg.Connection, booking_id: int, current: BookingStatus) -> None:
    counts = await booking_repo.get_position_counts(connection=connection, booking_id=booking_id)
    if counts.active == 0:
        await change_status(connection=connection, booking_id=booking_id, status=BookingStatus.cancelled)
    elif current == BookingStatus.checked_in and counts.unfinished == 0:
        await change_status(connection=connection, booking_id=booking_id, status=BookingStatus.checked_out)


async def require_position(*, connection: asyncpg.Connection, booking_id: int, room_id: int) -> BookingPosition:
    position = await booking_repo.get_position(connection=connection, booking_id=booking_id, room_id=room_id)
    return require_found(result=position, message='Номер не входит в эту бронь')


async def _cancel_all_positions(*, connection: asyncpg.Connection, booking_id: int) -> None:
    room_ids = await booking_repo.list_active_room_ids(connection=connection, booking_id=booking_id)
    await catalog_repo.lock_rooms(connection=connection, room_ids=room_ids)
    await booking_repo.cancel_positions(connection=connection, booking_id=booking_id, room_ids=room_ids)


async def _require_cancelling_staff(*, connection: asyncpg.Connection, hotel_id: int, staff_id: int | None) -> None:
    if staff_id is not None:
        await staff.require_staff(
            connection=connection, staff_id=staff_id, hotel_id=hotel_id, roles=staff.RECEPTION_ROLES
        )


async def _get_details(*, connection: asyncpg.Connection, booking_id: int) -> BookingDetails:
    details = await booking_repo.get_booking_details(connection=connection, booking_id=booking_id)
    return require_found(result=details, message='Бронь не найдена')
