from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from hotel_booking.services import reports
from hotel_booking.web.dependencies import Connection, PathId
from hotel_booking.web.mappers import response_list_mapper, response_mapper
from hotel_booking.web.schemas import (
    BookingValueResponse,
    DailyOccupancyResponse,
    DailyPaymentsResponse,
    DailyPerformanceResponse,
    DailyStatusChangesResponse,
    DerivedRefreshResponse,
    GuestCancellationsResponse,
    MonthlyRevenueResponse,
    StaffActivityResponse,
)

ReportStart = Annotated[date, Query(description='Первый день периода.', examples=['2030-07-14'])]
ReportEnd = Annotated[date, Query(description='Первый день после периода.', examples=['2030-07-18'])]
MinCancellations = Annotated[int, Query(ge=1, le=1000, description='Минимальное число отмен у гостя.')]

router: APIRouter = APIRouter(prefix='/hotels/{hotel_id}/reports', tags=['reports'])


@router.get('/occupancy', summary='Загрузка по дням')
async def occupancy_by_day(
    *,
    connection: Connection,
    hotel_id: PathId,
    date_from: ReportStart,
    date_to: ReportEnd,
) -> list[DailyOccupancyResponse]:
    """Посчитать долю забронированных номеров на каждую ночь периода."""
    days = await reports.occupancy_by_day(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )
    return response_list_mapper(model=DailyOccupancyResponse, entities=days)


@router.get('/booking-value', summary='Стоимость забронированных ночей по типам номеров')
async def booking_value_by_room_type(
    *,
    connection: Connection,
    hotel_id: PathId,
    date_from: ReportStart,
    date_to: ReportEnd,
) -> list[BookingValueResponse]:
    """Суммировать согласованную стоимость неотменённых ночей в пределах периода."""
    values = await reports.booking_value_by_room_type(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )
    return response_list_mapper(model=BookingValueResponse, entities=values)


@router.get('/status-changes', summary='Переходы бронирований по статусам')
async def booking_status_changes_by_day(
    *,
    connection: Connection,
    hotel_id: PathId,
    date_from: ReportStart,
    date_to: ReportEnd,
) -> list[DailyStatusChangesResponse]:
    """Подсчитать записи журнала по дате UTC и новому статусу брони."""
    changes = await reports.booking_status_changes_by_day(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )
    return response_list_mapper(model=DailyStatusChangesResponse, entities=changes)


@router.get('/payments', summary='Платежи и возвраты по дням')
async def payments_by_day(
    *, connection: Connection, hotel_id: PathId, date_from: ReportStart, date_to: ReportEnd
) -> list[DailyPaymentsResponse]:
    days = await reports.payments_by_day(connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to)
    return response_list_mapper(model=DailyPaymentsResponse, entities=days)


@router.get('/staff-activity', summary='Действия сотрудников за период')
async def staff_activity(
    *, connection: Connection, hotel_id: PathId, date_from: ReportStart, date_to: ReportEnd
) -> list[StaffActivityResponse]:
    activities = await reports.staff_activity(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )
    return response_list_mapper(model=StaffActivityResponse, entities=activities)


@router.get('/performance', summary='Продажи, ADR и RevPAR по дням')
async def daily_performance(
    *, connection: Connection, hotel_id: PathId, date_from: ReportStart, date_to: ReportEnd
) -> list[DailyPerformanceResponse]:
    """Показать продажи номеров по материализованной статистике, которую воркер обновляет раз в 5 минут."""
    days = await reports.daily_performance(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )
    return response_list_mapper(model=DailyPerformanceResponse, entities=days)


@router.get('/revenue-by-type', summary='Выручка по типам номеров и месяцам')
async def monthly_revenue_by_room_type(
    *, connection: Connection, hotel_id: PathId, date_from: ReportStart, date_to: ReportEnd
) -> list[MonthlyRevenueResponse]:
    """Показать целые месяцы, которые пересекаются с периодом. Снимок обновляется раз в 15 минут."""
    revenue = await reports.monthly_revenue_by_room_type(
        connection=connection, hotel_id=hotel_id, date_from=date_from, date_to=date_to
    )
    return response_list_mapper(model=MonthlyRevenueResponse, entities=revenue)


@router.post('/revenue-by-type/refresh', summary='Пересчитать снимок выручки')
async def refresh_monthly_revenue(*, connection: Connection, hotel_id: PathId) -> DerivedRefreshResponse:
    """Обновить общий для всех гостиниц снимок, не блокируя чтение."""
    refresh = await reports.refresh_monthly_revenue(connection=connection, hotel_id=hotel_id)
    return response_mapper(model=DerivedRefreshResponse, entity=refresh)


@router.get('/revenue-by-type/refresh', summary='Когда снимок выручки обновлялся')
async def last_monthly_revenue_refresh(*, connection: Connection, hotel_id: PathId) -> DerivedRefreshResponse | None:
    """Вернуть последнее обновление снимка или null, если его ещё не было."""
    refresh = await reports.last_monthly_revenue_refresh(connection=connection, hotel_id=hotel_id)
    return response_mapper(model=DerivedRefreshResponse, entity=refresh) if refresh is not None else None


@router.get('/cancellations', summary='Гости с повторными отменами')
async def repeat_cancellations(
    *,
    connection: Connection,
    hotel_id: PathId,
    date_from: ReportStart,
    date_to: ReportEnd,
    min_cancellations: MinCancellations = 2,
) -> list[GuestCancellationsResponse]:
    """Найти гостей, которые отменили за период не меньше заданного числа броней."""
    guests = await reports.repeat_cancellations(
        connection=connection,
        hotel_id=hotel_id,
        date_from=date_from,
        date_to=date_to,
        min_cancellations=min_cancellations,
    )
    return response_list_mapper(model=GuestCancellationsResponse, entities=guests)
