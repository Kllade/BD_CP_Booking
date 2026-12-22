from datetime import date, timedelta

import httpx
import pytest

API: str = '/api/v1'


@pytest.mark.parametrize(
    ('guest_id', 'expected_booking_ids'),
    [pytest.param(3, [3, 2], id='only-guest-bookings'), pytest.param(1, [], id='guest-without-bookings')],
)
def test_list_guest_bookings(*, api: httpx.Client, guest_id: int, expected_booking_ids: list[int]) -> None:
    response = api.get(f'{API}/guests/{guest_id}/bookings')

    assert response.status_code == 200
    assert [booking['id'] for booking in response.json()] == expected_booking_ids


@pytest.mark.parametrize(
    ('params', 'expected_booking_ids'),
    [
        pytest.param({}, [3, 2, 1], id='all-hotel-bookings'),
        pytest.param({'status': 'confirmed'}, [2], id='by-status'),
        pytest.param({'sort': '-total_amount'}, [2, 1, 3], id='most-expensive-first'),
        pytest.param({'sort': 'created_at', 'limit': '2'}, [1, 2], id='first-page'),
        pytest.param({'limit': '1', 'offset': '1'}, [2], id='second-page-of-one'),
    ],
)
def test_list_hotel_bookings(
    *,
    api: httpx.Client,
    params: dict[str, str],
    expected_booking_ids: list[int],
) -> None:
    response = api.get(f'{API}/hotels/1/bookings', params=params)

    assert response.status_code == 200
    assert [booking['id'] for booking in response.json()] == expected_booking_ids


@pytest.mark.parametrize(
    ('booking_id', 'room_id', 'status', 'total_amount'),
    [
        pytest.param(2, 3, 'confirmed', '12200.00', id='confirmed-with-active-room'),
        pytest.param(3, 2, 'cancelled', '0.00', id='cancelled-room-excluded-from-total'),
    ],
)
def test_get_booking_includes_rooms_and_current_total(
    *,
    api: httpx.Client,
    booking_id: int,
    room_id: int,
    status: str,
    total_amount: str,
) -> None:
    response = api.get(f'{API}/bookings/{booking_id}')

    assert response.status_code == 200
    booking = response.json()
    assert (booking['id'], booking['status'], booking['total_amount']) == (booking_id, status, total_amount)
    assert [room['room_id'] for room in booking['rooms']] == [room_id]


def test_booking_history_contains_ordered_transitions(api: httpx.Client) -> None:
    response = api.get(f'{API}/bookings/1/history')

    assert response.status_code == 200
    assert [(event['previous_status'], event['new_status']) for event in response.json()] == [
        (None, 'pending'),
        ('pending', 'confirmed'),
        ('confirmed', 'checked_in'),
        ('checked_in', 'checked_out'),
    ]
    assert [event['changed_by'] for event in response.json()] == [None, 1, 1, 1]


def test_booking_history_requires_existing_booking(api: httpx.Client) -> None:
    response = api.get(f'{API}/bookings/999/history')

    assert response.status_code == 404
    assert response.json()['code'] == 'not_found'


@pytest.mark.parametrize(
    ('decision', 'total_amount'),
    [pytest.param('confirmed', '7600.00', id='confirm'), pytest.param('cancelled', '0.00', id='reject')],
)
def test_decision_is_saved_in_current_status_and_history(
    *,
    api: httpx.Client,
    decision: str,
    total_amount: str,
) -> None:
    response = api.patch(f'{API}/bookings/4/decision', json={'decision': decision, 'staff_id': 5})

    assert response.status_code == 200
    assert response.json()['status'] == decision
    assert response.json()['total_amount'] == total_amount
    history = api.get(f'{API}/bookings/4/history')
    assert history.status_code == 200
    assert [event['new_status'] for event in history.json()] == ['pending', decision]
    assert [event['changed_by'] for event in history.json()] == [None, 5]


def test_cancel_booking_releases_its_rooms(api: httpx.Client) -> None:
    response = api.post(f'{API}/bookings/2/cancel')

    assert response.status_code == 200
    booking = response.json()
    assert booking['status'] == 'cancelled'
    assert booking['total_amount'] == '0.00'
    assert booking['rooms'][0]['cancelled_at'] is not None
    assert api.get(f'{API}/bookings/2/history').json()[-1]['new_status'] == 'cancelled'


def test_cancel_room_cancels_booking_when_last_room_is_released(api: httpx.Client) -> None:
    response = api.post(f'{API}/bookings/2/rooms/3/cancel')

    assert response.status_code == 200
    booking = response.json()
    assert booking['status'] == 'cancelled'
    assert booking['total_amount'] == '0.00'
    assert booking['rooms'][0]['room_id'] == 3
    assert booking['rooms'][0]['cancelled_at'] is not None


@pytest.mark.parametrize(
    ('path', 'status', 'code'),
    [
        pytest.param('/bookings/1/cancel', 409, 'invalid_booking_state', id='whole-booking-after-stay'),
        pytest.param('/bookings/1/rooms/1/cancel', 409, 'invalid_booking_state', id='room-after-stay'),
        pytest.param('/bookings/2/rooms/2/cancel', 404, 'not_found', id='room-outside-booking'),
    ],
)
def test_cancellation_rejects_an_invalid_state_or_position(
    *,
    api: httpx.Client,
    path: str,
    status: int,
    code: str,
) -> None:
    response = api.post(f'{API}{path}')

    assert response.status_code == status
    assert response.json()['code'] == code


def test_cancelling_one_of_two_rooms_keeps_the_booking_and_refunds_the_difference(api: httpx.Client) -> None:
    request = {
        'guest_id': 1,
        'hotel_id': 1,
        'room_ids': [1, 2],
        'guest_count': 2,
        'check_in': '2030-07-20',
        'check_out': '2030-07-22',
    }
    created = api.post(f'{API}/bookings', json=request).json()
    booking_path = f'{API}/bookings/{created["booking_id"]}'
    payment = {'amount': created['total_amount'], 'method': 'cash', 'staff_id': 1}
    assert api.post(f'{booking_path}/payments', json=payment).status_code == 201

    response = api.post(f'{booking_path}/rooms/2/cancel', json={'staff_id': 1})

    assert response.status_code == 200
    booking = response.json()
    assert (created['total_amount'], booking['total_amount'], booking['status']) == ('15400.00', '7000.00', 'pending')
    assert [(room['room_id'], room['cancelled_at'] is None) for room in booking['rooms']] == [(1, True), (2, False)]
    [paid] = api.get(f'{booking_path}/payments').json()
    assert [(refund['room_id'], refund['amount']) for refund in paid['refunds']] == [(2, '8400.00')]


@pytest.mark.parametrize(
    ('check_out', 'status'),
    [pytest.param('2030-10-18', 200, id='ninety-nights'), pytest.param('2030-10-19', 422, id='ninety-one-nights')],
)
def test_booking_length_is_limited(*, api: httpx.Client, check_out: str, status: int) -> None:
    request = {'guest_id': 1, 'hotel_id': 1, 'room_ids': [2], 'guest_count': 1, 'check_in': '2030-07-20'}

    response = api.post(f'{API}/bookings', json={**request, 'check_out': check_out})

    assert response.status_code == status
    if status == 422:
        assert response.json()['code'] == 'stay_too_long'
        assert api.get(f'{API}/guests/1/bookings').json() == []


def test_booking_cannot_start_in_the_past(api: httpx.Client) -> None:
    yesterday = date.today() - timedelta(days=1)
    response = api.post(
        f'{API}/bookings',
        json={
            'guest_id': 1,
            'hotel_id': 1,
            'room_ids': [2],
            'guest_count': 1,
            'check_in': yesterday.isoformat(),
            'check_out': date.today().isoformat(),
        },
    )

    assert response.status_code == 422
    assert response.json()['code'] == 'past_check_in'
