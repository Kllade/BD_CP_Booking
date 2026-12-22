import asyncpg

from hotel_booking.domain import (
    AvailableRoom,
    BookingPosition,
    BookingPositionCounts,
    BookingRoom,
    BookingStatus,
    BookingStatusChange,
    BookingSummary,
    BookingValueByRoomType,
    DailyBookingStatusChanges,
    DailyOccupancy,
    DailyPerformance,
    DerivedRefresh,
    Guest,
    GuestCancellations,
    Hotel,
    HousekeepingStatus,
    HousekeepingTask,
    LockedBooking,
    MonthlyRoomTypeRevenue,
    Rate,
    RateHistoryEntry,
    RateVersion,
    Room,
    RoomQuote,
    RoomStay,
    RoomType,
    StaffActivity,
    StaffRole,
)
from hotel_booking.finance import (
    BookingBalance,
    DailyPayments,
    Payment,
    PaymentMethod,
    PaymentStatus,
    Refund,
    RefundReason,
    RefundStatus,
)


def hotel_mapper(row: asyncpg.Record) -> Hotel:
    return Hotel(id=row['id'], name=row['name'], city=row['city'])


def room_type_mapper(row: asyncpg.Record) -> RoomType:
    return RoomType(id=row['id'], name=row['name'], capacity=row['capacity'])


def room_mapper(row: asyncpg.Record) -> Room:
    return Room(
        id=row['id'],
        hotel_id=row['hotel_id'],
        room_type_id=row['room_type_id'],
        number=row['number'],
        commissioned_on=row['commissioned_on'],
        decommissioned_on=row['decommissioned_on'],
    )


def guest_mapper(row: asyncpg.Record) -> Guest:
    return Guest(id=row['id'], full_name=row['full_name'], email=row['email'], phone=row['phone'])


def rate_mapper(row: asyncpg.Record) -> Rate:
    return Rate(valid_from=row['valid_from'], nightly_rate=row['nightly_rate'])


def rate_version_mapper(row: asyncpg.Record) -> RateVersion:
    return RateVersion(valid_from=row['valid_from'], nightly_rate=row['nightly_rate'], recorded_at=row['recorded_at'])


def rate_history_mapper(row: asyncpg.Record) -> RateHistoryEntry:
    return RateHistoryEntry(
        valid_from=row['valid_from'],
        valid_to=row['valid_to'],
        nightly_rate=row['nightly_rate'],
        recorded_at=row['recorded_at'],
    )


def room_quote_mapper(row: asyncpg.Record) -> RoomQuote:
    return RoomQuote(
        room_id=row['room_id'],
        capacity=row['capacity'],
        nightly_rate=row['nightly_rate'],
        commissioned_on=row['commissioned_on'],
        decommissioned_on=row['decommissioned_on'],
        has_conflict=row['has_conflict'],
    )


def available_room_mapper(row: asyncpg.Record) -> AvailableRoom:
    return AvailableRoom(
        room_id=row['room_id'],
        hotel_id=row['hotel_id'],
        hotel_name=row['hotel_name'],
        city=row['city'],
        number=row['number'],
        room_type=row['room_type'],
        capacity=row['capacity'],
        nightly_rate=row['nightly_rate'],
        total_amount=row['total_amount'],
    )


def booking_summary_mapper(row: asyncpg.Record) -> BookingSummary:
    return BookingSummary(
        id=row['id'],
        guest_id=row['guest_id'],
        hotel_id=row['hotel_id'],
        guest_count=row['guest_count'],
        status=BookingStatus(row['status']),
        created_at=row['created_at'],
        total_amount=row['total_amount'],
    )


def booking_position_mapper(row: asyncpg.Record) -> BookingPosition:
    return BookingPosition(
        room_id=row['room_id'],
        check_in=row['check_in'],
        check_out=row['check_out'],
        cancelled_at=row['cancelled_at'],
    )


def locked_booking_mapper(row: asyncpg.Record) -> LockedBooking:
    return LockedBooking(hotel_id=row['hotel_id'], status=BookingStatus(row['status']))


def booking_room_mapper(row: asyncpg.Record) -> BookingRoom:
    return BookingRoom(
        room_id=row['room_id'],
        room_number=row['room_number'],
        check_in=row['check_in'],
        check_out=row['check_out'],
        agreed_nightly_rate=row['agreed_nightly_rate'],
        cancelled_at=row['cancelled_at'],
        checked_in_at=row['checked_in_at'],
        checked_out_at=row['checked_out_at'],
    )


def booking_history_mapper(row: asyncpg.Record) -> BookingStatusChange:
    previous_status = row['previous_status']
    return BookingStatusChange(
        id=row['id'],
        booking_id=row['booking_id'],
        previous_status=BookingStatus(previous_status) if previous_status is not None else None,
        new_status=BookingStatus(row['new_status']),
        changed_at=row['changed_at'],
        changed_by=row['changed_by'],
    )


def booking_position_counts_mapper(row: asyncpg.Record) -> BookingPositionCounts:
    return BookingPositionCounts(active=row['active'], unfinished=row['unfinished'])


def room_stay_mapper(row: asyncpg.Record) -> RoomStay:
    return RoomStay(
        id=row['id'],
        booking_id=row['booking_id'],
        room_id=row['room_id'],
        checked_in_at=row['checked_in_at'],
        checked_out_at=row['checked_out_at'],
        checked_in_by=row['checked_in_by'],
        checked_out_by=row['checked_out_by'],
    )


def housekeeping_task_mapper(row: asyncpg.Record) -> HousekeepingTask:
    return HousekeepingTask(
        id=row['id'],
        room_stay_id=row['room_stay_id'],
        booking_id=row['booking_id'],
        room_id=row['room_id'],
        hotel_id=row['hotel_id'],
        status=HousekeepingStatus(row['status']),
        created_at=row['created_at'],
        started_at=row['started_at'],
        completed_at=row['completed_at'],
        assigned_to=row['assigned_to'],
    )


def occupancy_mapper(row: asyncpg.Record) -> DailyOccupancy:
    return DailyOccupancy(
        stay_date=row['stay_date'],
        total_rooms=row['total_rooms'],
        booked_rooms=row['booked_rooms'],
        occupancy_percent=row['occupancy_percent'],
    )


def booking_value_mapper(row: asyncpg.Record) -> BookingValueByRoomType:
    return BookingValueByRoomType(
        room_type_id=row['room_type_id'],
        room_type=row['room_type'],
        booked_nights=row['booked_nights'],
        total_amount=row['total_amount'],
        revenue_rank=row['revenue_rank'],
        share_percent=row['share_percent'],
    )


def performance_mapper(row: asyncpg.Record) -> DailyPerformance:
    return DailyPerformance(
        stay_date=row['stay_date'],
        rooms_in_service=row['rooms_in_service'],
        rooms_sold=row['rooms_sold'],
        room_revenue=row['room_revenue'],
        occupancy_percent=row['occupancy_percent'],
        average_daily_rate=row['average_daily_rate'],
        revenue_per_available_room=row['revenue_per_available_room'],
        revenue_per_available_room_7d=row['revenue_per_available_room_7d'],
        refreshed_at=row['refreshed_at'],
    )


def monthly_revenue_mapper(row: asyncpg.Record) -> MonthlyRoomTypeRevenue:
    return MonthlyRoomTypeRevenue(
        month_start=row['month_start'],
        room_type_id=row['room_type_id'],
        room_type=row['room_type'],
        booked_nights=row['booked_nights'],
        revenue=row['revenue'],
    )


def derived_refresh_mapper(row: asyncpg.Record) -> DerivedRefresh:
    return DerivedRefresh(
        object_name=row['object_name'],
        refreshed_at=row['refreshed_at'],
        duration_ms=row['duration_ms'],
        row_count=row['row_count'],
        triggered_by=row['triggered_by'],
    )


def guest_cancellations_mapper(row: asyncpg.Record) -> GuestCancellations:
    return GuestCancellations(
        guest_id=row['guest_id'],
        full_name=row['full_name'],
        cancellations=row['cancellations'],
        last_cancelled_at=row['last_cancelled_at'],
    )


def status_changes_mapper(row: asyncpg.Record) -> DailyBookingStatusChanges:
    return DailyBookingStatusChanges(
        event_date=row['event_date'],
        status=BookingStatus(row['status']),
        event_count=row['event_count'],
    )


def payment_mapper(row: asyncpg.Record) -> Payment:
    return Payment(
        id=row['id'],
        booking_id=row['booking_id'],
        amount=row['amount'],
        method=PaymentMethod(row['method']),
        status=PaymentStatus(row['status']),
        provider_ref=row['provider_ref'],
        accepted_by=row['accepted_by'],
        created_at=row['created_at'],
        completed_at=row['completed_at'],
    )


def refund_mapper(row: asyncpg.Record) -> Refund:
    return Refund(
        id=row['id'],
        booking_id=row['booking_id'],
        payment_id=row['payment_id'],
        room_id=row['room_id'],
        amount=row['amount'],
        reason=RefundReason(row['reason']),
        status=RefundStatus(row['status']),
        provider_ref=row['provider_ref'],
        processed_by=row['processed_by'],
        created_at=row['created_at'],
        completed_at=row['completed_at'],
    )


def booking_balance_mapper(row: asyncpg.Record) -> BookingBalance:
    return BookingBalance(
        total_amount=row['total_amount'],
        paid_amount=row['paid_amount'],
        pending_amount=row['pending_amount'],
        refunded_amount=row['refunded_amount'],
        balance_due=row['balance_due'],
    )


def daily_payments_mapper(row: asyncpg.Record) -> DailyPayments:
    return DailyPayments(
        event_date=row['event_date'],
        paid_amount=row['paid_amount'],
        refunded_amount=row['refunded_amount'],
        net_amount=row['net_amount'],
        cumulative_net_amount=row['cumulative_net_amount'],
    )


def staff_activity_mapper(row: asyncpg.Record) -> StaffActivity:
    return StaffActivity(
        staff_id=row['staff_id'],
        full_name=row['full_name'],
        role=StaffRole(row['role']),
        status_changes=row['status_changes'],
        check_ins=row['check_ins'],
        check_outs=row['check_outs'],
        cleanings_completed=row['cleanings_completed'],
        cash_payments=row['cash_payments'],
        refunds_completed=row['refunds_completed'],
    )
