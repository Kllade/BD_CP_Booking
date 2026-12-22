import httpx
import pytest

from tests_functional.support import TestDatabase

API: str = '/api/v1'
SEARCH: dict[str, str] = {'city': 'Казань', 'check_in': '2030-07-15', 'check_out': '2030-07-17', 'guest_count': '2'}
ROOM_PATH: str = f'{API}/hotels/1/rooms/2/decommission'


def test_decommission_removes_room_from_search_and_null_restores_it(api: httpx.Client) -> None:
    withdrawn = api.post(ROOM_PATH, json={'decommissioned_on': '2030-07-16'})
    unavailable = api.get(f'{API}/rooms/available', params=SEARCH)
    last_night = api.get(f'{API}/rooms/available', params={**SEARCH, 'check_out': '2030-07-16'})
    restored = api.post(ROOM_PATH, json={'decommissioned_on': None})
    available = api.get(f'{API}/rooms/available', params=SEARCH)

    assert withdrawn.status_code == restored.status_code == 200
    assert withdrawn.json()['decommissioned_on'] == '2030-07-16'
    assert unavailable.status_code == last_night.status_code == available.status_code == 200
    assert unavailable.json() == []
    assert [room['room_id'] for room in last_night.json()] == [2]
    assert restored.json()['decommissioned_on'] is None
    assert [room['room_id'] for room in available.json()] == [2]


def test_decommissioned_room_cannot_be_booked(api: httpx.Client) -> None:
    assert api.post(ROOM_PATH, json={'decommissioned_on': '2030-07-16'}).status_code == 200
    response = api.post(
        f'{API}/bookings',
        json={
            'guest_id': 1,
            'hotel_id': 1,
            'room_ids': [2],
            'guest_count': 2,
            'check_in': '2030-07-15',
            'check_out': '2030-07-17',
        },
    )

    assert response.status_code == 409
    assert response.json()['code'] == 'room_decommissioned'


@pytest.mark.parametrize(
    ('hotel_id', 'room_id', 'status', 'code'),
    [
        pytest.param(1, 3, 409, 'room_has_bookings', id='existing-reservation'),
        pytest.param(2, 2, 404, 'not_found', id='room-in-another-hotel'),
    ],
)
def test_decommission_requires_owned_room_without_active_bookings(
    *, api: httpx.Client, hotel_id: int, room_id: int, status: int, code: str
) -> None:
    response = api.post(
        f'{API}/hotels/{hotel_id}/rooms/{room_id}/decommission', json={'decommissioned_on': '2030-07-16'}
    )

    assert response.status_code == status
    assert response.json()['code'] == code


def test_occupancy_uses_the_room_inventory_for_each_night(api: httpx.Client) -> None:
    assert api.post(ROOM_PATH, json={'decommissioned_on': '2030-07-16'}).status_code == 200
    response = api.get(f'{API}/hotels/1/reports/occupancy', params={'date_from': '2030-07-14', 'date_to': '2030-07-18'})

    assert response.status_code == 200
    assert [day['total_rooms'] for day in response.json()] == [3, 3, 2, 2]


def test_invalid_phone_is_rejected(api: httpx.Client) -> None:
    response = api.post(f'{API}/guests', json={'full_name': 'Тест', 'email': 'new@example.org', 'phone': '123'})

    assert response.status_code == 422
    assert response.json()['detail'][0]['loc'] == ['body', 'phone']


@pytest.mark.parametrize(
    ('check_in', 'status'),
    [pytest.param('2030-07-15', 409, id='before-commissioning'), pytest.param('2030-07-16', 200, id='in-service')],
)
def test_room_can_be_booked_only_after_commissioning(
    *, api: httpx.Client, database: TestDatabase, check_in: str, status: int
) -> None:
    database.execute("""
        INSERT INTO rooms (hotel_id, room_type_id, number, commissioned_on) VALUES (1, 1, '301', '2030-07-16');
        INSERT INTO room_rates (room_id, valid_from, nightly_rate) VALUES (5, '2030-07-01', 3000);
    """)

    response = api.post(
        f'{API}/bookings',
        json={
            'guest_id': 1,
            'hotel_id': 1,
            'room_ids': [5],
            'guest_count': 1,
            'check_in': check_in,
            'check_out': '2030-07-17',
        },
    )

    assert response.status_code == status
    if status == 409:
        assert response.json()['code'] == 'room_not_commissioned'


@pytest.mark.parametrize(
    ('capacity', 'status'),
    [pytest.param(2, 409, id='below-booked-guests'), pytest.param(3, 200, id='fits-booked-guests')],
)
def test_room_type_capacity_cannot_drop_below_active_bookings(*, api: httpx.Client, capacity: int, status: int) -> None:
    response = api.put(f'{API}/room-types/2', json={'name': 'Семейный', 'capacity': capacity})

    assert response.status_code == status
    if status == 409:
        assert response.json()['code'] == 'capacity_below_bookings'
        assert api.get(f'{API}/room-types').json()[1]['capacity'] == 4


def test_room_without_bookings_is_deleted_with_its_rates(*, api: httpx.Client, database: TestDatabase) -> None:
    room = api.post(f'{API}/hotels/2/rooms', json={'number': '102', 'room_type_id': 1}).json()
    rate = {'valid_from': '2030-07-01', 'nightly_rate': '3000'}
    assert api.post(f'{API}/rooms/{room["id"]}/rates', json=rate).status_code == 201

    response = api.delete(f'{API}/hotels/2/rooms/{room["id"]}')

    assert response.status_code == 204
    assert [item['id'] for item in api.get(f'{API}/hotels/2/rooms').json()] == [4]
    assert database.fetch(query=f'SELECT room_id FROM room_rates WHERE room_id = {room["id"]}') == []


@pytest.mark.parametrize(
    ('hotel_id', 'room_id', 'status', 'code'),
    [
        pytest.param(1, 1, 409, 'room_in_use', id='room-with-bookings'),
        pytest.param(2, 1, 404, 'not_found', id='room-in-another-hotel'),
    ],
)
def test_room_with_history_cannot_be_deleted(
    *, api: httpx.Client, hotel_id: int, room_id: int, status: int, code: str
) -> None:
    response = api.delete(f'{API}/hotels/{hotel_id}/rooms/{room_id}')

    assert response.status_code == status
    assert response.json()['code'] == code
