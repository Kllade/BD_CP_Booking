import httpx
import pytest

from tests_functional.support import TestDatabase, move_booking

API: str = '/api/v1'


@pytest.mark.parametrize(
    ('params', 'staff_ids'),
    [
        pytest.param({}, [1, 2, 3, 4], id='all-employees'),
        pytest.param({'active': 'true'}, [1, 2, 3], id='active-employees'),
        pytest.param({'active': 'false'}, [4], id='dismissed-employees'),
    ],
)
def test_staff_list_filters_by_employment(*, api: httpx.Client, params: dict[str, str], staff_ids: list[int]) -> None:
    response = api.get(f'{API}/hotels/1/staff', params=params)

    assert response.status_code == 200
    assert [employee['id'] for employee in response.json()] == staff_ids


def test_create_staff_assigns_hotel_and_role(api: httpx.Client) -> None:
    response = api.post(f'{API}/hotels/2/staff', json={'full_name': 'Тестовый сотрудник', 'role': 'manager'})

    assert response.status_code == 201
    employee = response.json()
    assert (employee['id'], employee['hotel_id'], employee['role'], employee['dismissed_at']) == (6, 2, 'manager', None)


def test_create_staff_rejects_unknown_hotel(api: httpx.Client) -> None:
    response = api.post(f'{API}/hotels/999/staff', json={'full_name': 'Тестовый сотрудник', 'role': 'manager'})

    assert response.status_code == 404
    assert response.json()['code'] == 'not_found'


def test_dismiss_staff_is_idempotent(api: httpx.Client) -> None:
    response = api.post(f'{API}/staff/2/dismiss')
    repeated = api.post(f'{API}/staff/2/dismiss')

    assert response.status_code == repeated.status_code == 200
    assert response.json()['dismissed_at'] is not None
    assert response.json() == repeated.json()


def test_dismiss_staff_requires_existing_employee(api: httpx.Client) -> None:
    response = api.post(f'{API}/staff/999/dismiss')

    assert response.status_code == 404
    assert response.json()['code'] == 'not_found'


@pytest.mark.parametrize(
    ('staff_id', 'code'),
    [
        pytest.param(4, 'staff_inactive', id='dismissed-employee'),
        pytest.param(5, 'staff_wrong_hotel', id='another-hotel'),
        pytest.param(2, 'staff_role_forbidden', id='housekeeper-cannot-confirm'),
    ],
)
def test_booking_decision_checks_employee_role(*, api: httpx.Client, staff_id: int, code: str) -> None:
    response = api.patch(f'{API}/bookings/2/decision', json={'decision': 'confirmed', 'staff_id': staff_id})

    assert response.status_code == 409
    assert response.json()['code'] == code


def test_cancel_booking_records_acting_employee(api: httpx.Client) -> None:
    response = api.post(f'{API}/bookings/2/cancel', json={'staff_id': 3})

    assert response.status_code == 200
    history = api.get(f'{API}/bookings/2/history').json()
    assert (history[-1]['new_status'], history[-1]['changed_by']) == ('cancelled', 3)


@pytest.mark.parametrize(
    'status',
    [pytest.param('done', id='finish-by-another'), pytest.param('in_progress', id='restart-by-another')],
)
def test_cleaning_can_only_be_continued_by_assignee(*, api: httpx.Client, database: TestDatabase, status: str) -> None:
    move_booking(database=database, booking_id=2)
    room_path = f'{API}/bookings/2/rooms/3'
    assert api.post(f'{room_path}/check-in', json={'staff_id': 1}).status_code == 200
    assert api.post(f'{room_path}/check-out', json={'staff_id': 1}).status_code == 200
    task_path = f'{API}/housekeeping-tasks/2'
    started = api.patch(task_path, json={'status': 'in_progress', 'staff_id': 2})

    response = api.patch(task_path, json={'status': status, 'staff_id': 3})

    assert started.status_code == 200
    assert started.json()['assigned_to'] == 2
    assert response.status_code == 409
    assert response.json()['code'] == 'cleaning_assigned_to_other'
