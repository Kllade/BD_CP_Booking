import httpx
import pytest

REPORTS_URL: str = '/api/v1/hotels/1/reports'
PERIOD: dict[str, str] = {'date_from': '2030-07-14', 'date_to': '2030-07-18'}


def test_occupancy_lists_every_night_and_excludes_cancelled_positions(api: httpx.Client) -> None:
    response = api.get(f'{REPORTS_URL}/occupancy', params=PERIOD)

    assert response.status_code == 200
    assert response.json() == [
        {'stay_date': '2030-07-14', 'total_rooms': 3, 'booked_rooms': 1, 'occupancy_percent': '33.33'},
        {'stay_date': '2030-07-15', 'total_rooms': 3, 'booked_rooms': 2, 'occupancy_percent': '66.67'},
        {'stay_date': '2030-07-16', 'total_rooms': 3, 'booked_rooms': 1, 'occupancy_percent': '33.33'},
        {'stay_date': '2030-07-17', 'total_rooms': 3, 'booked_rooms': 0, 'occupancy_percent': '0.00'},
    ]


def test_booking_value_clips_nights_and_uses_the_agreed_rate(api: httpx.Client) -> None:
    rate = api.post('/api/v1/rooms/1/rates', json={'valid_from': '2030-07-13', 'nightly_rate': '4700.00'})
    assert rate.status_code == 201

    response = api.get(f'{REPORTS_URL}/booking-value', params=PERIOD)

    assert response.status_code == 200
    assert response.json() == [
        {'room_type_id': 1, 'room_type': 'Стандарт', 'booked_nights': 2, 'total_amount': '7000.00'},
        {'room_type_id': 2, 'room_type': 'Семейный', 'booked_nights': 2, 'total_amount': '12200.00'},
    ]


def test_booking_value_keeps_the_room_type_recorded_at_booking_time(api: httpx.Client) -> None:
    before = api.get(f'{REPORTS_URL}/booking-value', params=PERIOD).json()

    changed = api.put('/api/v1/hotels/1/rooms/1', json={'number': '101', 'room_type_id': 2})
    assert changed.status_code == 200

    after = api.get(f'{REPORTS_URL}/booking-value', params=PERIOD).json()

    assert after == before
    assert after == [
        {'room_type_id': 1, 'room_type': 'Стандарт', 'booked_nights': 2, 'total_amount': '7000.00'},
        {'room_type_id': 2, 'room_type': 'Семейный', 'booked_nights': 2, 'total_amount': '12200.00'},
    ]


def test_occupancy_ignores_rooms_commissioned_after_the_night(api: httpx.Client) -> None:
    created = api.post(
        '/api/v1/hotels/1/rooms',
        json={'number': '301', 'room_type_id': 1, 'commissioned_on': '2030-07-17'},
    )
    assert created.status_code == 201

    response = api.get(f'{REPORTS_URL}/occupancy', params=PERIOD)

    assert response.status_code == 200
    assert [day['total_rooms'] for day in response.json()] == [3, 3, 3, 4]


def test_revenue_snapshot_updates_only_after_an_explicit_refresh(api: httpx.Client) -> None:
    period = {'date_from': '2030-07-01', 'date_to': '2030-08-01'}
    initial = api.get(f'{REPORTS_URL}/revenue-by-type', params=period)
    assert initial.status_code == 200
    assert initial.json() == [
        {
            'month_start': '2030-07-01',
            'room_type_id': 1,
            'room_type': 'Стандарт',
            'booked_nights': 3,
            'revenue': '10500.00',
        },
        {
            'month_start': '2030-07-01',
            'room_type_id': 2,
            'room_type': 'Семейный',
            'booked_nights': 2,
            'revenue': '12200.00',
        },
    ]

    created = api.post(
        '/api/v1/bookings',
        json={
            'guest_id': 1,
            'hotel_id': 1,
            'room_ids': [2],
            'guest_count': 2,
            'check_in': '2030-07-20',
            'check_out': '2030-07-22',
        },
    )
    assert created.status_code == 200
    assert api.get(f'{REPORTS_URL}/revenue-by-type', params=period).json() == initial.json()

    refreshed = api.post(f'{REPORTS_URL}/revenue-by-type/refresh')
    assert refreshed.status_code == 200
    assert refreshed.json()['object_name'] == 'mv_monthly_room_type_revenue'
    assert refreshed.json()['row_count'] == 3

    updated = api.get(f'{REPORTS_URL}/revenue-by-type', params=period)
    assert updated.json() == [
        {
            'month_start': '2030-07-01',
            'room_type_id': 1,
            'room_type': 'Стандарт',
            'booked_nights': 5,
            'revenue': '18900.00',
        },
        {
            'month_start': '2030-07-01',
            'room_type_id': 2,
            'room_type': 'Семейный',
            'booked_nights': 2,
            'revenue': '12200.00',
        },
    ]

    status = api.get(f'{REPORTS_URL}/revenue-by-type/refresh')
    assert status.status_code == 200
    assert status.json()['row_count'] == 3


def test_revenue_snapshot_keeps_the_room_type_recorded_at_booking_time(api: httpx.Client) -> None:
    period = {'date_from': '2030-07-01', 'date_to': '2030-08-01'}
    before = api.get(f'{REPORTS_URL}/revenue-by-type', params=period).json()

    assert api.put('/api/v1/hotels/1/rooms/1', json={'number': '101', 'room_type_id': 2}).status_code == 200
    assert api.post(f'{REPORTS_URL}/revenue-by-type/refresh').status_code == 200
    after = api.get(f'{REPORTS_URL}/revenue-by-type', params=period).json()

    assert after == before


def test_status_report_uses_history_instead_of_current_status(api: httpx.Client) -> None:
    response = api.get(f'{REPORTS_URL}/status-changes', params=PERIOD)

    assert response.status_code == 200
    assert response.json() == [
        {'event_date': '2030-07-14', 'status': 'pending', 'event_count': 2},
        {'event_date': '2030-07-14', 'status': 'confirmed', 'event_count': 1},
        {'event_date': '2030-07-15', 'status': 'cancelled', 'event_count': 1},
        {'event_date': '2030-07-16', 'status': 'checked_out', 'event_count': 1},
    ]


def test_payments_report_matches_settled_flows_by_utc_day(api: httpx.Client) -> None:
    response = api.get(f'{REPORTS_URL}/payments', params={'date_from': '2030-07-12', 'date_to': '2030-07-16'})

    assert response.status_code == 200
    assert response.json() == [
        {'event_date': '2030-07-12', 'paid_amount': '10500.00', 'refunded_amount': '0.00', 'net_amount': '10500.00'},
        {'event_date': '2030-07-13', 'paid_amount': '0.00', 'refunded_amount': '0.00', 'net_amount': '0.00'},
        {'event_date': '2030-07-14', 'paid_amount': '8500.00', 'refunded_amount': '0.00', 'net_amount': '8500.00'},
        {'event_date': '2030-07-15', 'paid_amount': '0.00', 'refunded_amount': '3500.00', 'net_amount': '-3500.00'},
    ]


def test_staff_report_includes_dismissed_employees_and_counts_actions(api: httpx.Client) -> None:
    response = api.get(f'{REPORTS_URL}/staff-activity', params={'date_from': '2030-07-12', 'date_to': '2030-07-17'})

    assert response.status_code == 200
    assert [
        (
            row['staff_id'],
            row['status_changes'],
            row['check_ins'],
            row['check_outs'],
            row['cash_payments'],
            row['refunds_completed'],
            row['cleanings_completed'],
        )
        for row in response.json()
    ] == [
        (1, 4, 1, 1, 1, 1, 0),
        (2, 0, 0, 0, 0, 0, 1),
        (3, 0, 0, 0, 0, 0, 0),
        (4, 0, 0, 0, 0, 0, 0),
    ]


@pytest.mark.parametrize(
    ('hotel_id', 'date_to', 'status', 'code'),
    [
        pytest.param(1, '2030-07-14', 422, 'invalid_report_period', id='empty-period'),
        pytest.param(999, '2030-07-18', 404, 'not_found', id='unknown-hotel'),
    ],
)
@pytest.mark.parametrize('report', ['occupancy', 'booking-value', 'status-changes', 'payments', 'staff-activity'])
def test_report_rejects_invalid_period_or_missing_hotel(
    *,
    api: httpx.Client,
    report: str,
    hotel_id: int,
    date_to: str,
    status: int,
    code: str,
) -> None:
    response = api.get(f'/api/v1/hotels/{hotel_id}/reports/{report}', params={**PERIOD, 'date_to': date_to})

    assert response.status_code == status
    assert response.json()['code'] == code
