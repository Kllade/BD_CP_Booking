from datetime import date

import httpx
import pytest

from tests_functional.support import TestDatabase

CATALOG_URL: str = '/api/v1'


def test_list_hotels_returns_seeded_catalog(api: httpx.Client) -> None:
    response = api.get(f'{CATALOG_URL}/hotels')

    assert response.status_code == 200
    assert response.json() == [
        {'id': 1, 'name': 'Волга', 'city': 'Казань'},
        {'id': 2, 'name': 'Гостиный двор', 'city': 'Казань'},
    ]


def test_create_hotel_appears_in_catalog(api: httpx.Client) -> None:
    request = {'name': '  Север  ', 'city': 'Пермь'}

    created = api.post(f'{CATALOG_URL}/hotels', json=request)
    listed = api.get(f'{CATALOG_URL}/hotels')

    assert created.status_code == 201
    assert created.json() == {'id': 3, 'name': 'Север', 'city': 'Пермь'}
    assert listed.status_code == 200
    assert listed.json()[-1] == created.json()


def test_create_hotel_rejects_blank_name(api: httpx.Client) -> None:
    response = api.post(f'{CATALOG_URL}/hotels', json={'name': '  ', 'city': 'Пермь'})

    assert response.status_code == 422
    assert response.json()['detail'][0]['loc'] == ['body', 'name']


def test_update_hotel_persists_the_new_name_and_city(api: httpx.Client) -> None:
    response = api.put(f'{CATALOG_URL}/hotels/1', json={'name': 'Новая Волга', 'city': 'Самара'})

    assert response.status_code == 200
    assert response.json() == {'id': 1, 'name': 'Новая Волга', 'city': 'Самара'}
    assert api.get(f'{CATALOG_URL}/hotels').json()[0] == response.json()


def test_list_room_types_returns_capacity(api: httpx.Client) -> None:
    response = api.get(f'{CATALOG_URL}/room-types')

    assert response.status_code == 200
    assert response.json() == [
        {'id': 1, 'name': 'Стандарт', 'capacity': 2},
        {'id': 2, 'name': 'Семейный', 'capacity': 4},
    ]


def test_create_room_type_appears_in_catalog(api: httpx.Client) -> None:
    response = api.post(f'{CATALOG_URL}/room-types', json={'name': 'Люкс', 'capacity': 3})

    assert response.status_code == 201
    assert response.json() == {'id': 3, 'name': 'Люкс', 'capacity': 3}
    listed = api.get(f'{CATALOG_URL}/room-types')
    assert listed.status_code == 200
    assert listed.json()[-1] == response.json()


def test_update_room_type_persists_its_new_capacity(api: httpx.Client) -> None:
    response = api.put(f'{CATALOG_URL}/room-types/1', json={'name': 'Стандарт плюс', 'capacity': 3})

    assert response.status_code == 200
    assert response.json() == {'id': 1, 'name': 'Стандарт плюс', 'capacity': 3}
    assert api.get(f'{CATALOG_URL}/room-types').json()[0] == response.json()


def test_list_rooms_limits_results_to_the_requested_hotel(api: httpx.Client) -> None:
    response = api.get(f'{CATALOG_URL}/hotels/2/rooms')

    assert response.status_code == 200
    assert response.json() == [
        {
            'id': 4,
            'hotel_id': 2,
            'number': '101',
            'room_type_id': 1,
            'commissioned_on': '2030-07-01',
            'decommissioned_on': None,
        }
    ]


def test_create_room_allows_reusing_a_number_from_another_hotel(*, api: httpx.Client, database: TestDatabase) -> None:
    [today] = database.fetch(query='SELECT current_date::text AS value')
    response = api.post(f'{CATALOG_URL}/hotels/2/rooms', json={'number': '102', 'room_type_id': 2})

    assert response.status_code == 201
    assert response.json() == {
        'id': 5,
        'hotel_id': 2,
        'number': '102',
        'room_type_id': 2,
        'commissioned_on': today['value'],
        'decommissioned_on': None,
    }
    assert api.get(f'{CATALOG_URL}/hotels/2/rooms').json()[-1] == response.json()


def test_update_room_changes_number_and_type(api: httpx.Client) -> None:
    response = api.put(f'{CATALOG_URL}/hotels/1/rooms/2', json={'number': '103', 'room_type_id': 2})

    assert response.status_code == 200
    assert response.json() == {
        'id': 2,
        'hotel_id': 1,
        'number': '103',
        'room_type_id': 2,
        'commissioned_on': '2030-07-01',
        'decommissioned_on': None,
    }
    assert api.get(f'{CATALOG_URL}/hotels/1/rooms').json()[1] == response.json()


@pytest.mark.parametrize(
    ('method', 'path', 'payload', 'expected_status', 'code'),
    [
        pytest.param('PUT', '/hotels/999', {'name': 'Север', 'city': 'Пермь'}, 404, 'not_found', id='unknown-hotel'),
        pytest.param(
            'POST', '/room-types', {'name': 'Стандарт', 'capacity': 2}, 409, 'duplicate_room_type', id='duplicate-type'
        ),
        pytest.param(
            'PUT',
            '/room-types/1',
            {'name': 'Семейный', 'capacity': 2},
            409,
            'duplicate_room_type',
            id='rename-to-existing',
        ),
        pytest.param('GET', '/hotels/999/rooms', None, 404, 'not_found', id='rooms-of-missing-hotel'),
        pytest.param(
            'POST',
            '/hotels/1/rooms',
            {'number': '101', 'room_type_id': 1},
            409,
            'duplicate_room_number',
            id='number-taken-in-same-hotel',
        ),
        pytest.param(
            'POST', '/hotels/1/rooms', {'number': '105', 'room_type_id': 999}, 404, 'not_found', id='unknown-room-type'
        ),
        pytest.param(
            'PUT',
            '/hotels/2/rooms/1',
            {'number': '105', 'room_type_id': 1},
            404,
            'not_found',
            id='room-in-another-hotel',
        ),
        pytest.param('GET', '/rooms/999/rates', None, 404, 'not_found', id='history-of-missing-room'),
        pytest.param(
            'POST',
            '/rooms/2/rates',
            {'valid_from': '2030-07-15', 'nightly_rate': '4700.00'},
            409,
            'duplicate_rate',
            id='duplicate-rate-start-date',
        ),
        pytest.param(
            'POST',
            '/guests',
            {'full_name': 'Анна Волкова', 'email': 'ANNA@example.org'},
            409,
            'duplicate_guest',
            id='email-collision-ignores-case',
        ),
        pytest.param(
            'POST',
            '/rooms/2/rates',
            {'valid_from': '2020-01-01', 'nightly_rate': '4700.00'},
            422,
            'rate_in_past',
            id='backdated-rate',
        ),
        pytest.param('GET', '/hotels/999', None, 404, 'not_found', id='missing-hotel'),
        pytest.param('GET', '/room-types/999', None, 404, 'not_found', id='missing-room-type'),
        pytest.param('GET', '/hotels/2/rooms/1', None, 404, 'not_found', id='room-of-another-hotel'),
        pytest.param('DELETE', '/room-types/1', None, 409, 'room_type_in_use', id='room-type-in-use'),
        pytest.param('GET', '/guests/999', None, 404, 'not_found', id='missing-guest'),
        pytest.param(
            'PUT',
            '/guests/1',
            {'full_name': 'Анна Волкова', 'email': 'IVAN@example.org'},
            409,
            'duplicate_guest',
            id='guest-email-taken',
        ),
        pytest.param('DELETE', '/guests/2', None, 409, 'guest_in_use', id='guest-with-bookings'),
    ],
)
def test_catalog_rejects_invalid_operation(
    *,
    api: httpx.Client,
    method: str,
    path: str,
    payload: dict[str, object] | None,
    expected_status: int,
    code: str,
) -> None:
    response = api.request(method, f'{CATALOG_URL}{path}', json=payload)

    assert response.status_code == expected_status
    assert response.json()['code'] == code


def test_available_rooms_excludes_reservations_and_counts_nights(api: httpx.Client) -> None:
    response = api.get(
        f'{CATALOG_URL}/rooms/available',
        params={'city': 'казань', 'check_in': '2030-07-15', 'check_out': '2030-07-17', 'guest_count': 2},
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            'room_id': 2,
            'hotel_id': 1,
            'hotel_name': 'Волга',
            'city': 'Казань',
            'number': '102',
            'room_type': 'Стандарт',
            'capacity': 2,
            'nightly_rate': '4200.00',
            'total_amount': '8400.00',
        },
    ]


@pytest.mark.parametrize(
    ('params', 'room_ids'),
    [
        pytest.param({}, [1, 4, 2, 3], id='cheapest-first'),
        pytest.param({'sort': '-total_amount', 'limit': 2}, [3, 2], id='most-expensive-first-page'),
        pytest.param({'sort': '-total_amount', 'limit': 2, 'offset': 2}, [4, 1], id='most-expensive-second-page'),
        pytest.param({'sort': '-capacity', 'limit': 1}, [3], id='largest-first'),
    ],
)
def test_available_rooms_can_be_sorted_and_paged(
    *, api: httpx.Client, params: dict[str, object], room_ids: list[int]
) -> None:
    search = {'city': 'Казань', 'check_in': '2030-07-20', 'check_out': '2030-07-22', 'guest_count': 1}

    response = api.get(f'{CATALOG_URL}/rooms/available', params={**search, **params})

    assert response.status_code == 200
    assert [room['room_id'] for room in response.json()] == room_ids


def test_available_rooms_rejects_a_zero_night_stay(api: httpx.Client) -> None:
    response = api.get(
        f'{CATALOG_URL}/rooms/available',
        params={'city': 'Казань', 'check_in': '2030-07-15', 'check_out': '2030-07-15'},
    )

    assert response.status_code == 422
    assert response.json()['code'] == 'invalid_dates'


def test_create_guest_normalizes_email(api: httpx.Client) -> None:
    response = api.post(f'{CATALOG_URL}/guests', json={'full_name': 'Ольга Орлова', 'email': 'OLGA@Example.org'})

    assert response.status_code == 201
    assert response.json() == {'id': 4, 'full_name': 'Ольга Орлова', 'email': 'olga@example.org', 'phone': None}


def test_get_hotel_returns_its_card(api: httpx.Client) -> None:
    response = api.get(f'{CATALOG_URL}/hotels/2')

    assert response.status_code == 200
    assert response.json() == {'id': 2, 'name': 'Гостиный двор', 'city': 'Казань'}


def test_room_and_room_type_cards_can_be_read(api: httpx.Client) -> None:
    room = api.get(f'{CATALOG_URL}/hotels/1/rooms/2')
    room_type = api.get(f'{CATALOG_URL}/room-types/2')

    assert room.status_code == room_type.status_code == 200
    assert (room.json()['id'], room.json()['number'], room.json()['room_type_id']) == (2, '102', 1)
    assert room_type.json() == {'id': 2, 'name': 'Семейный', 'capacity': 4}


def test_guest_card_can_be_read_updated_and_deleted(api: httpx.Client) -> None:
    card = api.get(f'{CATALOG_URL}/guests/1')
    updated = api.put(
        f'{CATALOG_URL}/guests/1',
        json={'full_name': 'Анна Волкова-Орлова', 'email': 'Anna.V@Example.org', 'phone': '+79001234599'},
    )
    deleted = api.delete(f'{CATALOG_URL}/guests/1')

    assert card.json() == {'id': 1, 'full_name': 'Анна Волкова', 'email': 'anna@example.org', 'phone': '+79001234501'}
    assert updated.status_code == 200
    assert updated.json() == {
        'id': 1,
        'full_name': 'Анна Волкова-Орлова',
        'email': 'anna.v@example.org',
        'phone': '+79001234599',
    }
    assert deleted.status_code == 204
    assert api.get(f'{CATALOG_URL}/guests/1').status_code == 404


def test_unused_room_type_can_be_deleted(api: httpx.Client) -> None:
    created = api.post(f'{CATALOG_URL}/room-types', json={'name': 'Люкс', 'capacity': 2}).json()

    response = api.delete(f'{CATALOG_URL}/room-types/{created["id"]}')

    assert response.status_code == 204
    assert [room_type['id'] for room_type in api.get(f'{CATALOG_URL}/room-types').json()] == [1, 2]


def test_rate_changes_at_start_of_new_version(api: httpx.Client) -> None:
    old_rate = api.get('/api/v1/rooms/2/rate', params={'on_date': '2030-07-14'})
    new_rate = api.get('/api/v1/rooms/2/rate', params={'on_date': '2030-07-15'})
    history = api.get('/api/v1/rooms/2/rates')

    assert old_rate.status_code == new_rate.status_code == history.status_code == 200
    assert old_rate.json() == {'valid_from': '2030-07-01', 'nightly_rate': '3500.00'}
    assert new_rate.json() == {'valid_from': '2030-07-15', 'nightly_rate': '4200.00'}
    assert [rate['valid_to'] for rate in history.json()] == ['2030-07-15', None]


def test_rate_before_the_first_version_is_missing(api: httpx.Client) -> None:
    response = api.get(f'{CATALOG_URL}/rooms/2/rate', params={'on_date': '2030-06-30'})

    assert response.status_code == 404
    assert response.json()['code'] == 'not_found'


def test_new_rate_version_is_effective_on_its_start_date(api: httpx.Client) -> None:
    request = {'valid_from': '2030-07-18', 'nightly_rate': '5100.00'}

    response = api.post(f'{CATALOG_URL}/rooms/2/rates', json=request)

    assert response.status_code == 201
    assert response.json() == {**request, 'recorded_at': response.json()['recorded_at']}
    assert api.get(f'{CATALOG_URL}/rooms/2/rate', params={'on_date': request['valid_from']}).json() == request


def test_swagger_exposes_the_demo_booking_and_reports(api: httpx.Client) -> None:
    swagger = api.get('/docs')
    openapi = api.get('/openapi.json').json()

    assert swagger.status_code == 200
    assert 'Swagger UI' in swagger.text
    assert '/api/v1/hotels/{hotel_id}/reports/occupancy' in openapi['paths']
    booking_body = openapi['paths']['/api/v1/bookings']['post']['requestBody']['content']['application/json']
    example = booking_body['examples']['demo']['value']
    assert (example['room_ids'], example['check_in']) == ([5, 7], date.today().isoformat())
