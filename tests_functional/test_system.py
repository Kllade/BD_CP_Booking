import httpx
import pytest

from tests_functional.support import TestDatabase


def test_root_redirects_to_swagger(api: httpx.Client) -> None:
    response = api.get('/')

    assert response.status_code == 307
    assert response.headers['location'] == '/docs'


def test_following_root_redirect_opens_swagger(api: httpx.Client) -> None:
    response = api.get('/', follow_redirects=True)

    assert response.status_code == 200
    assert response.url.path == '/docs'
    assert 'Swagger UI' in response.text


def test_health_reports_an_available_database(api: httpx.Client) -> None:
    response = api.get('/health')

    assert response.status_code == 200
    assert response.json() == {'status': 'ok'}


def test_health_recovers_after_a_closed_database_connection(*, api: httpx.Client, database: TestDatabase) -> None:
    terminated = database.fetch(
        query="""
        SELECT pg_terminate_backend(pid, 5000) AS terminated
        FROM pg_stat_activity
        WHERE datname = current_database() AND pid <> pg_backend_pid()
        """
    )
    assert terminated == [{'terminated': True}]

    response = api.get('/health')

    assert response.status_code == 200
    assert response.json() == {'status': 'ok'}


@pytest.mark.parametrize(
    ('sqlstate', 'status', 'code'),
    [
        pytest.param('serialization_failure', 409, 'transaction_conflict', id='serialization-failure'),
        pytest.param('deadlock_detected', 409, 'transaction_conflict', id='deadlock'),
        pytest.param('query_canceled', 503, 'query_timeout', id='statement-timeout'),
        pytest.param('check_violation', 422, 'constraint_violation', id='unexpected-check-violation'),
    ],
)
def test_unexpected_database_errors_map_to_http_status(
    *, api: httpx.Client, database: TestDatabase, sqlstate: str, status: int, code: str
) -> None:
    database.execute(f"""
        CREATE FUNCTION fail_test_booking() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'intentional database failure' USING ERRCODE = '{sqlstate}';
        END;
        $$;
        CREATE TRIGGER fail_test_booking BEFORE INSERT ON bookings
        FOR EACH ROW EXECUTE FUNCTION fail_test_booking();
    """)
    booking = {
        'guest_id': 1,
        'hotel_id': 1,
        'room_ids': [2],
        'guest_count': 1,
        'check_in': '2030-07-20',
        'check_out': '2030-07-21',
    }

    response = api.post('/api/v1/bookings', json=booking)

    assert response.status_code == status
    assert response.json()['code'] == code
