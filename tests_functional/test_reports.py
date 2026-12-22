from datetime import UTC, datetime, timedelta

import httpx
import pytest

from tests_functional.support import TestDatabase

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
        {
            'room_type_id': 1,
            'room_type': 'Стандарт',
            'booked_nights': 2,
            'total_amount': '7000.00',
            'revenue_rank': 2,
            'share_percent': '36.46',
        },
        {
            'room_type_id': 2,
            'room_type': 'Семейный',
            'booked_nights': 2,
            'total_amount': '12200.00',
            'revenue_rank': 1,
            'share_percent': '63.54',
        },
    ]


def test_booking_value_keeps_the_room_type_that_was_sold(api: httpx.Client) -> None:
    before = api.get(f'{REPORTS_URL}/booking-value', params=PERIOD).json()
    assert api.put('/api/v1/hotels/1/rooms/1', json={'number': '101', 'room_type_id': 2}).status_code == 200

    after = api.get(f'{REPORTS_URL}/booking-value', params=PERIOD).json()

    assert after == before
    assert [(row['room_type_id'], row['booked_nights']) for row in after] == [(1, 2), (2, 2)]


def test_occupancy_of_past_nights_ignores_rooms_added_later(*, api: httpx.Client, database: TestDatabase) -> None:
    database.execute(
        "INSERT INTO rooms (hotel_id, room_type_id, number, commissioned_on) VALUES (1, 1, '301', '2030-07-15')"
    )

    response = api.get(f'{REPORTS_URL}/occupancy', params=PERIOD)

    assert [(row['stay_date'], row['total_rooms']) for row in response.json()] == [
        ('2030-07-14', 3),
        ('2030-07-15', 4),
        ('2030-07-16', 4),
        ('2030-07-17', 4),
    ]


def test_performance_report_computes_adr_and_revpar(api: httpx.Client) -> None:
    response = api.get(f'{REPORTS_URL}/performance', params=PERIOD)

    assert response.status_code == 200
    rows = response.json()
    assert all(row['refreshed_at'] is not None for row in rows)
    assert [
        (
            row['stay_date'],
            row['rooms_in_service'],
            row['rooms_sold'],
            row['room_revenue'],
            row['average_daily_rate'],
            row['revenue_per_available_room'],
            row['revenue_per_available_room_7d'],
        )
        for row in rows
    ] == [
        ('2030-07-14', 3, 1, '3500.00', '3500.00', '1166.67', '333.33'),
        ('2030-07-15', 3, 2, '9600.00', '4800.00', '3200.00', '790.48'),
        ('2030-07-16', 3, 1, '6100.00', '6100.00', '2033.33', '1080.95'),
        ('2030-07-17', 3, 0, '0.00', None, '0.00', '1080.95'),
    ]


def test_performance_report_changes_only_after_statistics_refresh(*, api: httpx.Client, database: TestDatabase) -> None:
    booking = {
        'guest_id': 1,
        'hotel_id': 1,
        'room_ids': [2],
        'guest_count': 1,
        'check_in': '2030-07-15',
        'check_out': '2030-07-16',
    }
    assert api.post('/api/v1/bookings', json=booking).status_code == 200
    night = {'date_from': '2030-07-15', 'date_to': '2030-07-16'}

    stale = api.get(f'{REPORTS_URL}/performance', params=night).json()
    database.execute('CALL refresh_hotel_daily_stats()')
    fresh = api.get(f'{REPORTS_URL}/performance', params=night).json()

    assert (stale[0]['rooms_sold'], stale[0]['room_revenue']) == (2, '9600.00')
    assert (fresh[0]['rooms_sold'], fresh[0]['room_revenue']) == (3, '13800.00')
    assert fresh[0]['refreshed_at'] > stale[0]['refreshed_at']


def test_revenue_snapshot_updates_only_after_an_explicit_refresh(api: httpx.Client) -> None:
    initial = api.get(f'{REPORTS_URL}/revenue-by-type', params=PERIOD)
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
    booking = {
        'guest_id': 1,
        'hotel_id': 1,
        'room_ids': [2],
        'guest_count': 2,
        'check_in': '2030-07-30',
        'check_out': '2030-08-02',
    }
    assert api.post('/api/v1/bookings', json=booking).status_code == 200
    two_months = {'date_from': '2030-07-14', 'date_to': '2030-08-15'}
    assert api.get(f'{REPORTS_URL}/revenue-by-type', params=two_months).json() == initial.json()

    refreshed = api.post(f'{REPORTS_URL}/revenue-by-type/refresh')

    assert refreshed.status_code == 200
    assert (refreshed.json()['row_count'], refreshed.json()['triggered_by']) == (4, 'api')
    assert api.get(f'{REPORTS_URL}/revenue-by-type/refresh').json() == refreshed.json()
    assert [
        (row['month_start'], row['room_type_id'], row['booked_nights'], row['revenue'])
        for row in api.get(f'{REPORTS_URL}/revenue-by-type', params=two_months).json()
    ] == [
        ('2030-07-01', 1, 5, '18900.00'),
        ('2030-07-01', 2, 2, '12200.00'),
        ('2030-08-01', 1, 1, '4200.00'),
    ]


def test_revenue_snapshot_keeps_the_room_type_recorded_at_booking_time(api: httpx.Client) -> None:
    before = api.get(f'{REPORTS_URL}/revenue-by-type', params=PERIOD).json()

    assert api.put('/api/v1/hotels/1/rooms/1', json={'number': '101', 'room_type_id': 2}).status_code == 200
    assert api.post(f'{REPORTS_URL}/revenue-by-type/refresh').status_code == 200

    assert api.get(f'{REPORTS_URL}/revenue-by-type', params=PERIOD).json() == before


def test_revenue_refresh_requires_an_existing_hotel(api: httpx.Client) -> None:
    for response in (
        api.post('/api/v1/hotels/999/reports/revenue-by-type/refresh'),
        api.get('/api/v1/hotels/999/reports/revenue-by-type/refresh'),
    ):
        assert (response.status_code, response.json()['code']) == (404, 'not_found')


@pytest.mark.parametrize(
    ('min_cancellations', 'expected'),
    [pytest.param(2, [(1, 2)], id='repeated-cancellations'), pytest.param(3, [], id='below-threshold')],
)
def test_cancellations_report_keeps_guests_above_threshold(
    *, api: httpx.Client, min_cancellations: int, expected: list[tuple[int, int]]
) -> None:
    for room_id in (1, 2):
        booking = {
            'guest_id': 1,
            'hotel_id': 1,
            'room_ids': [room_id],
            'guest_count': 1,
            'check_in': '2030-07-20',
            'check_out': '2030-07-21',
        }
        booking_id = api.post('/api/v1/bookings', json=booking).json()['booking_id']
        assert api.post(f'/api/v1/bookings/{booking_id}/cancel').status_code == 200
    today = datetime.now(UTC).date()
    period = {'date_from': today.isoformat(), 'date_to': (today + timedelta(days=1)).isoformat()}

    response = api.get(f'{REPORTS_URL}/cancellations', params={**period, 'min_cancellations': min_cancellations})

    assert response.status_code == 200
    assert [(row['guest_id'], row['cancellations']) for row in response.json()] == expected


def test_cancellations_report_ignores_requests_rejected_by_the_hotel(api: httpx.Client) -> None:
    decision = {'decision': 'cancelled', 'staff_id': 5}
    assert api.patch('/api/v1/bookings/4/decision', json=decision).status_code == 200
    today = datetime.now(UTC).date()
    period = {'date_from': today.isoformat(), 'date_to': (today + timedelta(days=1)).isoformat()}

    response = api.get('/api/v1/hotels/2/reports/cancellations', params={**period, 'min_cancellations': 1})

    assert response.status_code == 200
    assert response.json() == []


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
    assert [
        (row['event_date'], row['paid_amount'], row['refunded_amount'], row['net_amount'], row['cumulative_net_amount'])
        for row in response.json()
    ] == [
        ('2030-07-12', '10500.00', '0.00', '10500.00', '10500.00'),
        ('2030-07-13', '0.00', '0.00', '0.00', '10500.00'),
        ('2030-07-14', '8500.00', '0.00', '8500.00', '19000.00'),
        ('2030-07-15', '0.00', '3500.00', '-3500.00', '15500.00'),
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
        pytest.param(1, '2031-07-16', 422, 'report_period_too_long', id='period-longer-than-a-year'),
        pytest.param(999, '2030-07-18', 404, 'not_found', id='unknown-hotel'),
    ],
)
@pytest.mark.parametrize(
    'report',
    [
        'occupancy',
        'booking-value',
        'status-changes',
        'payments',
        'staff-activity',
        'performance',
        'cancellations',
        'revenue-by-type',
    ],
)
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
