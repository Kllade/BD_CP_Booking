from datetime import date
from decimal import Decimal
from importlib.resources import files

import asyncpg

from hotel_booking.domain import (
    AvailableRoom,
    Guest,
    Hotel,
    Page,
    Rate,
    RateHistoryEntry,
    RateVersion,
    Room,
    RoomQuote,
    RoomSort,
    RoomType,
)
from hotel_booking.repositories.mappers import (
    available_room_mapper,
    guest_mapper,
    hotel_mapper,
    rate_history_mapper,
    rate_mapper,
    rate_version_mapper,
    room_mapper,
    room_quote_mapper,
    room_type_mapper,
)

RATE_HISTORY_SQL: str = files('hotel_booking.repositories').joinpath('queries/room_rate_history.sql').read_text('utf-8')
RATE_ON_DATE_SQL: str = files('hotel_booking.repositories').joinpath('queries/room_rate_on_date.sql').read_text('utf-8')
ROOM_QUOTES_SQL: str = """
    SELECT room.id AS room_id, room.hotel_id, room.number, hotel.name AS hotel_name, hotel.city,
           room_type.name AS room_type, room_type.capacity, rate.nightly_rate,
           room.commissioned_on, room.decommissioned_on
    FROM rooms AS room
    JOIN hotels AS hotel ON hotel.id = room.hotel_id
    JOIN room_types AS room_type ON room_type.id = room.room_type_id
    LEFT JOIN room_rate_periods AS rate ON rate.room_id = room.id
        AND daterange(rate.valid_from, rate.valid_to) @> $1::date
"""
ROOM_ORDER: dict[RoomSort, str] = {
    RoomSort.cheapest: 'total_amount, quote.room_id',
    RoomSort.most_expensive: 'total_amount DESC, quote.room_id',
    RoomSort.largest: 'quote.capacity DESC, total_amount, quote.room_id',
}


async def list_hotels(connection: asyncpg.Connection) -> list[Hotel]:
    rows = await connection.fetch('SELECT id, name, city FROM hotels ORDER BY id')
    return [hotel_mapper(row) for row in rows]


async def get_hotel(*, connection: asyncpg.Connection, hotel_id: int) -> Hotel | None:
    row = await connection.fetchrow('SELECT id, name, city FROM hotels WHERE id = $1', hotel_id)
    return hotel_mapper(row) if row is not None else None


async def create_hotel(*, connection: asyncpg.Connection, name: str, city: str) -> Hotel:
    query = 'INSERT INTO hotels (name, city) VALUES ($1, $2) RETURNING id, name, city'
    row = await connection.fetchrow(query, name, city)
    return hotel_mapper(row)


async def update_hotel(*, connection: asyncpg.Connection, hotel_id: int, name: str, city: str) -> Hotel | None:
    query = 'UPDATE hotels SET name = $2, city = $3 WHERE id = $1 RETURNING id, name, city'
    row = await connection.fetchrow(query, hotel_id, name, city)
    return hotel_mapper(row) if row is not None else None


async def list_room_types(connection: asyncpg.Connection) -> list[RoomType]:
    rows = await connection.fetch('SELECT id, name, capacity FROM room_types ORDER BY id')
    return [room_type_mapper(row) for row in rows]


async def get_room_type(*, connection: asyncpg.Connection, type_id: int) -> RoomType | None:
    row = await connection.fetchrow('SELECT id, name, capacity FROM room_types WHERE id = $1', type_id)
    return room_type_mapper(row) if row is not None else None


async def create_room_type(*, connection: asyncpg.Connection, name: str, capacity: int) -> RoomType:
    query = 'INSERT INTO room_types (name, capacity) VALUES ($1, $2) RETURNING id, name, capacity'
    row = await connection.fetchrow(query, name, capacity)
    return room_type_mapper(row)


async def update_room_type(
    *,
    connection: asyncpg.Connection,
    type_id: int,
    name: str,
    capacity: int,
) -> RoomType | None:
    query = 'UPDATE room_types SET name = $2, capacity = $3 WHERE id = $1 RETURNING id, name, capacity'
    row = await connection.fetchrow(query, type_id, name, capacity)
    return room_type_mapper(row) if row is not None else None


async def lock_rooms_of_type(*, connection: asyncpg.Connection, type_id: int) -> None:
    await connection.execute('SELECT id FROM rooms WHERE room_type_id = $1 ORDER BY id FOR UPDATE', type_id)


async def delete_room_type(*, connection: asyncpg.Connection, type_id: int) -> bool:
    return await connection.fetchval('DELETE FROM room_types WHERE id = $1 RETURNING id', type_id) is not None


async def list_rooms(*, connection: asyncpg.Connection, hotel_id: int) -> list[Room]:
    rows = await connection.fetch('SELECT * FROM rooms WHERE hotel_id = $1 ORDER BY id', hotel_id)
    return [room_mapper(row) for row in rows]


async def get_room(*, connection: asyncpg.Connection, room_id: int) -> Room | None:
    row = await connection.fetchrow('SELECT * FROM rooms WHERE id = $1', room_id)
    return room_mapper(row) if row is not None else None


async def lock_hotel_room(*, connection: asyncpg.Connection, hotel_id: int, room_id: int) -> Room | None:
    row = await connection.fetchrow('SELECT * FROM rooms WHERE hotel_id = $1 AND id = $2 FOR UPDATE', hotel_id, room_id)
    return room_mapper(row) if row is not None else None


async def create_room(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    room_type_id: int,
    number: str,
) -> Room:
    query = 'INSERT INTO rooms (hotel_id, room_type_id, number) VALUES ($1, $2, $3) RETURNING *'
    row = await connection.fetchrow(query, hotel_id, room_type_id, number)
    return room_mapper(row)


async def update_room(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    room_id: int,
    room_type_id: int,
    number: str,
) -> Room | None:
    query = 'UPDATE rooms SET room_type_id = $3, number = $4 WHERE hotel_id = $1 AND id = $2 RETURNING *'
    row = await connection.fetchrow(query, hotel_id, room_id, room_type_id, number)
    return room_mapper(row) if row is not None else None


async def delete_room(*, connection: asyncpg.Connection, hotel_id: int, room_id: int) -> bool:
    query = 'DELETE FROM rooms WHERE hotel_id = $1 AND id = $2 RETURNING id'
    return await connection.fetchval(query, hotel_id, room_id) is not None


async def lock_rooms(*, connection: asyncpg.Connection, room_ids: list[int]) -> list[int]:
    rows = await connection.fetch(
        'SELECT id FROM rooms WHERE id = ANY($1::bigint[]) ORDER BY id FOR UPDATE',
        room_ids,
    )
    return [row['id'] for row in rows]


async def set_decommissioned_on(
    *,
    connection: asyncpg.Connection,
    room_id: int,
    decommissioned_on: date | None,
) -> Room:
    row = await connection.fetchrow(
        'UPDATE rooms SET decommissioned_on = $2 WHERE id = $1 RETURNING *', room_id, decommissioned_on
    )
    return room_mapper(row)


async def list_rates(*, connection: asyncpg.Connection, room_id: int) -> list[RateHistoryEntry]:
    rows = await connection.fetch(RATE_HISTORY_SQL, room_id)
    return [rate_history_mapper(row) for row in rows]


async def get_rate(*, connection: asyncpg.Connection, room_id: int, on_date: date) -> Rate | None:
    row = await connection.fetchrow(RATE_ON_DATE_SQL, room_id, on_date)
    return rate_mapper(row) if row is not None else None


async def add_rate(
    *,
    connection: asyncpg.Connection,
    room_id: int,
    valid_from: date,
    nightly_rate: Decimal,
) -> RateVersion | None:
    row = await connection.fetchrow(
        """
        INSERT INTO room_rates (room_id, valid_from, nightly_rate)
        VALUES ($1, $2, $3)
        ON CONFLICT (room_id, valid_from) DO NOTHING
        RETURNING room_id, valid_from, nightly_rate, recorded_at
        """,
        room_id,
        valid_from,
        nightly_rate,
    )
    return rate_version_mapper(row) if row is not None else None


async def get_room_quotes(
    *,
    connection: asyncpg.Connection,
    hotel_id: int,
    room_ids: list[int],
    check_in: date,
    check_out: date,
) -> list[RoomQuote]:
    rows = await connection.fetch(
        f"""
        SELECT quote.*, EXISTS (
            SELECT 1 FROM booking_rooms AS booked
            WHERE booked.room_id = quote.room_id AND booked.cancelled_at IS NULL
              AND booked.check_in < $4 AND booked.check_out > $1
        ) AS has_conflict
        FROM ({ROOM_QUOTES_SQL}) AS quote
        WHERE quote.hotel_id = $2 AND quote.room_id = ANY($3::bigint[])
        ORDER BY quote.room_id
        """,
        check_in,
        hotel_id,
        room_ids,
        check_out,
    )
    return [room_quote_mapper(row) for row in rows]


async def list_available_rooms(
    *,
    connection: asyncpg.Connection,
    city: str,
    check_in: date,
    check_out: date,
    guest_count: int,
    sort: RoomSort,
    page: Page,
) -> list[AvailableRoom]:
    rows = await connection.fetch(
        f"""
        SELECT quote.*, quote.nightly_rate * ($2::date - $1::date) AS total_amount
        FROM ({ROOM_QUOTES_SQL}) AS quote
        WHERE lower(quote.city) = lower($3)
          AND quote.capacity >= $4::integer
          AND quote.nightly_rate IS NOT NULL
          AND quote.commissioned_on <= $1::date
          AND (quote.decommissioned_on IS NULL OR $2::date <= quote.decommissioned_on)
          AND NOT EXISTS (
              SELECT 1 FROM booking_rooms AS booked
              WHERE booked.room_id = quote.room_id AND booked.cancelled_at IS NULL
                AND booked.check_in < $2 AND booked.check_out > $1
          )
        ORDER BY {ROOM_ORDER[sort]}
        LIMIT $5 OFFSET $6
        """,
        check_in,
        check_out,
        city,
        guest_count,
        page.limit,
        page.offset,
    )
    return [available_room_mapper(row) for row in rows]


async def get_guest(*, connection: asyncpg.Connection, guest_id: int) -> Guest | None:
    row = await connection.fetchrow('SELECT id, full_name, email, phone FROM guests WHERE id = $1', guest_id)
    return guest_mapper(row) if row is not None else None


async def update_guest(
    *, connection: asyncpg.Connection, guest_id: int, full_name: str, email: str, phone: str | None
) -> Guest | None:
    row = await connection.fetchrow(
        'UPDATE guests SET full_name = $2, email = $3, phone = $4 WHERE id = $1 RETURNING *',
        guest_id,
        full_name,
        email,
        phone,
    )
    return guest_mapper(row) if row is not None else None


async def delete_guest(*, connection: asyncpg.Connection, guest_id: int) -> bool:
    return await connection.fetchval('DELETE FROM guests WHERE id = $1 RETURNING id', guest_id) is not None


async def create_guest(
    *,
    connection: asyncpg.Connection,
    full_name: str,
    email: str,
    phone: str | None,
) -> Guest | None:
    row = await connection.fetchrow(
        'INSERT INTO guests (full_name, email, phone) VALUES ($1, $2, $3) ON CONFLICT (email) DO NOTHING RETURNING *',
        full_name,
        email,
        phone,
    )
    return guest_mapper(row) if row is not None else None
