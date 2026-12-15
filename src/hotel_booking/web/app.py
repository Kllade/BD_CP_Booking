from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from hotel_booking.db import open_pool
from hotel_booking.domain import Conflict, DomainError, InvalidRequest, NotFound
from hotel_booking.web.urls import router

ERROR_STATUS: dict[type[DomainError], int] = {
    NotFound: status.HTTP_404_NOT_FOUND,
    Conflict: status.HTTP_409_CONFLICT,
    InvalidRequest: status.HTTP_422_UNPROCESSABLE_ENTITY,
}
DATABASE_ERRORS: dict[str, tuple[int, str, str]] = {
    '23505': (status.HTTP_409_CONFLICT, 'duplicate', 'Такая запись уже существует'),
    '23P01': (status.HTTP_409_CONFLICT, 'conflict', 'Запись пересекается с уже существующей'),
    '23503': (status.HTTP_409_CONFLICT, 'reference_conflict', 'Запись связана с другими данными'),
    '23514': (status.HTTP_422_UNPROCESSABLE_ENTITY, 'constraint_violation', 'Данные нарушают правило базы данных'),
    '23502': (status.HTTP_422_UNPROCESSABLE_ENTITY, 'constraint_violation', 'Не заполнено обязательное поле'),
    '40001': (status.HTTP_409_CONFLICT, 'transaction_conflict', 'Данные изменились параллельно, повторите запрос'),
    '40P01': (status.HTTP_409_CONFLICT, 'transaction_conflict', 'Данные изменились параллельно, повторите запрос'),
    '57014': (status.HTTP_503_SERVICE_UNAVAILABLE, 'query_timeout', 'Запрос выполнялся слишком долго'),
}


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    pool = await open_pool()
    application.state.pool = pool
    try:
        yield
    finally:
        await pool.close()


async def domain_error_handler(request: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, DomainError):
        raise error
    return JSONResponse(
        status_code=ERROR_STATUS.get(type(error), status.HTTP_400_BAD_REQUEST),
        content={'code': error.code, 'detail': str(error)},
    )


async def database_error_handler(request: Request, error: Exception) -> JSONResponse:
    """Translate database errors that the services did not expect into HTTP responses by SQLSTATE."""
    if not isinstance(error, asyncpg.PostgresError) or error.sqlstate not in DATABASE_ERRORS:
        raise error
    status_code, code, detail = DATABASE_ERRORS[error.sqlstate]
    return JSONResponse(status_code=status_code, content={'code': code, 'detail': detail})


app: FastAPI = FastAPI(
    title='Бронирование гостиниц',
    description=(
        'В **catalog** можно найти номер и посмотреть тарифы, в **bookings** — подать и подтвердить заявку, '
        'в **reception** оформить заезд, выезд и уборку. В **staff** доступен каталог сотрудников, '
        'в **payments** и **refunds** можно провести оплату и возврат. В **reports** доступны отчёты руководителя.'
    ),
    lifespan=lifespan,
)
app.add_exception_handler(DomainError, domain_error_handler)
app.add_exception_handler(asyncpg.PostgresError, database_error_handler)
app.include_router(router)
