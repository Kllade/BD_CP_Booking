import httpx
import pytest

from tests_functional.support import TestDatabase, move_booking

API: str = '/api/v1'


def test_check_in_for_a_confirmed_booking_opens_a_stay(*, api: httpx.Client, database: TestDatabase) -> None:
    move_booking(database=database, booking_id=2)

    response = api.post(f'{API}/bookings/2/rooms/3/check-in', json={'staff_id': 1})

    assert response.status_code == 200
    stay = response.json()
    assert (stay['booking_id'], stay['room_id'], stay['checked_out_at']) == (2, 3, None)
    assert stay['checked_in_at'] is not None
    assert stay['checked_in_by'] == 1
    assert api.get(f'{API}/bookings/2').json()['status'] == 'checked_in'


@pytest.mark.parametrize(
    ('starts_in_days', 'status'),
    [
        pytest.param(1, 409, id='day-before-arrival'),
        pytest.param(0, 200, id='arrival-day'),
        pytest.param(-1, 200, id='last-night'),
        pytest.param(-2, 409, id='departure-day'),
    ],
)
def test_check_in_is_allowed_only_during_the_booked_dates(
    *, api: httpx.Client, database: TestDatabase, starts_in_days: int, status: int
) -> None:
    move_booking(database=database, booking_id=2, starts_in_days=starts_in_days)

    response = api.post(f'{API}/bookings/2/rooms/3/check-in', json={'staff_id': 1})

    assert response.status_code == status
    if status == 409:
        assert response.json()['code'] == 'outside_stay_dates'
        assert api.get(f'{API}/bookings/2').json()['status'] == 'confirmed'


def test_check_in_requires_a_confirmed_booking(api: httpx.Client) -> None:
    response = api.post(f'{API}/bookings/4/rooms/4/check-in', json={'staff_id': 5})

    assert response.status_code == 409
    assert response.json()['code'] == 'check_in_not_allowed'


def test_check_out_without_check_in_is_rejected(api: httpx.Client) -> None:
    response = api.post(f'{API}/bookings/2/rooms/3/check-out', json={'staff_id': 1})

    assert response.status_code == 409
    assert response.json()['code'] == 'check_out_not_allowed'


def test_check_out_after_departure_returns_existing_stay(api: httpx.Client) -> None:
    response = api.post(f'{API}/bookings/1/rooms/1/check-out', json={'staff_id': 1})

    assert response.status_code == 200
    assert response.json() == {
        'id': 1,
        'booking_id': 1,
        'room_id': 1,
        'checked_in_at': '2030-07-13T13:00:00Z',
        'checked_out_at': '2030-07-16T08:00:00Z',
        'checked_in_by': 1,
        'checked_out_by': 1,
    }


@pytest.mark.parametrize(
    ('status', 'task_ids'),
    [pytest.param('done', [1], id='completed-task'), pytest.param('pending', [], id='no-pending-tasks')],
)
def test_list_housekeeping_filters_by_status(*, api: httpx.Client, status: str, task_ids: list[int]) -> None:
    response = api.get(f'{API}/hotels/1/housekeeping-tasks', params={'status': status})

    assert response.status_code == 200
    assert [task['id'] for task in response.json()] == task_ids


def test_completed_housekeeping_cannot_be_reopened(api: httpx.Client) -> None:
    response = api.patch(f'{API}/housekeeping-tasks/1', json={'status': 'in_progress', 'staff_id': 2})

    assert response.status_code == 409
    assert response.json()['code'] == 'invalid_cleaning_state'
