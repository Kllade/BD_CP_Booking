from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum


class BookingStatus(StrEnum):
    """Lifecycle of a booking."""

    pending = 'pending'
    """The rooms are reserved while the administrator reviews the booking."""
    confirmed = 'confirmed'
    """The administrator accepted the booking."""
    checked_in = 'checked_in'
    """At least one room has been checked into."""
    checked_out = 'checked_out'
    """The stays for all remaining rooms have ended."""
    cancelled = 'cancelled'
    """The booking no longer holds any rooms."""


class HousekeepingStatus(StrEnum):
    """Lifecycle of a housekeeping task."""

    pending = 'pending'
    """The room is waiting for cleaning."""
    in_progress = 'in_progress'
    """Cleaning has started."""
    done = 'done'
    """Cleaning is complete."""


class StaffRole(StrEnum):
    """Role assigned to an employee in a hotel."""

    administrator = 'administrator'
    """Front desk employee."""
    housekeeper = 'housekeeper'
    """Employee responsible for cleaning."""
    manager = 'manager'
    """Hotel manager."""


@dataclass(frozen=True, slots=True)
class StaffMember:
    """Employee of one hotel."""

    id: int
    """Employee identifier."""
    hotel_id: int
    """Hotel where the employee works."""
    full_name: str
    """Employee's full name."""
    role: StaffRole
    """Role at the hotel."""
    hired_at: datetime
    """Time when the employee was hired."""
    dismissed_at: datetime | None
    """Time when employment ended, when applicable."""


@dataclass(frozen=True, slots=True)
class Hotel:
    """Hotel catalog entry."""

    id: int
    """Hotel identifier."""
    name: str
    """Hotel name."""
    city: str
    """City where the hotel is located."""


@dataclass(frozen=True, slots=True)
class RoomType:
    """Room category in the catalog."""

    id: int
    """Room type identifier."""
    name: str
    """Room type name."""
    capacity: int
    """Maximum number of guests in a room of this type."""


@dataclass(frozen=True, slots=True)
class Room:
    """Room in a hotel."""

    id: int
    """Room identifier."""
    hotel_id: int
    """Hotel that contains the room."""
    room_type_id: int
    """Room category identifier."""
    number: str
    """Room number within the hotel."""
    commissioned_on: date
    """First day when the room is in the hotel's inventory."""
    decommissioned_on: date | None
    """First day when this room is withdrawn from sale."""


@dataclass(frozen=True, slots=True)
class Guest:
    """Registered guest."""

    id: int
    """Guest identifier."""
    full_name: str
    """Guest's full name."""
    email: str
    """Guest's email address."""
    phone: str | None
    """Guest's phone number in international format."""


@dataclass(frozen=True, slots=True)
class Rate:
    """Room tariff in effect on a given date."""

    valid_from: date
    """First day when this rate applies."""
    nightly_rate: Decimal
    """Price per night."""


@dataclass(frozen=True, slots=True)
class RateVersion(Rate):
    """Recorded version of a room tariff."""

    recorded_at: datetime
    """Time when the tariff was recorded."""


@dataclass(frozen=True, slots=True)
class RateHistoryEntry(RateVersion):
    """Room tariff with the end of its effective period."""

    valid_to: date | None
    """First day of the next rate, when one exists."""


@dataclass(frozen=True, slots=True)
class RoomQuote:
    """Capacity and tariff used to validate a requested room."""

    room_id: int
    """Requested room identifier."""
    capacity: int
    """Maximum number of guests in the room."""
    nightly_rate: Decimal | None
    """Price per night if a tariff exists for the check-in date."""
    commissioned_on: date
    """First day when the room can be booked."""
    decommissioned_on: date | None
    """First day when the room is unavailable for new bookings."""
    has_conflict: bool
    """Whether an uncancelled position overlaps the requested dates."""


@dataclass(frozen=True, slots=True)
class RoomPrice:
    """Quoted price per night for a room."""

    room_id: int
    """Room identifier."""
    nightly_rate: Decimal
    """Price per night at the applicable tariff."""


@dataclass(frozen=True, slots=True)
class AvailableRoom(RoomPrice):
    """Available room with its catalog details and quoted total."""

    hotel_id: int
    """Hotel that contains the room."""
    hotel_name: str
    """Name of the hotel."""
    city: str
    """City where the hotel is located."""
    number: str
    """Room number within the hotel."""
    room_type: str
    """Name of the room type."""
    capacity: int
    """Maximum number of guests in the room."""
    total_amount: Decimal
    """Price for all requested nights."""


@dataclass(frozen=True, slots=True)
class BookingRequest:
    """Data required to reserve rooms."""

    guest_id: int
    """Guest responsible for the booking."""
    hotel_id: int
    """Hotel containing all requested rooms."""
    room_ids: list[int]
    """Identifiers of the requested rooms."""
    guest_count: int
    """Number of people staying in the requested rooms."""
    check_in: date
    """First night of the stay."""
    check_out: date
    """Departure date, excluded from the stay."""


@dataclass(frozen=True, slots=True)
class BookingReservation:
    """Booking created by a reservation request."""

    booking_id: int
    """Identifier of the new booking."""
    total_amount: Decimal
    """Price of all reserved room nights."""


@dataclass(frozen=True, slots=True)
class Page:
    """Slice of a list ordered by a stable key."""

    limit: int
    """Maximum number of items to return."""
    offset: int
    """Number of items to skip."""


class BookingSort(StrEnum):
    """Order of booking lists."""

    newest = '-created_at'
    """Most recently created bookings first."""
    oldest = 'created_at'
    """Earliest created bookings first."""
    highest_total = '-total_amount'
    """Most expensive bookings first."""
    lowest_total = 'total_amount'
    """Cheapest bookings first."""


class RoomSort(StrEnum):
    """Order of available rooms."""

    cheapest = 'total_amount'
    """Lowest price for the stay first."""
    most_expensive = '-total_amount'
    """Highest price for the stay first."""
    largest = '-capacity'
    """Rooms for the most guests first."""


@dataclass(frozen=True, slots=True)
class BookingSummary:
    """Booking and the current total of its active room positions."""

    id: int
    """Booking identifier."""
    guest_id: int
    """Guest responsible for the booking."""
    hotel_id: int
    """Hotel containing the booked rooms."""
    guest_count: int
    """Number of people staying under the booking."""
    status: BookingStatus
    """Current booking status."""
    created_at: datetime
    """Time when the booking was created."""
    total_amount: Decimal
    """Price of all uncancelled room positions."""


@dataclass(frozen=True, slots=True)
class LockedBooking:
    """Booking state used inside transactions that lock the booking."""

    hotel_id: int
    """Hotel responsible for the booking."""
    status: BookingStatus
    """Status observed after acquiring the lock."""


@dataclass(frozen=True, slots=True)
class BookingPosition:
    """Room position used to check whether a room is still reserved."""

    room_id: int
    """Reserved room identifier."""
    cancelled_at: datetime | None
    """Time when the room position was cancelled, if applicable."""


@dataclass(frozen=True, slots=True)
class BookingRoom(BookingPosition):
    """Booked room with the planned and actual stay dates."""

    room_number: str
    """Room number within the hotel."""
    check_in: date
    """Planned arrival date."""
    check_out: date
    """Planned departure date."""
    agreed_nightly_rate: Decimal
    """Price per night fixed at the time of booking."""
    checked_in_at: datetime | None
    """Actual check-in time, if the guest has arrived."""
    checked_out_at: datetime | None
    """Actual checkout time, if the guest has departed."""


@dataclass(frozen=True, slots=True)
class BookingDetails:
    """Booking summary and its room positions."""

    booking: BookingSummary
    """Booking with the total price of active room positions."""
    rooms: list[BookingRoom]
    """Reserved rooms and their actual check-in and checkout times."""


@dataclass(frozen=True, slots=True)
class BookingStatusChange:
    """Entry in the booking status history."""

    id: int
    """History entry identifier."""
    booking_id: int
    """Booking whose status changed."""
    previous_status: BookingStatus | None
    """Status before the change, absent when the booking was created."""
    new_status: BookingStatus
    """Status recorded by the change."""
    changed_at: datetime
    """Time when the status change was recorded."""
    changed_by: int | None
    """Employee responsible for the change, if applicable."""


@dataclass(frozen=True, slots=True)
class BookingPositionCounts:
    """Counts used to reconcile the booking status."""

    active: int
    """Number of uncancelled room positions."""
    unfinished: int
    """Number of uncancelled positions without a recorded checkout."""


@dataclass(frozen=True, slots=True)
class RoomStay:
    """Actual stay in a booked room."""

    id: int
    """Stay identifier."""
    booking_id: int
    """Booking associated with the stay."""
    room_id: int
    """Room where the guest stayed."""
    checked_in_at: datetime
    """Actual check-in time."""
    checked_out_at: datetime | None
    """Actual checkout time, if the guest has departed."""
    checked_in_by: int
    """Employee who registered the arrival."""
    checked_out_by: int | None
    """Employee who registered the departure, if applicable."""


class RoomReadiness(StrEnum):
    """Room state checked before a guest arrives."""

    ready = 'ready'
    """The room can be checked into."""
    occupied = 'occupied'
    """A previous stay is still open."""
    cleaning_required = 'cleaning_required'
    """A previous cleaning task is still open."""


@dataclass(frozen=True, slots=True)
class HousekeepingTask:
    """Cleaning task created after a stay ends."""

    id: int
    """Task identifier."""
    room_stay_id: int
    """Stay after which the task was created."""
    booking_id: int
    """Booking associated with the completed stay."""
    room_id: int
    """Room that needs cleaning."""
    hotel_id: int
    """Hotel that contains the room."""
    status: HousekeepingStatus
    """Current cleaning status."""
    created_at: datetime
    """Time when the task was created."""
    started_at: datetime | None
    """Time when cleaning started, if applicable."""
    completed_at: datetime | None
    """Time when cleaning finished, if applicable."""
    assigned_to: int | None
    """Employee who started the cleaning task."""


@dataclass(frozen=True, slots=True)
class DailyOccupancy:
    """Booked rooms for one night in a hotel."""

    stay_date: date
    """Date on which the night begins."""
    total_rooms: int
    """Number of rooms in the hotel's inventory on this date."""
    booked_rooms: int
    """Number of rooms with a non-cancelled position on this night."""
    occupancy_percent: Decimal | None
    """Share of booked rooms as a percentage, if the hotel has rooms."""


@dataclass(frozen=True, slots=True)
class BookingValueByRoomType:
    """Value of booked nights for a room category in the report period."""

    room_type_id: int
    """Identifier of the room category."""
    room_type: str
    """Current name of the room category."""
    booked_nights: int
    """Number of non-cancelled room nights within the period."""
    total_amount: Decimal
    """Sum based on the rates agreed at booking time."""
    revenue_rank: int
    """Position of the category by total amount, starting from one."""
    share_percent: Decimal
    """Share of the category in the total amount of the period."""


@dataclass(frozen=True, slots=True)
class DailyBookingStatusChanges:
    """Number of entries into a booking status on a given day."""

    event_date: date
    """Calendar date of the status changes in UTC."""
    status: BookingStatus
    """Status reached by the bookings."""
    event_count: int
    """Number of history entries for this status and day."""


@dataclass(frozen=True, slots=True)
class MonthlyRoomTypeRevenue:
    """Revenue of one room category in one month, taken from the materialized view."""

    month_start: date
    """First day of the month."""
    room_type_id: int
    """Identifier of the room category."""
    room_type: str
    """Name of the room category."""
    booked_nights: int
    """Number of non-cancelled room nights in the month."""
    revenue: Decimal
    """Sum of the agreed nightly rates for those nights."""


@dataclass(frozen=True, slots=True)
class DerivedRefresh:
    """Result of refreshing a materialized view."""

    object_name: str
    """Name of the refreshed object."""
    refreshed_at: datetime
    """Time when the refresh finished."""
    duration_ms: Decimal
    """Refresh duration in milliseconds."""
    row_count: int
    """Number of rows in the refreshed object."""
    triggered_by: str
    """Source of the refresh, such as the worker or the API."""


@dataclass(frozen=True, slots=True)
class DailyPerformance:
    """Sold rooms and revenue indicators for one night in a hotel."""

    stay_date: date
    """Date on which the night begins."""
    rooms_in_service: int
    """Number of rooms in the hotel's inventory on this date."""
    rooms_sold: int
    """Number of rooms sold for this night."""
    room_revenue: Decimal
    """Agreed price of the rooms sold for this night."""
    occupancy_percent: Decimal | None
    """Share of sold rooms as a percentage, if the hotel has rooms."""
    average_daily_rate: Decimal | None
    """Average price of a sold room, if any room was sold."""
    revenue_per_available_room: Decimal | None
    """Revenue divided by rooms in service, if the hotel has rooms."""
    revenue_per_available_room_7d: Decimal | None
    """Average revenue per available room over this and the six previous nights."""
    refreshed_at: datetime | None
    """Time when the underlying statistics were last rebuilt."""


@dataclass(frozen=True, slots=True)
class GuestCancellations:
    """Guest who cancelled bookings repeatedly in the report period."""

    guest_id: int
    """Guest identifier."""
    full_name: str
    """Guest's full name."""
    cancellations: int
    """Number of bookings cancelled in the period."""
    last_cancelled_at: datetime
    """Time of the latest cancellation in the period."""


@dataclass(frozen=True, slots=True)
class StaffActivity:
    """Number of actions performed by one employee in the report period."""

    staff_id: int
    """Employee identifier."""
    full_name: str
    """Employee's full name."""
    role: StaffRole
    """Employee's role."""
    status_changes: int
    """Booking status transitions recorded by the employee."""
    check_ins: int
    """Arrivals registered by the employee."""
    check_outs: int
    """Departures registered by the employee."""
    cleanings_completed: int
    """Cleaning tasks completed by the employee."""
    cash_payments: int
    """Cash payments accepted by the employee."""
    refunds_completed: int
    """Refunds completed by the employee."""


class DomainError(Exception):
    code: str

    def __init__(self, *, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class NotFound(DomainError):
    """The requested entity does not exist."""


class Conflict(DomainError):
    """The operation is incompatible with the current state."""


class InvalidRequest(DomainError):
    """Input violates a booking or catalog rule."""
