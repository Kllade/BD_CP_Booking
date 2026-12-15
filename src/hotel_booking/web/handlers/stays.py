from fastapi import APIRouter

from hotel_booking.domain import HousekeepingStatus
from hotel_booking.services import stays
from hotel_booking.web.dependencies import Connection, Pagination, PathId
from hotel_booking.web.mappers import response_list_mapper, response_mapper
from hotel_booking.web.schemas import HousekeepingRequest, HousekeepingResponse, StaffActionRequest, StayResponse

router: APIRouter = APIRouter(tags=['reception'])


@router.post('/bookings/{booking_id}/rooms/{room_id}/check-in')
async def check_in(
    *, connection: Connection, booking_id: PathId, room_id: PathId, request: StaffActionRequest
) -> StayResponse:
    stay = await stays.check_in(
        connection=connection, booking_id=booking_id, room_id=room_id, staff_id=request.staff_id
    )
    return response_mapper(model=StayResponse, entity=stay)


@router.post('/bookings/{booking_id}/rooms/{room_id}/check-out')
async def check_out(
    *, connection: Connection, booking_id: PathId, room_id: PathId, request: StaffActionRequest
) -> StayResponse:
    stay = await stays.check_out(
        connection=connection, booking_id=booking_id, room_id=room_id, staff_id=request.staff_id
    )
    return response_mapper(model=StayResponse, entity=stay)


@router.get('/hotels/{hotel_id}/housekeeping-tasks')
async def list_housekeeping_tasks(
    *,
    connection: Connection,
    hotel_id: PathId,
    page: Pagination,
    status: HousekeepingStatus | None = None,
) -> list[HousekeepingResponse]:
    tasks = await stays.list_cleaning_tasks(connection=connection, hotel_id=hotel_id, status=status, page=page)
    return response_list_mapper(model=HousekeepingResponse, entities=tasks)


@router.patch('/housekeeping-tasks/{task_id}')
async def change_housekeeping_status(
    *,
    connection: Connection,
    task_id: PathId,
    request: HousekeepingRequest,
) -> HousekeepingResponse:
    task = await stays.change_cleaning_status(
        connection=connection, task_id=task_id, status=request.status, staff_id=request.staff_id
    )
    return response_mapper(model=HousekeepingResponse, entity=task)
