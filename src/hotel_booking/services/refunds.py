import asyncpg

from hotel_booking.domain import Conflict, InvalidRequest, Page
from hotel_booking.finance import PaymentAmount, PaymentMethod, Refund, RefundReason, RefundStatus
from hotel_booking.repositories import payments as payment_repo
from hotel_booking.repositories import refunds as refund_repo
from hotel_booking.services import catalog, staff
from hotel_booking.services.validation import require_found, require_locked_booking


async def settle_overpayment(
    *,
    connection: asyncpg.Connection,
    booking_id: int,
    reason: RefundReason,
    room_id: int | None = None,
) -> None:
    """Reserve refunds for any excess under the caller's booking lock."""
    balance = await payment_repo.get_balance(connection=connection, booking_id=booking_id)
    balance = require_found(result=balance, message='Бронь не найдена')
    excess = balance.paid_amount - balance.refunded_amount - balance.total_amount
    if excess <= 0:
        return
    allocations: list[PaymentAmount] = []
    for payment in await refund_repo.refundable_payments(connection=connection, booking_id=booking_id):
        if payment.amount <= 0:
            continue
        amount = min(payment.amount, excess)
        allocations.append(PaymentAmount(payment_id=payment.payment_id, amount=amount))
        excess -= amount
        if excess == 0:
            break
    await refund_repo.create_refunds(
        connection=connection, booking_id=booking_id, room_id=room_id, reason=reason, allocations=allocations
    )


async def list_hotel_refunds(
    *, connection: asyncpg.Connection, hotel_id: int, status: RefundStatus | None, page: Page
) -> list[Refund]:
    await catalog.require_hotel(connection=connection, hotel_id=hotel_id)
    return await refund_repo.list_hotel_refunds(connection=connection, hotel_id=hotel_id, status=status, page=page)


async def complete_refund(
    *, connection: asyncpg.Connection, refund_id: int, staff_id: int, provider_ref: str | None
) -> Refund:
    async with connection.transaction():
        reference = await refund_repo.get_refund(connection=connection, refund_id=refund_id)
        reference = require_found(result=reference, message='Возврат не найден')
        booking = await require_locked_booking(connection=connection, booking_id=reference.booking_id)
        await staff.require_staff(
            connection=connection, staff_id=staff_id, hotel_id=booking.hotel_id, roles=staff.RECEPTION_ROLES
        )
        refund = await refund_repo.get_refund(connection=connection, refund_id=refund_id, for_update=True)
        refund = require_found(result=refund, message='Возврат не найден')
        payment = await payment_repo.get_payment(connection=connection, payment_id=refund.payment_id)
        payment = require_found(result=payment, message='Платёж не найден')
        _validate_provider_ref(method=payment.method, provider_ref=provider_ref)
        if refund.status == RefundStatus.completed:
            return refund
        try:
            return await refund_repo.complete_refund(
                connection=connection, refund_id=refund_id, staff_id=staff_id, provider_ref=provider_ref
            )
        except asyncpg.UniqueViolationError as exc:
            raise Conflict(code='provider_ref_conflict', message='Идентификатор возврата уже используется') from exc


def _validate_provider_ref(*, method: PaymentMethod, provider_ref: str | None) -> None:
    if method == PaymentMethod.card and provider_ref is None:
        raise InvalidRequest(code='provider_ref_required', message='Укажите идентификатор возврата у провайдера')
    if method == PaymentMethod.cash and provider_ref is not None:
        raise InvalidRequest(code='invalid_refund', message='У наличного возврата нет идентификатора провайдера')
