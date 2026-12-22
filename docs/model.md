# Модель данных

Предметная область — сеть гостиниц. Гость бронирует один или несколько номеров на даты. Администратор подтверждает бронь, заселяет и выселяет гостей, после выезда номер попадает в уборку. Бронь оплачивают картой или наличными; при отмене излишек возвращается.

## Архитектура

```mermaid
flowchart LR
    Client["Клиент / Swagger"] --> Web["FastAPI · проверка параметров"]
    Web --> Service["Сервисы · бизнес-операции и транзакции"]
    Service --> Repo["Репозитории · SQL через asyncpg"]
    Repo --> DB[("PostgreSQL 16")]
    Service -->|"Постановка задачи на том же соединении"| DB
    DB -->|"PgQueuer"| Worker["Воркер"]
    Worker -->|"Уведомления и обновление статистики"| DB
```

[Первая миграция](../src/hotel_booking/migrations/001_schema.sql) создаёт таблицы, ограничения и серверную логику. [Вторая](../src/hotel_booking/migrations/002_room_history.sql) добавляет дату ввода номера и тип, зафиксированный при продаже. Диаграмма показывает итоговую модель.

## ER-диаграмма

13 предметных таблиц. Служебные объекты — `audit_log`, `room_rate_import`, `schema_migrations`, материализованное представление `hotel_daily_stats` и таблицы PgQueuer — на схеме не показаны.

```mermaid
erDiagram
    HOTELS ||--o{ ROOMS : "содержит"
    HOTELS ||--o{ STAFF_MEMBERS : "нанимает"
    ROOM_TYPES ||--o{ ROOMS : "описывает"
    ROOM_TYPES ||--o{ BOOKING_ROOMS : "продан как"
    ROOMS ||--o{ ROOM_RATES : "имеет версии тарифа"
    HOTELS ||--o{ BOOKINGS : "принимает"
    GUESTS ||--o{ BOOKINGS : "оформляет"
    BOOKINGS ||--|{ BOOKING_ROOMS : "включает"
    ROOMS ||--o{ BOOKING_ROOMS : "бронируется"
    BOOKINGS ||--|{ BOOKING_STATUS_HISTORY : "имеет историю"
    BOOKING_ROOMS ||--o| ROOM_STAYS : "переходит в проживание"
    ROOM_STAYS ||--o| HOUSEKEEPING_TASKS : "после выезда требует уборки"
    BOOKINGS ||--o{ PAYMENTS : "оплачивается"
    PAYMENTS ||--o{ REFUNDS : "возвращается частями"
    BOOKING_ROOMS o|--o{ REFUNDS : "может стать причиной"
    STAFF_MEMBERS o|--o{ BOOKING_STATUS_HISTORY : "фиксирует переход"
    STAFF_MEMBERS ||--o{ ROOM_STAYS : "заселяет"
    STAFF_MEMBERS o|--o{ ROOM_STAYS : "оформляет выезд"
    STAFF_MEMBERS o|--o{ HOUSEKEEPING_TASKS : "выполняет"
    STAFF_MEMBERS o|--o{ PAYMENTS : "принимает наличные"
    STAFF_MEMBERS o|--o{ REFUNDS : "проводит возврат"

    HOTELS {
        bigint id PK
        text name
        text city
    }
    ROOM_TYPES {
        bigint id PK
        text name UK
        smallint capacity
    }
    ROOMS {
        bigint id PK
        bigint hotel_id FK
        bigint room_type_id FK
        text number
        date commissioned_on
        date decommissioned_on
    }
    ROOM_RATES {
        bigint room_id PK, FK
        date valid_from PK
        numeric nightly_rate
        timestamptz recorded_at
    }
    GUESTS {
        bigint id PK
        text full_name
        text email UK
        text phone
    }
    STAFF_MEMBERS {
        bigint id PK
        bigint hotel_id FK
        text full_name
        staff_role role
        timestamptz hired_at
        timestamptz dismissed_at
    }
    BOOKINGS {
        bigint id PK
        bigint hotel_id FK
        bigint guest_id FK
        int guest_count
        booking_status status
        timestamptz created_at
    }
    BOOKING_ROOMS {
        bigint booking_id PK, FK
        bigint room_id PK, FK
        bigint hotel_id FK
        bigint room_type_id FK
        date check_in
        date check_out
        numeric agreed_nightly_rate
        timestamptz cancelled_at
    }
    BOOKING_STATUS_HISTORY {
        bigint id PK
        bigint booking_id FK
        booking_status previous_status
        booking_status new_status
        bigint changed_by FK
        timestamptz changed_at
    }
    ROOM_STAYS {
        bigint id PK
        bigint booking_id FK
        bigint room_id FK
        timestamptz checked_in_at
        timestamptz checked_out_at
        bigint checked_in_by FK
        bigint checked_out_by FK
    }
    HOUSEKEEPING_TASKS {
        bigint id PK
        bigint room_stay_id FK
        housekeeping_status status
        timestamptz created_at
        timestamptz started_at
        timestamptz completed_at
        bigint assigned_to FK
    }
    PAYMENTS {
        bigint id PK
        bigint booking_id FK
        numeric amount
        payment_method method
        payment_status status
        text provider_ref UK
        bigint accepted_by FK
        timestamptz created_at
        timestamptz completed_at
    }
    REFUNDS {
        bigint id PK
        bigint booking_id FK
        bigint payment_id FK
        bigint room_id FK
        numeric amount
        refund_reason reason
        refund_status status
        text provider_ref UK
        bigint processed_by FK
        timestamptz created_at
        timestamptz completed_at
    }
```

### Типы связей

- **1:0..1** — до выезда у проживания может не быть уборки, а после выезда сервис создаёт одну задачу. Внешний ключ уникален: `housekeeping_tasks.room_stay_id UNIQUE`. Позиция брони и проживание — 1:0..1: `room_stays (booking_id, room_id) UNIQUE`.
- **1:M** — гостиница → номера, сотрудники, брони; номер → версии тарифа; бронь → платежи, история; платёж → возвраты.
- **M:N** — брони и номера через `booking_rooms`. У позиции свои атрибуты: даты, согласованная цена, отмена.

## Функциональные зависимости и нормальная форма

| Таблица | Зависимости |
|---|---|
| `hotels` | `id → name, city` |
| `room_types` | `id → name, capacity`; `name → id` |
| `rooms` | `id → hotel_id, room_type_id, number, commissioned_on, decommissioned_on`; `(hotel_id, number) → id` |
| `room_rates` | `(room_id, valid_from) → nightly_rate, recorded_at` |
| `guests` | `id → full_name, email, phone`; `email → id` |
| `staff_members` | `id → hotel_id, full_name, role, hired_at, dismissed_at` |
| `bookings` | `id → hotel_id, guest_id, guest_count, status, created_at` |
| `booking_rooms` | `(booking_id, room_id) → check_in, check_out, agreed_nightly_rate, room_type_id, cancelled_at`; `booking_id → hotel_id` |
| `booking_status_history` | `id → booking_id, previous_status, new_status, changed_by, changed_at`; `(booking_id, new_status) → id` |
| `room_stays` | `id → booking_id, room_id, checked_in_at, checked_out_at, checked_in_by, checked_out_by`; `(booking_id, room_id) → id` |
| `housekeeping_tasks` | `id → room_stay_id, status, created_at, started_at, completed_at, assigned_to`; `room_stay_id → id` |
| `payments` | `id → booking_id, amount, method, status, provider_ref, accepted_by, created_at, completed_at`; `provider_ref → id` при заполненном значении |
| `refunds` | `id → booking_id, payment_id, room_id, amount, reason, status, provider_ref, processed_by, created_at, completed_at`; `payment_id → booking_id` |

Основные отношения приведены к 3НФ. В двух случаях для контроля межтабличных связей сохранена избыточность.

- **`booking_rooms.hotel_id`** зависит от части ключа (`booking_id → hotel_id`). Это отступление от 2НФ и, следовательно, от 3НФ. Столбец нужен для двух составных внешних ключей: `(hotel_id, booking_id) → bookings (hotel_id, id)` и `(hotel_id, room_id) → rooms (hotel_id, id)`. Так база сама гарантирует, что номер и бронь из одной гостиницы. Разойтись копия не может: оба внешних ключа требуют одного и того же значения.
- **`refunds.booking_id`** зависит от ключа транзитивно по цепочке `id → payment_id → booking_id`. Это отступление от 3НФ. Составные ключи `(booking_id, payment_id) → payments` и `(booking_id, room_id) → booking_rooms` закрепляют возврат за платежом и номером одной и той же брони.

### Факты сделки

- **`booking_rooms.agreed_nightly_rate`** — цена на момент брони. Новые версии тарифа её не меняют.
- **`booking_rooms.room_type_id`** — тип, которым номер был продан. Тип номера в каталоге может смениться позже, поэтому зависимости `room_id → room_type_id` внутри позиции нет.

**`bookings.status`** — текущее состояние, журнал — `booking_status_history`. Журнал пишет триггер в той же транзакции, что и смену статуса, поэтому они не расходятся.

## Удаление и изменение ключей

| Связь | `ON DELETE` | Почему |
|---|---|---|
| `room_rates → rooms` | `CASCADE` | Тариф — часть номера. Удалить можно только номер без броней, то есть заведённый по ошибке; его тарифы удаляются вместе с ним |
| Остальные 20 внешних ключей | `RESTRICT` | Брони, деньги и журналы физически не удаляются. Отмены мягкие: `cancelled_at`, статусы, `decommissioned_on`, `dismissed_at` |

`DELETE` в API есть только для справочников: типа номера, номера и гостя. Если на запись ссылаются, ограничение `RESTRICT` отклоняет удаление, а API отвечает `409`.

Для всех внешних ключей оставлен стандартный `ON UPDATE NO ACTION`. Приложение не меняет идентификаторы объектов. Менять номер комнаты или email можно без каскада, поскольку ссылки используют ID. Несогласованное изменение ключа при наличии ссылок PostgreSQL отклонит.

## Бизнес-ограничения в базе

| Правило | Механизм |
|---|---|
| Номер нельзя продать дважды на одну ночь | `EXCLUDE USING gist (room_id WITH =, daterange(check_in, check_out) WITH &&) WHERE cancelled_at IS NULL` |
| Номер и бронь из одной гостиницы; возврат — по платежу и номеру той же брони | Составные внешние ключи |
| Карточный платёж — со ссылкой провайдера, наличный — с сотрудником и сразу успешный | `CHECK` в `payments` |
| Проведённый возврат — с сотрудником и временем, не раньше создания | `CHECK` в `refunds` |
| Статусы уборки согласованы с исполнителем и временем | `CHECK` в `housekeeping_tasks` |
| Возвраты — только по успешному платежу и не больше его суммы | Триггер `refunds_within_payment` под блокировкой платежа |
| Тариф нельзя ввести задним числом | Триггер `room_rates_not_backdated` |
| Email уникален без учёта регистра | `CHECK (email = lower(email))` и `UNIQUE (email)` |

## Что в базе, а что в приложении

В базе — правила, которые должны соблюдаться при любой записи, в том числе из `psql` или пакетной загрузки:
- ограничения;
- журнал статусов;
- лимит возвратов;
- снимок типа номера;
- аудит;
- формулы суммы брони и тарифа на дату.

Формулы существуют в одном экземпляре: `booking_total()` и `room_rate_on()`. Их используют API, представления и отчёты.

В приложении — правила, которым нужен контекст запроса:
- кто действует и в какой роли;
- допустимые переходы статусов;
- проверка вместимости и дат;
- порядок блокировок;
- понятные коды ошибок.

Проверки свободных номеров и остатка к оплате приложение делает заранее, чтобы ответить конкретным кодом (`rooms_unavailable`, `overpayment`). Ограничения базы остаются последней защитой. Ошибки СУБД, которые сервис не перехватил, общий обработчик переводит в HTTP по SQLSTATE: `409`, `422` или `503`.

Сотрудник, от имени которого идёт операция, передаётся в базу через `set_config('app.staff_id', …, true)` на время транзакции. Журнал статусов и аудит читают его оттуда.

## Производные данные

Для каждого производного показателя указаны исходные таблицы, способ обновления и допустимая задержка.

| Показатель | Источник истины | Как обновляется | Задержка |
|---|---|---|---|
| Сумма брони, `booking_summary` | Неотменённые позиции `booking_rooms` | Функция `booking_total()` при чтении | Нет |
| Баланс брони | `payments`, `refunds`, `booking_total()` | Вычисляется при чтении | Нет |
| Свободные номера | `booking_rooms`, `rooms`, `room_rates` | Вычисляется при чтении | Нет |
| Периоды тарифов, `room_rate_periods` | `room_rates` | Представление, `LEAD` при чтении | Нет |
| Журнал статусов | `bookings.status` | Триггер в той же транзакции | Нет |
| Аудит, `audit_log` | `payments`, `refunds`, `rooms`, `room_rates` | Триггеры в той же транзакции | Нет |
| Загрузка, выручка по типам, платежи, активность, отмены | Первичные таблицы | Запрос при чтении отчёта | Нет |
| Проданные ночи и выручка по дням, `hotel_daily_stats` | `booking_rooms` | `REFRESH MATERIALIZED VIEW CONCURRENTLY` по расписанию воркера каждые 5 минут | Обычно около пяти минут или меньше. При сбое дольше. Отчёт `performance` возвращает `refreshed_at` |

`hotel_daily_stats` — единственная копия, которая может отставать. Она нужна отчёту ADR/RevPAR: тот суммирует все ночи гостиницы и сравнивает дни между собой. Расписание хранится в `pgqueuer_schedules`. Задержку проверяют по отметке `refreshed_at` в отчёте.

## История и время

**Тарифы.** Версии `room_rates` с датой начала `valid_from`; конец версии вычисляет `LEAD` в `room_rate_periods`. Цена брони — тариф на дату заезда для всех ночей позиции. Это упрощение: цена фиксируется при бронировании в `agreed_nightly_rate`.

**Без записи задним числом.** Версию тарифа нельзя начать в прошлом: прошлые цены уже названы гостям и записаны в брони. Дата начала действия `valid_from` может быть позже момента внесения `recorded_at`. Приложение добавляет новые версии, не исправляя старые. Бивременная модель с `recorded_to` и запросами «по состоянию на» не нужна. Кто и когда менял тарифы и номера, видно в `audit_log`.

**Каталог номеров.** Отчёты не должны меняться задним числом:
- позиция хранит проданный тип номера `booking_rooms.room_type_id`;
- номер учитывается в загрузке только с даты ввода `rooms.commissioned_on`;
- вместимость типа нельзя уменьшить ниже числа гостей в действующих бронях — ответ `409 capacity_below_bookings`.

Миграция `002_room_history` заполнила оба новых столбца по уже имеющимся данным.

**Даты отчётов** считаются в UTC.

**Что сознательно не сделано:**
- **Заселение по датам брони.** Сейчас заселиться можно в любой день, а не только внутри `[check_in, check_out)`. Чтобы это проверять, демоданные и тесты пришлось бы перевести с 2030 года на даты относительно текущей. Бронь на прошедшие даты уже запрещена.
- **Заголовок `Idempotency-Key`.** `POST /bookings` теперь возвращает номер и сумму брони. Повтор после таймаута получает `409 rooms_unavailable`, а созданную бронь клиент находит в `GET /guests/{id}/bookings`.
