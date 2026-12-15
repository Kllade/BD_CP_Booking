import asyncpg

from hotel_booking.domain import Page
from hotel_booking.finance import PaymentAmount, Refund, RefundReason, RefundStatus
from hotel_booking.repositories.mappers import refund_mapper


async def list_booking_refunds(*, connection: asyncpg.Connection, booking_id: int) -> list[Refund]:
    rows = await connection.fetch('SELECT * FROM refunds WHERE booking_id = $1 ORDER BY id', booking_id)
    return [refund_mapper(row) for row in rows]


async def list_hotel_refunds(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    status: RefundStatus | None,
    page: Page,
) -> list[Refund]:
    rows = await connection.fetch(
        """
        SELECT refund.*
        FROM refunds AS refund
        JOIN bookings AS booking ON booking.id = refund.booking_id
        WHERE booking.hotel_id = $1 AND ($2::refund_status IS NULL OR refund.status = $2)
        ORDER BY refund.created_at, refund.id
        LIMIT $3 OFFSET $4
        """,
        hotel_id,
        status,
        page.limit,
        page.offset,
    )
    return [refund_mapper(row) for row in rows]


async def refundable_payments(*, connection: asyncpg.Connection, booking_id: int) -> list[PaymentAmount]:
    rows = await connection.fetch(
        """
        SELECT payment.id, payment.amount - COALESCE((
            SELECT sum(refund.amount) FROM refunds AS refund WHERE refund.payment_id = payment.id
        ), 0.00) AS amount
        FROM payments AS payment
        WHERE payment.booking_id = $1 AND payment.status = 'succeeded'
        ORDER BY payment.id DESC
        """,
        booking_id,
    )
    return [PaymentAmount(payment_id=row['id'], amount=row['amount']) for row in rows]


async def create_refunds(
    *,
    connection: asyncpg.Connection,
    booking_id: int,
    room_id: int | None,
    reason: RefundReason,
    allocations: list[PaymentAmount],
) -> None:
    await connection.execute(
        """
        INSERT INTO refunds (booking_id, room_id, reason, payment_id, amount)
        SELECT $1, $2, $3, payment_id, amount
        FROM unnest($4::bigint[], $5::numeric[]) WITH ORDINALITY AS item(payment_id, amount, position)
        ORDER BY position
        """,
        booking_id,
        room_id,
        reason,
        [allocation.payment_id for allocation in allocations],
        [allocation.amount for allocation in allocations],
    )


async def get_refund(*, connection: asyncpg.Connection, refund_id: int, for_update: bool = False) -> Refund | None:
    query = 'SELECT * FROM refunds WHERE id = $1'
    if for_update:
        query += ' FOR UPDATE'
    row = await connection.fetchrow(query, refund_id)
    return refund_mapper(row) if row is not None else None


async def complete_refund(
    *, connection: asyncpg.Connection, refund_id: int, staff_id: int, provider_ref: str | None
) -> Refund:
    row = await connection.fetchrow(
        """
        UPDATE refunds
        SET status = 'completed', completed_at = GREATEST(created_at, statement_timestamp()),
            processed_by = $2, provider_ref = $3
        WHERE id = $1
        RETURNING *
        """,
        refund_id,
        staff_id,
        provider_ref,
    )
    return refund_mapper(row)
