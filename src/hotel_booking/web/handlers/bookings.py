from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Body

from hotel_booking.domain import BookingSort, BookingStatus
from hotel_booking.services import bookings, jobs
from hotel_booking.web.dependencies import Connection, Pagination, PathId
from hotel_booking.web.mappers import booking_details_mapper, booking_request_mapper, response_list_mapper
from hotel_booking.web.schemas import (
    BookingAcceptedResponse,
    BookingCancellationRequest,
    BookingCreateRequest,
    BookingDecisionRequest,
    BookingDetailsResponse,
    BookingHistoryResponse,
    BookingSummaryResponse,
)

router: APIRouter = APIRouter(tags=['bookings'])

DemoBookingRequest = Annotated[
    BookingCreateRequest,
    Body(
        openapi_examples={
            'demo': {
                'summary': 'Две ночи в номерах 105 и 107 с сегодняшнего дня',
                'value': {
                    'guest_id': 1,
                    'hotel_id': 1,
                    'room_ids': [5, 7],
                    'guest_count': 3,
                    'check_in': date.today().isoformat(),
                    'check_out': (date.today() + timedelta(days=2)).isoformat(),
                },
            },
        },
    ),
]


@router.post('/bookings', summary='Зарезервировать номера')
async def submit_booking(*, connection: Connection, request: DemoBookingRequest) -> BookingAcceptedResponse:
    """Удержать номера на выбранные даты и поставить уведомление в очередь."""
    reservation = await jobs.submit_booking(connection=connection, request=booking_request_mapper(request))
    return BookingAcceptedResponse(
        status='ok', booking_id=reservation.booking_id, total_amount=reservation.total_amount
    )


@router.get('/guests/{guest_id}/bookings')
async def guest_bookings(
    *, connection: Connection, guest_id: PathId, page: Pagination, sort: BookingSort = BookingSort.newest
) -> list[BookingSummaryResponse]:
    summaries = await bookings.guest_bookings(connection=connection, guest_id=guest_id, sort=sort, page=page)
    return response_list_mapper(model=BookingSummaryResponse, entities=summaries)


@router.get('/hotels/{hotel_id}/bookings')
async def hotel_bookings(
    *,
    connection: Connection,
    hotel_id: PathId,
    page: Pagination,
    status: BookingStatus | None = None,
    sort: BookingSort = BookingSort.newest,
) -> list[BookingSummaryResponse]:
    summaries = await bookings.hotel_bookings(
        connection=connection, hotel_id=hotel_id, status=status, sort=sort, page=page
    )
    return response_list_mapper(model=BookingSummaryResponse, entities=summaries)


@router.get('/bookings/{booking_id}')
async def get_booking(*, connection: Connection, booking_id: PathId) -> BookingDetailsResponse:
    details = await bookings.get_booking(connection=connection, booking_id=booking_id)
    return booking_details_mapper(details)


@router.get('/bookings/{booking_id}/history')
async def get_history(*, connection: Connection, booking_id: PathId) -> list[BookingHistoryResponse]:
    history = await bookings.get_history(connection=connection, booking_id=booking_id)
    return response_list_mapper(model=BookingHistoryResponse, entities=history)


@router.patch('/bookings/{booking_id}/decision')
async def decide_booking(
    *,
    connection: Connection,
    booking_id: PathId,
    request: BookingDecisionRequest,
) -> BookingDetailsResponse:
    details = await bookings.decide_booking(
        connection=connection, booking_id=booking_id, decision=request.decision, staff_id=request.staff_id
    )
    return booking_details_mapper(details)


@router.post('/bookings/{booking_id}/cancel')
async def cancel_booking(
    *, connection: Connection, booking_id: PathId, request: BookingCancellationRequest | None = None
) -> BookingDetailsResponse:
    details = await bookings.cancel_booking(
        connection=connection, booking_id=booking_id, staff_id=request.staff_id if request is not None else None
    )
    return booking_details_mapper(details)


@router.post('/bookings/{booking_id}/rooms/{room_id}/cancel')
async def cancel_room(
    *, connection: Connection, booking_id: PathId, room_id: PathId, request: BookingCancellationRequest | None = None
) -> BookingDetailsResponse:
    details = await bookings.cancel_room(
        connection=connection,
        booking_id=booking_id,
        room_id=room_id,
        staff_id=request.staff_id if request is not None else None,
    )
    return booking_details_mapper(details)
