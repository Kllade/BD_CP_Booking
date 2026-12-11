from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from hotel_booking.domain import BookingStatus, HousekeepingStatus, StaffRole
from hotel_booking.finance import PaymentMethod, PaymentStatus, RefundReason, RefundStatus

PositiveId = Annotated[int, Field(ge=1, le=9223372036854775807)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
GuestCount = Annotated[int, Field(ge=1, le=2147483647)]
RoomCapacity = Annotated[int, Field(ge=1, le=32767)]
Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=254, pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$'),
]
MoneyAmount = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2, allow_inf_nan=False)]
Phone = Annotated[str, StringConstraints(pattern=r'^\+[1-9][0-9]{9,14}$')]


class ApiModel(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(use_attribute_docstrings=True)


class HotelRequest(ApiModel):
    """Данные гостиницы для создания или обновления."""

    name: ShortText
    """Название гостиницы."""
    city: ShortText
    """Город, в котором находится гостиница."""


class HotelResponse(HotelRequest):
    """Карточка гостиницы."""

    id: int
    """Идентификатор гостиницы."""


class RoomTypeRequest(ApiModel):
    """Данные типа номера для создания или обновления."""

    name: ShortText
    """Название типа номера."""
    capacity: RoomCapacity
    """Максимальное число гостей в одном номере этого типа."""


class RoomTypeResponse(RoomTypeRequest):
    """Карточка типа номера."""

    id: int
    """Идентификатор типа номера."""


class RoomRequest(ApiModel):
    """Данные номера для создания или обновления."""

    number: ShortText
    """Обозначение номера внутри гостиницы."""
    room_type_id: PositiveId
    """Идентификатор типа номера."""
    commissioned_on: date | None = None
    """Первый день в номерном фонде; по умолчанию текущая дата."""


class RoomResponse(RoomRequest):
    """Карточка номера гостиницы."""

    id: int
    """Идентификатор номера."""
    hotel_id: int
    """Идентификатор гостиницы, в которой находится номер."""
    commissioned_on: date
    """Первый день, с которого номер входит в номерной фонд."""
    decommissioned_on: date | None
    """Первый день, с которого номер снят с продажи."""


class RoomDecommissionRequest(ApiModel):
    """Дата вывода номера из номерного фонда."""

    decommissioned_on: date | None
    """Дата вывода из фонда или null для возврата в продажу."""


class RateRequest(ApiModel):
    """Тариф номера и дата начала его действия."""

    valid_from: date
    """Первый день действия тарифа."""
    nightly_rate: MoneyAmount
    """Цена за одну ночь проживания."""


class RateVersionResponse(RateRequest):
    """Сохранённая версия тарифа."""

    recorded_at: datetime
    """Дата и время регистрации версии тарифа."""


class RateHistoryResponse(RateVersionResponse):
    """Версия тарифа с вычисленной границей периода действия."""

    valid_to: date | None
    """Первый день действия следующего тарифа, если он задан."""


class AvailableRoomResponse(ApiModel):
    """Свободный номер и его стоимость на запрошенные даты."""

    room_id: int
    """Идентификатор номера."""
    hotel_id: int
    """Идентификатор гостиницы."""
    hotel_name: str
    """Название гостиницы."""
    city: str
    """Город, в котором находится гостиница."""
    number: str
    """Обозначение номера внутри гостиницы."""
    room_type: str
    """Название типа номера."""
    capacity: int
    """Максимальное число гостей в номере."""
    nightly_rate: Decimal
    """Цена за ночь по тарифу на дату заезда."""
    total_amount: Decimal
    """Стоимость номера за все запрошенные ночи."""


class GuestRequest(ApiModel):
    """Данные для регистрации гостя."""

    full_name: ShortText
    """Полное имя гостя."""
    email: Email
    """Адрес электронной почты гостя."""
    phone: Phone | None = None
    """Телефон в международном формате, если гость его указал."""


class GuestResponse(GuestRequest):
    """Карточка зарегистрированного гостя."""

    id: int
    """Идентификатор гостя."""


class BookingCreateRequest(ApiModel):
    """Параметры заявки на бронирование номеров."""

    guest_id: PositiveId
    """Идентификатор гостя, на которого оформляется бронь."""
    hotel_id: PositiveId
    """Идентификатор гостиницы, в которой бронируются номера."""
    room_ids: Annotated[list[PositiveId], Field(min_length=1)]
    """Идентификаторы выбранных номеров."""
    guest_count: GuestCount
    """Общее число гостей во всех выбранных номерах."""
    check_in: date
    """Плановая дата заезда."""
    check_out: date
    """Плановая дата выезда, которая не входит в оплачиваемые ночи."""


class StaffActionRequest(ApiModel):
    """Сотрудник, который выполняет действие."""

    staff_id: Annotated[PositiveId, Field(examples=[1])]
    """Идентификатор сотрудника гостиницы."""


class BookingCancellationRequest(ApiModel):
    """Данные отмены брони или номера."""

    staff_id: PositiveId | None = None
    """Идентификатор сотрудника при отмене от имени гостя."""


class BookingDecisionRequest(StaffActionRequest):
    """Решение администратора по брони."""

    decision: Annotated[Literal[BookingStatus.confirmed, BookingStatus.cancelled], Field(examples=['confirmed'])]
    """Подтверждение или отклонение брони."""


class BookingAcceptedResponse(ApiModel):
    """Подтверждение удержания номеров на выбранные даты."""

    status: Literal['ok']
    """Бронь создана в статусе pending, уведомление поставлено в очередь."""


class BookingSummaryResponse(ApiModel):
    """Сводка по брони."""

    id: int
    """Идентификатор брони."""
    guest_id: int
    """Идентификатор гостя, на которого оформлена бронь."""
    hotel_id: int
    """Идентификатор гостиницы."""
    guest_count: int
    """Общее число гостей по брони."""
    status: BookingStatus
    """Текущий статус брони."""
    created_at: datetime
    """Дата и время создания брони."""
    total_amount: Decimal
    """Общая стоимость неотменённых позиций брони."""


class BookingRoomResponse(ApiModel):
    """Номер в составе брони."""

    room_id: int
    """Идентификатор номера."""
    room_number: str
    """Обозначение номера внутри гостиницы."""
    check_in: date
    """Плановая дата заезда."""
    check_out: date
    """Плановая дата выезда."""
    agreed_nightly_rate: Decimal
    """Цена за ночь, зафиксированная при бронировании."""
    cancelled_at: datetime | None
    """Время отмены этого номера в брони, если его отменили."""
    checked_in_at: datetime | None
    """Фактическое время заселения, если оно состоялось."""
    checked_out_at: datetime | None
    """Фактическое время выезда, если он состоялся."""


class BookingDetailsResponse(BookingSummaryResponse):
    """Сводка по брони и её позиции."""

    rooms: list[BookingRoomResponse]
    """Все номера, входившие в бронь, включая отменённые позиции."""


class BookingHistoryResponse(ApiModel):
    """Запись в истории статусов брони."""

    id: int
    """Идентификатор записи истории."""
    booking_id: int
    """Идентификатор брони."""
    previous_status: BookingStatus | None
    """Статус до изменения, если бронь уже существовала."""
    new_status: BookingStatus
    """Статус после изменения."""
    changed_at: datetime
    """Дата и время записи нового статуса."""
    changed_by: int | None
    """Сотрудник, сменивший статус, если действие совершил сотрудник."""


class StayResponse(ApiModel):
    """Фактическое проживание по брони."""

    id: int
    """Идентификатор проживания."""
    booking_id: int
    """Идентификатор брони."""
    room_id: int
    """Идентификатор номера."""
    checked_in_at: datetime
    """Фактическое время заселения."""
    checked_out_at: datetime | None
    """Фактическое время выезда, если он состоялся."""
    checked_in_by: int
    """Сотрудник, оформивший заселение."""
    checked_out_by: int | None
    """Сотрудник, оформивший выезд, если он состоялся."""


class HousekeepingRequest(StaffActionRequest):
    """Запрос на изменение статуса уборки."""

    status: Literal[HousekeepingStatus.in_progress, HousekeepingStatus.done]
    """Статус начала или завершения уборки."""


class HousekeepingResponse(ApiModel):
    """Задача на уборку номера после выезда."""

    id: int
    """Идентификатор задачи на уборку."""
    room_stay_id: int
    """Идентификатор проживания, после которого назначена уборка."""
    booking_id: int
    """Идентификатор брони завершённого проживания."""
    room_id: int
    """Идентификатор номера, который нужно убрать."""
    hotel_id: int
    """Идентификатор гостиницы."""
    status: HousekeepingStatus
    """Текущий статус уборки."""
    created_at: datetime
    """Дата и время постановки задачи на уборку."""
    started_at: datetime | None
    """Дата и время начала уборки, если она началась."""
    completed_at: datetime | None
    """Дата и время завершения уборки, если она закончилась."""
    assigned_to: int | None
    """Сотрудник, который начал уборку."""


class DailyOccupancyResponse(ApiModel):
    """Загрузка гостиницы на одну ночь."""

    stay_date: date
    """Дата начала ночи."""
    total_rooms: int
    """Число номеров в фонде гостиницы на эту дату."""
    booked_rooms: int
    """Число номеров с действующей позицией брони на эту ночь."""
    occupancy_percent: Decimal | None
    """Процент забронированных номеров, если в гостинице есть номера."""


class BookingValueResponse(ApiModel):
    """Стоимость забронированных ночей для типа номера."""

    room_type_id: int
    """Идентификатор типа номера."""
    room_type: str
    """Текущее название типа номера."""
    booked_nights: int
    """Количество неотменённых ночей, попавших в период."""
    total_amount: Decimal
    """Сумма за эти ночи по зафиксированному в бронях тарифу."""


class DailyStatusChangesResponse(ApiModel):
    """Число записей журнала для одного статуса за день."""

    event_date: date
    """Дата записи в журнал по UTC."""
    status: BookingStatus
    """Статус, в который перешла бронь."""
    event_count: int
    """Количество записей об этом статусе за день."""


class MonthlyRevenueResponse(ApiModel):
    """Выручка типа номера за месяц из материализованного представления."""

    month_start: date
    """Первый день месяца."""
    room_type_id: int
    """Идентификатор типа номера."""
    room_type: str
    """Название типа номера."""
    booked_nights: int
    """Количество неотменённых ночей в месяце."""
    revenue: Decimal
    """Сумма согласованных тарифов за эти ночи."""


class DailyRevenueMetricsResponse(ApiModel):
    """ADR и RevPAR гостиницы за одну ночь."""

    stay_date: date
    """Дата начала ночи."""
    available_rooms: int
    """Число номеров в фонде гостиницы на эту дату."""
    sold_rooms: int
    """Число номеров с действующей позицией брони на эту ночь."""
    revenue: Decimal
    """Сумма согласованных тарифов за проданные номера."""
    adr: Decimal | None
    """Средняя цена проданной ночи, если номера продавались."""
    revpar: Decimal | None
    """Выручка на доступный номер, если в гостинице есть номера."""
    cumulative_revenue: Decimal
    """Выручка, накопленная с первого дня периода."""
    revpar_change: Decimal | None
    """Изменение RevPAR к предыдущему дню, если в периоде есть более ранний день."""


class RoomTypeRankingResponse(ApiModel):
    """Место типа номера по выручке за период."""

    room_type_id: int
    """Идентификатор типа номера."""
    room_type: str
    """Название типа номера."""
    booked_nights: int
    """Количество неотменённых ночей в периоде."""
    revenue: Decimal
    """Сумма согласованных тарифов за эти ночи."""
    revenue_rank: int
    """Место по выручке; равные суммы делят одно место."""
    revenue_share_percent: Decimal
    """Доля в выручке гостиницы за период, в процентах."""


class DerivedRefreshResponse(ApiModel):
    """Результат обновления материализованного представления."""

    object_name: str
    """Имя обновлённого объекта."""
    refreshed_at: datetime
    """Момент завершения обновления."""
    duration_ms: Decimal
    """Длительность обновления в миллисекундах."""
    row_count: int
    """Число строк в обновлённом объекте."""


class StaffRequest(ApiModel):
    """Данные нового сотрудника."""

    full_name: ShortText
    """Полное имя сотрудника."""
    role: StaffRole
    """Роль сотрудника в гостинице."""


class StaffResponse(StaffRequest):
    """Карточка сотрудника гостиницы."""

    id: int
    """Идентификатор сотрудника."""
    hotel_id: int
    """Идентификатор гостиницы."""
    hired_at: datetime
    """Дата и время приёма на работу."""
    dismissed_at: datetime | None
    """Дата и время увольнения, если сотрудник уволен."""


class PaymentRequest(ApiModel):
    """Карточная или наличная оплата брони."""

    amount: Annotated[MoneyAmount, Field(examples=['5000.00'])]
    """Сумма платежа."""
    method: PaymentMethod
    """Способ оплаты."""
    provider_ref: ShortText | None = None
    """Идентификатор карточного платежа у провайдера."""
    staff_id: PositiveId | None = None
    """Идентификатор сотрудника при оплате наличными."""


class PaymentResultRequest(ApiModel):
    """Результат карточной оплаты в эмуляторе провайдера."""

    status: Literal[PaymentStatus.succeeded, PaymentStatus.failed]
    """Конечный статус платежа."""


class PaymentResponse(ApiModel):
    """Платёж по брони."""

    id: int
    """Идентификатор платежа."""
    booking_id: int
    """Идентификатор брони."""
    amount: Decimal
    """Сумма платежа."""
    method: PaymentMethod
    """Способ оплаты."""
    status: PaymentStatus
    """Текущий статус платежа."""
    provider_ref: str | None
    """Идентификатор карточного платежа у провайдера."""
    accepted_by: int | None
    """Сотрудник, принявший наличные."""
    created_at: datetime
    """Время записи платежа."""
    completed_at: datetime | None
    """Время записи конечного результата платежа."""


class RefundCompletionRequest(StaffActionRequest):
    """Данные проведения возврата."""

    provider_ref: ShortText | None = None
    """Идентификатор возврата у карточного провайдера."""


class RefundResponse(ApiModel):
    """Возврат по платежу за бронь."""

    id: int
    """Идентификатор возврата."""
    booking_id: int
    """Идентификатор брони."""
    payment_id: int
    """Идентификатор исходного платежа."""
    room_id: int | None
    """Идентификатор номера при возврате за отмену позиции."""
    amount: Decimal
    """Сумма возврата."""
    reason: RefundReason
    """Причина возврата."""
    status: RefundStatus
    """Состояние возврата."""
    provider_ref: str | None
    """Идентификатор проведённого карточного возврата."""
    processed_by: int | None
    """Сотрудник, который провёл возврат."""
    created_at: datetime
    """Время постановки возврата в очередь администратора."""
    completed_at: datetime | None
    """Время проведения возврата."""


class PaymentDetailsResponse(PaymentResponse):
    """Платёж со связанными возвратами."""

    refunds: list[RefundResponse]
    """Возвраты по этому платежу."""


class BookingBalanceResponse(ApiModel):
    """Расчёт денежных обязательств по брони."""

    total_amount: Decimal
    """Стоимость неотменённых позиций брони."""
    paid_amount: Decimal
    """Сумма успешных платежей."""
    pending_amount: Decimal
    """Сумма ожидающих карточных платежей."""
    refunded_amount: Decimal
    """Сумма завершённых и ожидающих возвратов."""
    balance_due: Decimal
    """Остаток к оплате с учётом возвратов."""


class DailyPaymentsResponse(ApiModel):
    """Проведённые платежи и возвраты за день."""

    event_date: date
    """Календарная дата по UTC."""
    paid_amount: Decimal
    """Сумма успешных платежей за день."""
    refunded_amount: Decimal
    """Сумма проведённых возвратов за день."""
    net_amount: Decimal
    """Разница между оплатами и возвратами за день."""
    cumulative_net_amount: Decimal
    """Накопительный итог с первого дня периода."""
    net_amount_change: Decimal | None
    """Изменение к предыдущему дню, если в периоде есть более ранний день."""


class StaffActivityResponse(ApiModel):
    """Число действий сотрудника за период."""

    staff_id: int
    """Идентификатор сотрудника."""
    full_name: str
    """Полное имя сотрудника."""
    role: StaffRole
    """Роль сотрудника."""
    status_changes: int
    """Количество смен статуса брони."""
    check_ins: int
    """Количество оформленных заездов."""
    check_outs: int
    """Количество оформленных выездов."""
    cleanings_completed: int
    """Количество завершённых уборок."""
    cash_payments: int
    """Количество принятых наличных платежей."""
    refunds_completed: int
    """Количество проведённых возвратов."""
