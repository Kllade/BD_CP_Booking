from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum


class PaymentMethod(StrEnum):
    """Payment instrument used to pay for a booking."""

    card = 'card'
    """Card payment handled by the provider."""
    cash = 'cash'
    """Cash payment accepted by an employee."""


class PaymentStatus(StrEnum):
    """Lifecycle of a payment."""

    pending = 'pending'
    """Waiting for a provider result."""
    succeeded = 'succeeded'
    """Money was received."""
    failed = 'failed'
    """The provider rejected the payment."""


class RefundStatus(StrEnum):
    """Lifecycle of a refund."""

    pending = 'pending'
    """Waiting for an employee to complete the refund."""
    completed = 'completed'
    """Money was returned."""


class RefundReason(StrEnum):
    """Business event that caused a refund."""

    room_cancelled = 'room_cancelled'
    """One room position was cancelled."""
    booking_cancelled = 'booking_cancelled'
    """The whole booking was cancelled."""
    overpayment = 'overpayment'
    """A provider confirmed a payment above the current balance."""


@dataclass(frozen=True, slots=True)
class Payment:
    """Stored payment for a booking."""

    id: int
    """Payment identifier."""
    booking_id: int
    """Booking the payment is for."""
    amount: Decimal
    """Payment amount."""
    method: PaymentMethod
    """Payment instrument."""
    status: PaymentStatus
    """Current processing status."""
    provider_ref: str | None
    """Provider reference for a card payment."""
    accepted_by: int | None
    """Employee who accepted a cash payment."""
    created_at: datetime
    """Time when the payment was recorded."""
    completed_at: datetime | None
    """Time when the final outcome was recorded."""


@dataclass(frozen=True, slots=True)
class Refund:
    """Refund linked to its original payment."""

    id: int
    """Refund identifier."""
    booking_id: int
    """Booking the refund belongs to."""
    payment_id: int
    """Payment used to return the money."""
    room_id: int | None
    """Cancelled room that caused this refund, if applicable."""
    amount: Decimal
    """Amount to return."""
    reason: RefundReason
    """Event that caused the refund."""
    status: RefundStatus
    """Current processing status."""
    provider_ref: str | None
    """Provider reference for a completed card refund."""
    processed_by: int | None
    """Employee who completed the refund."""
    created_at: datetime
    """Time when the refund obligation was recorded."""
    completed_at: datetime | None
    """Time when money was returned."""


@dataclass(frozen=True, slots=True)
class BookingBalance:
    """Booking balance based on positions, payments, and refund obligations."""

    total_amount: Decimal
    """Value of uncancelled room positions."""
    paid_amount: Decimal
    """Amount received from successful payments."""
    pending_amount: Decimal
    """Amount reserved by pending card payments."""
    refunded_amount: Decimal
    """Amount promised or already returned."""
    balance_due: Decimal
    """Outstanding amount after payments and refunds."""


@dataclass(frozen=True, slots=True)
class PaymentAmount:
    """A monetary amount allocated to one payment."""

    payment_id: int
    """Payment to which the amount belongs."""
    amount: Decimal
    """Available or allocated amount."""


@dataclass(frozen=True, slots=True)
class PaymentDetails:
    """Payment with the refunds issued against it."""

    payment: Payment
    """Recorded payment."""
    refunds: list[Refund]
    """Refund obligations linked to the payment."""


@dataclass(frozen=True, slots=True)
class DailyPayments:
    """Settled money movements for one UTC date."""

    event_date: date
    """UTC calendar date."""
    paid_amount: Decimal
    """Successful payments completed on this date."""
    refunded_amount: Decimal
    """Refunds completed on this date."""
    net_amount: Decimal
    """Payments received minus money returned on this date."""
    cumulative_net_amount: Decimal
    """Net amount accumulated from the first day of the period."""
    net_amount_change: Decimal | None
    """Difference from the previous day, if the period has an earlier day."""


@dataclass(frozen=True, slots=True)
class DailyRevenueMetrics:
    """ADR and RevPAR for one night of the report period."""

    stay_date: date
    """Date on which the night begins."""
    available_rooms: int
    """Rooms in the hotel's inventory on this date."""
    sold_rooms: int
    """Rooms with a non-cancelled position on this night."""
    revenue: Decimal
    """Sum of the agreed nightly rates for the sold rooms."""
    adr: Decimal | None
    """Average daily rate, if at least one room was sold."""
    revpar: Decimal | None
    """Revenue per available room, if the hotel had rooms."""
    cumulative_revenue: Decimal
    """Revenue accumulated from the first day of the period."""
    revpar_change: Decimal | None
    """Difference from the previous day, if the period has an earlier day."""


@dataclass(frozen=True, slots=True)
class RoomTypeRanking:
    """Room category performance within the report period."""

    room_type_id: int
    """Identifier of the room category."""
    room_type: str
    """Name of the room category."""
    booked_nights: int
    """Number of non-cancelled room nights within the period."""
    revenue: Decimal
    """Sum of the agreed nightly rates for those nights."""
    revenue_rank: int
    """Position by revenue, with ties sharing the same rank."""
    revenue_share_percent: Decimal
    """Share of the hotel revenue in the period, as a percentage."""
