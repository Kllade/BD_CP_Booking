from fastapi import APIRouter, status

from hotel_booking.finance import RefundStatus
from hotel_booking.services import payments, refunds
from hotel_booking.web.dependencies import Connection, Pagination, PathId
from hotel_booking.web.mappers import payment_details_mapper, response_list_mapper, response_mapper
from hotel_booking.web.schemas import (
    BookingBalanceResponse,
    PaymentDetailsResponse,
    PaymentRequest,
    PaymentResponse,
    PaymentResultRequest,
    RefundCompletionRequest,
    RefundResponse,
)

router: APIRouter = APIRouter()


@router.get('/bookings/{booking_id}/balance', tags=['payments'], summary='Баланс брони')
async def get_balance(*, connection: Connection, booking_id: PathId) -> BookingBalanceResponse:
    balance = await payments.get_balance(connection=connection, booking_id=booking_id)
    return response_mapper(model=BookingBalanceResponse, entity=balance)


@router.get('/bookings/{booking_id}/payments', tags=['payments'], summary='Платежи и возвраты по брони')
async def list_payments(*, connection: Connection, booking_id: PathId) -> list[PaymentDetailsResponse]:
    details = await payments.list_payments(connection=connection, booking_id=booking_id)
    return [payment_details_mapper(payment) for payment in details]


@router.post(
    '/bookings/{booking_id}/payments', tags=['payments'], status_code=status.HTTP_201_CREATED, summary='Принять платёж'
)
async def create_payment(*, connection: Connection, booking_id: PathId, request: PaymentRequest) -> PaymentResponse:
    payment = await payments.create_payment(
        connection=connection,
        booking_id=booking_id,
        amount=request.amount,
        method=request.method,
        provider_ref=request.provider_ref,
        staff_id=request.staff_id,
    )
    return response_mapper(model=PaymentResponse, entity=payment)


@router.post('/payments/{payment_id}/result', tags=['payments'], summary='Принять результат карточного платежа')
async def finish_payment(
    *, connection: Connection, payment_id: PathId, request: PaymentResultRequest
) -> PaymentResponse:
    payment = await payments.finish_payment(connection=connection, payment_id=payment_id, status=request.status)
    return response_mapper(model=PaymentResponse, entity=payment)


@router.get('/hotels/{hotel_id}/refunds', tags=['refunds'], summary='Список возвратов гостиницы')
async def list_refunds(
    *, connection: Connection, hotel_id: PathId, page: Pagination, status: RefundStatus | None = None
) -> list[RefundResponse]:
    items = await refunds.list_hotel_refunds(connection=connection, hotel_id=hotel_id, status=status, page=page)
    return response_list_mapper(model=RefundResponse, entities=items)


@router.post('/refunds/{refund_id}/complete', tags=['refunds'], summary='Провести возврат')
async def complete_refund(
    *, connection: Connection, refund_id: PathId, request: RefundCompletionRequest
) -> RefundResponse:
    refund = await refunds.complete_refund(
        connection=connection, refund_id=refund_id, staff_id=request.staff_id, provider_ref=request.provider_ref
    )
    return response_mapper(model=RefundResponse, entity=refund)
