from datetime import date

from fastapi import APIRouter, Response, status

from hotel_booking.domain import RoomSort
from hotel_booking.services import catalog
from hotel_booking.web.dependencies import Connection, Pagination, PathId
from hotel_booking.web.mappers import response_list_mapper, response_mapper
from hotel_booking.web.schemas import (
    AvailableRoomResponse,
    GuestCount,
    GuestRequest,
    GuestResponse,
    HotelRequest,
    HotelResponse,
    RateHistoryResponse,
    RateRequest,
    RateVersionResponse,
    RoomDecommissionRequest,
    RoomRequest,
    RoomResponse,
    RoomTypeRequest,
    RoomTypeResponse,
    ShortText,
)

router: APIRouter = APIRouter(tags=['catalog'])


@router.get('/hotels')
async def list_hotels(connection: Connection) -> list[HotelResponse]:
    return response_list_mapper(model=HotelResponse, entities=await catalog.list_hotels(connection))


@router.post('/hotels', status_code=status.HTTP_201_CREATED)
async def create_hotel(*, connection: Connection, request: HotelRequest) -> HotelResponse:
    hotel = await catalog.create_hotel(connection=connection, name=request.name, city=request.city)
    return response_mapper(model=HotelResponse, entity=hotel)


@router.get('/hotels/{hotel_id}')
async def get_hotel(*, connection: Connection, hotel_id: PathId) -> HotelResponse:
    hotel = await catalog.get_hotel(connection=connection, hotel_id=hotel_id)
    return response_mapper(model=HotelResponse, entity=hotel)


@router.put('/hotels/{hotel_id}')
async def update_hotel(*, connection: Connection, hotel_id: PathId, request: HotelRequest) -> HotelResponse:
    hotel = await catalog.update_hotel(connection=connection, hotel_id=hotel_id, name=request.name, city=request.city)
    return response_mapper(model=HotelResponse, entity=hotel)


@router.get('/room-types')
async def list_room_types(connection: Connection) -> list[RoomTypeResponse]:
    return response_list_mapper(model=RoomTypeResponse, entities=await catalog.list_room_types(connection))


@router.post('/room-types', status_code=status.HTTP_201_CREATED)
async def create_room_type(*, connection: Connection, request: RoomTypeRequest) -> RoomTypeResponse:
    room_type = await catalog.create_room_type(connection=connection, name=request.name, capacity=request.capacity)
    return response_mapper(model=RoomTypeResponse, entity=room_type)


@router.get('/room-types/{type_id}')
async def get_room_type(*, connection: Connection, type_id: PathId) -> RoomTypeResponse:
    room_type = await catalog.get_room_type(connection=connection, type_id=type_id)
    return response_mapper(model=RoomTypeResponse, entity=room_type)


@router.put('/room-types/{type_id}')
async def update_room_type(*, connection: Connection, type_id: PathId, request: RoomTypeRequest) -> RoomTypeResponse:
    room_type = await catalog.update_room_type(
        connection=connection,
        type_id=type_id,
        name=request.name,
        capacity=request.capacity,
    )
    return response_mapper(model=RoomTypeResponse, entity=room_type)


@router.delete('/room-types/{type_id}', status_code=status.HTTP_204_NO_CONTENT, summary='Удалить неиспользуемый тип')
async def delete_room_type(*, connection: Connection, type_id: PathId) -> Response:
    await catalog.delete_room_type(connection=connection, type_id=type_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get('/hotels/{hotel_id}/rooms')
async def list_rooms(*, connection: Connection, hotel_id: PathId) -> list[RoomResponse]:
    rooms = await catalog.list_rooms(connection=connection, hotel_id=hotel_id)
    return response_list_mapper(model=RoomResponse, entities=rooms)


@router.post('/hotels/{hotel_id}/rooms', status_code=status.HTTP_201_CREATED)
async def create_room(*, connection: Connection, hotel_id: PathId, request: RoomRequest) -> RoomResponse:
    room = await catalog.create_room(
        connection=connection,
        hotel_id=hotel_id,
        room_type_id=request.room_type_id,
        number=request.number,
    )
    return response_mapper(model=RoomResponse, entity=room)


@router.get('/hotels/{hotel_id}/rooms/{room_id}')
async def get_room(*, connection: Connection, hotel_id: PathId, room_id: PathId) -> RoomResponse:
    room = await catalog.get_room(connection=connection, hotel_id=hotel_id, room_id=room_id)
    return response_mapper(model=RoomResponse, entity=room)


@router.put('/hotels/{hotel_id}/rooms/{room_id}')
async def update_room(
    *,
    connection: Connection,
    hotel_id: PathId,
    room_id: PathId,
    request: RoomRequest,
) -> RoomResponse:
    room = await catalog.update_room(
        connection=connection,
        hotel_id=hotel_id,
        room_id=room_id,
        room_type_id=request.room_type_id,
        number=request.number,
    )
    return response_mapper(model=RoomResponse, entity=room)


@router.delete(
    '/hotels/{hotel_id}/rooms/{room_id}', status_code=status.HTTP_204_NO_CONTENT, summary='Удалить ошибочный номер'
)
async def delete_room(*, connection: Connection, hotel_id: PathId, room_id: PathId) -> Response:
    """Удалить номер без броней вместе с его тарифами. Номер с историей выводится из фонда."""
    await catalog.delete_room(connection=connection, hotel_id=hotel_id, room_id=room_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get('/rooms/available')
async def list_available_rooms(
    *,
    connection: Connection,
    city: ShortText,
    check_in: date,
    check_out: date,
    page: Pagination,
    guest_count: GuestCount = 1,
    sort: RoomSort = RoomSort.cheapest,
) -> list[AvailableRoomResponse]:
    rooms = await catalog.list_available_rooms(
        connection=connection,
        city=city,
        check_in=check_in,
        check_out=check_out,
        guest_count=guest_count,
        sort=sort,
        page=page,
    )
    return response_list_mapper(model=AvailableRoomResponse, entities=rooms)


@router.post('/hotels/{hotel_id}/rooms/{room_id}/decommission', summary='Изменить дату вывода номера из фонда')
async def decommission_room(
    *, connection: Connection, hotel_id: PathId, room_id: PathId, request: RoomDecommissionRequest
) -> RoomResponse:
    room = await catalog.decommission_room(
        connection=connection, hotel_id=hotel_id, room_id=room_id, decommissioned_on=request.decommissioned_on
    )
    return response_mapper(model=RoomResponse, entity=room)


@router.get('/rooms/{room_id}/rate')
async def get_rate(*, connection: Connection, room_id: PathId, on_date: date) -> RateRequest:
    rate = await catalog.get_rate(connection=connection, room_id=room_id, on_date=on_date)
    return response_mapper(model=RateRequest, entity=rate)


@router.get('/rooms/{room_id}/rates')
async def list_rates(*, connection: Connection, room_id: PathId) -> list[RateHistoryResponse]:
    rates = await catalog.list_rates(connection=connection, room_id=room_id)
    return response_list_mapper(model=RateHistoryResponse, entities=rates)


@router.post('/rooms/{room_id}/rates', status_code=status.HTTP_201_CREATED)
async def add_rate(*, connection: Connection, room_id: PathId, request: RateRequest) -> RateVersionResponse:
    rate = await catalog.add_rate(
        connection=connection,
        room_id=room_id,
        valid_from=request.valid_from,
        nightly_rate=request.nightly_rate,
    )
    return response_mapper(model=RateVersionResponse, entity=rate)


@router.post('/guests', status_code=status.HTTP_201_CREATED, tags=['guests'])
async def create_guest(*, connection: Connection, request: GuestRequest) -> GuestResponse:
    guest = await catalog.create_guest(
        connection=connection, full_name=request.full_name, email=request.email, phone=request.phone
    )
    return response_mapper(model=GuestResponse, entity=guest)


@router.get('/guests/{guest_id}', tags=['guests'])
async def get_guest(*, connection: Connection, guest_id: PathId) -> GuestResponse:
    guest = await catalog.get_guest(connection=connection, guest_id=guest_id)
    return response_mapper(model=GuestResponse, entity=guest)


@router.put('/guests/{guest_id}', tags=['guests'])
async def update_guest(*, connection: Connection, guest_id: PathId, request: GuestRequest) -> GuestResponse:
    guest = await catalog.update_guest(
        connection=connection,
        guest_id=guest_id,
        full_name=request.full_name,
        email=request.email,
        phone=request.phone,
    )
    return response_mapper(model=GuestResponse, entity=guest)


@router.delete('/guests/{guest_id}', status_code=status.HTTP_204_NO_CONTENT, tags=['guests'])
async def delete_guest(*, connection: Connection, guest_id: PathId) -> Response:
    """Удалить гостя без броней."""
    await catalog.delete_guest(connection=connection, guest_id=guest_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
