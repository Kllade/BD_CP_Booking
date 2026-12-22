import asyncio
import json
import subprocess
from contextlib import AbstractContextManager

import asyncpg
import httpx
import pytest

from tests_functional.support import TestDatabase, move_booking, publish_job, wait_until

BOOKINGS_URL: str = '/api/v1/bookings'
BOOKING_REQUEST: dict[str, object] = {
    'guest_id': 1,
    'hotel_id': 1,
    'room_ids': [2],
    'guest_count': 2,
    'check_in': '2030-07-15',
    'check_out': '2030-07-17',
}
QUEUED_JOBS_SQL: str = 'SELECT id FROM pgqueuer'
RETRIES_SQL: str = """
    SELECT job_id FROM pgqueuer_log
    WHERE entrypoint = 'notify_booking_reserved' AND status = 'queued' AND traceback IS NOT NULL
    ORDER BY id
"""

Worker = AbstractContextManager[subprocess.Popen[bytes]]


@pytest.mark.parametrize(
    ('room_ids', 'status', 'code'),
    [
        pytest.param([2, 2], 422, 'invalid_room_ids', id='duplicate-room-ids'),
        pytest.param([3], 409, 'rooms_unavailable', id='already-booked-room'),
        pytest.param([999], 422, 'invalid_rooms', id='unknown-room'),
    ],
)
def test_invalid_booking_request_is_never_enqueued(
    *,
    api: httpx.Client,
    database: TestDatabase,
    room_ids: list[int],
    status: int,
    code: str,
) -> None:
    response = api.post(BOOKINGS_URL, json={**BOOKING_REQUEST, 'room_ids': room_ids})

    assert response.status_code == status
    assert response.json()['code'] == code
    assert database.fetch(query=QUEUED_JOBS_SQL) == []
    assert api.get('/api/v1/guests/1/bookings').json() == []


def _reject_enqueue(database: TestDatabase) -> None:
    database.execute("""
        CREATE FUNCTION reject_test_enqueue() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'intentional enqueue failure';
        END;
        $$;
        CREATE TRIGGER reject_test_enqueue AFTER INSERT ON pgqueuer
        FOR EACH ROW EXECUTE FUNCTION reject_test_enqueue();
    """)


def test_enqueue_failure_rolls_back_the_reservation(*, api: httpx.Client, database: TestDatabase) -> None:
    _reject_enqueue(database)

    response = api.post(BOOKINGS_URL, json=BOOKING_REQUEST, headers={'Connection': 'close'})

    assert response.status_code == 500
    assert database.fetch(query=QUEUED_JOBS_SQL) == []
    assert database.fetch(query='SELECT job_id FROM pgqueuer_log') == []
    assert api.get('/api/v1/guests/1/bookings').json() == []
    assert database.fetch(query='SELECT booking_id FROM booking_rooms WHERE booking_id > 4') == []
    assert database.fetch(query='SELECT booking_id FROM booking_status_history WHERE booking_id > 4') == []


def test_competing_requests_create_one_booking(
    *,
    api: httpx.Client,
    database: TestDatabase,
) -> None:
    responses = asyncio.run(_submit_competing_requests(api=api, database=database))
    accepted, rejected = sorted(responses, key=lambda response: response.status_code)

    assert accepted.status_code == 200
    assert accepted.json() == {'status': 'ok', 'booking_id': 5, 'total_amount': '8400.00'}
    assert rejected.status_code == 409
    assert rejected.json()['code'] == 'rooms_unavailable'
    (booking,) = api.get('/api/v1/guests/1/bookings').json()
    assert (booking['id'], booking['status']) == (5, 'pending')
    assert database.fetch(
        query="""
        SELECT entrypoint, (convert_from(payload, 'UTF8')::jsonb ->> 'booking_id')::bigint AS booking_id
        FROM pgqueuer
    """
    ) == [
        {'entrypoint': 'notify_booking_reserved', 'booking_id': 5},
    ]
    assert database.fetch(query='SELECT room_id FROM booking_rooms WHERE booking_id = 5') == [{'room_id': 2}]


async def _submit_competing_requests(*, api: httpx.Client, database: TestDatabase) -> list[httpx.Response]:
    connection = await asyncpg.connect(database.dsn)
    try:
        async with (
            httpx.AsyncClient(base_url=api.base_url, timeout=10, trust_env=False) as client,
            asyncio.TaskGroup() as group,
        ):
            async with connection.transaction():
                await connection.execute('SELECT id FROM rooms WHERE id = 2 FOR UPDATE')
                first = group.create_task(client.post(BOOKINGS_URL, json=BOOKING_REQUEST))
                second = group.create_task(client.post(BOOKINGS_URL, json=BOOKING_REQUEST))
                await _wait_for_room_lock(connection=connection)
        return [first.result(), second.result()]
    finally:
        await connection.close()


async def _wait_for_room_lock(*, connection: asyncpg.Connection) -> None:
    query = """
        SELECT count(*) FROM pg_stat_activity
        WHERE datname = current_database() AND wait_event_type = 'Lock' AND query LIKE '%FOR UPDATE%'
    """
    async with asyncio.timeout(5):
        while True:
            await connection.execute('SELECT pg_stat_clear_snapshot()')
            if await connection.fetchval(query) == 2:
                return
            await asyncio.sleep(0.025)


def test_non_overlapping_reservations_hold_the_same_room(*, api: httpx.Client) -> None:
    _submit_booking(api)
    next_stay = {**BOOKING_REQUEST, 'check_in': '2030-07-17', 'check_out': '2030-07-19'}

    response = api.post(BOOKINGS_URL, json=next_stay)

    assert response.status_code == 200
    assert response.json() == {'status': 'ok', 'booking_id': 6, 'total_amount': '8400.00'}
    assert [booking['status'] for booking in api.get('/api/v1/guests/1/bookings').json()] == ['pending', 'pending']


def test_redelivery_uses_the_committed_result(*, api: httpx.Client, database: TestDatabase, worker: Worker) -> None:
    _submit_booking(api)
    job = database.fetch(query='SELECT entrypoint, payload FROM pgqueuer')[0]
    entrypoint, payload = job['entrypoint'], job['payload']
    assert isinstance(entrypoint, str) and isinstance(payload, bytes)

    with worker:
        _wait_for_empty_queue(database)
        cancelled = api.post(f'{BOOKINGS_URL}/5/cancel')
        assert cancelled.status_code == 200
        assert cancelled.json()['status'] == 'cancelled'
        asyncio.run(publish_job(database=database, entrypoint=entrypoint, payload=payload))
        _wait_for_empty_queue(database)

    assert json.loads(payload) == {'booking_id': 5}
    assert database.fetch(query='SELECT id, status FROM bookings WHERE guest_id = 1') == [
        {'id': 5, 'status': 'cancelled'},
    ]
    assert [entry['new_status'] for entry in api.get(f'{BOOKINGS_URL}/5/history').json()] == ['pending', 'cancelled']


def test_worker_retries_notification_for_an_existing_reservation(
    *,
    api: httpx.Client,
    database: TestDatabase,
    worker: Worker,
) -> None:
    _fail_notifications(database=database, attempts=1)
    _submit_booking(api)
    (job,) = database.fetch(query=QUEUED_JOBS_SQL)
    assert api.get(f'{BOOKINGS_URL}/5').json()['rooms'][0]['room_id'] == 2

    assert asyncio.run(_receive_notifications(database=database, worker=worker, channel='booking_reserved')) == ['5']

    assert database.fetch(query=RETRIES_SQL) == [{'job_id': job['id']}]
    assert database.fetch(query='SELECT last_value FROM notification_attempt') == [{'last_value': 2}]
    assert [entry['new_status'] for entry in api.get(f'{BOOKINGS_URL}/5/history').json()] == ['pending']


def test_pgqueuer_holds_a_job_after_two_retries(*, api: httpx.Client, database: TestDatabase, worker: Worker) -> None:
    _fail_notifications(database=database, attempts=3)
    _submit_booking(api)

    failed_jobs_sql = "SELECT status, attempts FROM pgqueuer WHERE status = 'failed'"
    with worker:
        wait_until(
            ready=lambda: bool(database.fetch(query=failed_jobs_sql)),
            description='PgQueuer to hold the failed job',
            timeout=25,
        )

    assert database.fetch(query=failed_jobs_sql) == [{'status': 'failed', 'attempts': 2}]
    assert api.get(f'{BOOKINGS_URL}/5').json()['status'] == 'pending'
    assert api.post(BOOKINGS_URL, json=BOOKING_REQUEST).json()['code'] == 'rooms_unavailable'


def test_booking_checkout_starts_housekeeping_workflow(*, api: httpx.Client, database: TestDatabase) -> None:
    _submit_booking(api)
    move_booking(database=database, booking_id=5)

    decision = api.patch(f'{BOOKINGS_URL}/5/decision', json={'decision': 'confirmed', 'staff_id': 1})
    arrival = api.post(f'{BOOKINGS_URL}/5/rooms/2/check-in', json={'staff_id': 1})
    departure = api.post(f'{BOOKINGS_URL}/5/rooms/2/check-out', json={'staff_id': 1})

    assert decision.status_code == arrival.status_code == departure.status_code == 200
    assert decision.json()['total_amount'] == '8400.00'
    assert decision.json()['guest_count'] == 2
    assert departure.json()['checked_out_at'] is not None
    history = api.get(f'{BOOKINGS_URL}/5/history').json()
    assert [entry['new_status'] for entry in history] == ['pending', 'confirmed', 'checked_in', 'checked_out']
    tasks = api.get('/api/v1/hotels/1/housekeeping-tasks', params={'status': 'pending'}).json()
    assert [(task['booking_id'], task['room_id']) for task in tasks] == [(5, 2)]
    task_url = f'/api/v1/housekeeping-tasks/{tasks[0]["id"]}'
    started = api.patch(task_url, json={'status': 'in_progress', 'staff_id': 2})
    finished = api.patch(task_url, json={'status': 'done', 'staff_id': 2})
    assert started.status_code == finished.status_code == 200
    assert finished.json()['status'] == 'done'


def test_checkout_queues_one_notification_and_blocks_check_in_before_worker_starts(
    *, api: httpx.Client, database: TestDatabase, worker: Worker
) -> None:
    database.execute('ALTER TABLE housekeeping_tasks ALTER COLUMN id RESTART WITH 42')
    move_booking(database=database, booking_id=2)
    room = f'{BOOKINGS_URL}/2/rooms/3'
    actor = {'staff_id': 1}
    assert api.post(f'{room}/check-in', json=actor).status_code == 200
    departure = api.post(f'{room}/check-out', json=actor)
    assert departure.status_code == 200
    assert api.post(f'{room}/check-out', json=actor).json() == departure.json()
    assert database.fetch(query="SELECT id FROM housekeeping_tasks WHERE status = 'pending'") == [{'id': 42}]
    (job,) = database.fetch(query='SELECT entrypoint, payload FROM pgqueuer')
    assert job['entrypoint'] == 'notify_cleaning_required'
    assert isinstance(job['payload'], bytes) and json.loads(job['payload']) == {'task_id': 42}

    next_stay = {**BOOKING_REQUEST, 'room_ids': [3], 'check_in': '2030-07-17', 'check_out': '2030-07-19'}
    booking_id = api.post(BOOKINGS_URL, json=next_stay).json()['booking_id']
    booking = f'{BOOKINGS_URL}/{booking_id}'
    assert api.patch(f'{booking}/decision', json={**actor, 'decision': 'confirmed'}).status_code == 200
    move_booking(database=database, booking_id=2, starts_in_days=-2)
    move_booking(database=database, booking_id=booking_id)
    blocked = api.post(f'{booking}/rooms/3/check-in', json=actor)
    assert blocked.status_code == 409
    assert blocked.json()['code'] == 'cleaning_required'

    # A delayed job for the already completed demo task must be skipped.
    asyncio.run(publish_job(database=database, entrypoint='notify_cleaning_required', payload=b'{"task_id":1}'))
    received = asyncio.run(_receive_notifications(database=database, worker=worker, channel='cleaning_required'))
    assert received == ['42']
    assert database.fetch(query="SELECT id FROM housekeeping_tasks WHERE status = 'pending'") == [{'id': 42}]


def test_enqueue_failure_rolls_back_checkout(*, api: httpx.Client, database: TestDatabase) -> None:
    move_booking(database=database, booking_id=2)
    room = f'{BOOKINGS_URL}/2/rooms/3'
    assert api.post(f'{room}/check-in', json={'staff_id': 1}).status_code == 200
    _reject_enqueue(database)

    response = api.post(f'{room}/check-out', json={'staff_id': 1}, headers={'Connection': 'close'})

    assert response.status_code == 500
    assert database.fetch(query=QUEUED_JOBS_SQL) == []
    assert database.fetch(query="SELECT id FROM housekeeping_tasks WHERE status = 'pending'") == []
    details = api.get(f'{BOOKINGS_URL}/2').json()
    assert details['status'] == 'checked_in'
    assert details['rooms'][0]['checked_out_at'] is None


def test_worker_schedules_statistics_refresh(*, database: TestDatabase, worker: Worker) -> None:
    schedules_sql = "SELECT expression FROM pgqueuer_schedules WHERE entrypoint = 'refresh_hotel_daily_stats'"
    with worker:
        wait_until(
            ready=lambda: bool(database.fetch(query=schedules_sql)),
            description='the worker to register the statistics refresh',
            timeout=20,
        )

    assert database.fetch(query=schedules_sql) == [{'expression': '*/5 * * * *'}]


def _fail_notifications(*, database: TestDatabase, attempts: int) -> None:
    database.execute(f"""
        CREATE SEQUENCE notification_attempt;
        GRANT USAGE ON SEQUENCE notification_attempt TO hotel_app;
        CREATE FUNCTION public.pg_notify(target text, message text) RETURNS void LANGUAGE plpgsql AS $$
        BEGIN
            IF target = 'booking_reserved' THEN
                IF nextval('notification_attempt') <= {attempts} THEN
                    RAISE EXCEPTION 'intentional notification failure';
                END IF;
            END IF;
            PERFORM pg_catalog.pg_notify(target, message);
        END;
        $$;
        DO $$ BEGIN
            EXECUTE format('ALTER DATABASE %I SET search_path = public, pg_catalog', current_database());
        END $$;
    """)


async def _receive_notifications(*, database: TestDatabase, worker: Worker, channel: str) -> list[str]:
    connection = await asyncpg.connect(database.dsn)
    received: list[str] = []

    def on_notification(connection: asyncpg.Connection, pid: int, channel: str, payload: str) -> None:
        received.append(payload)

    try:
        await connection.add_listener(channel, on_notification)
        with worker:
            await asyncio.to_thread(_wait_for_empty_queue, database)
        await connection.execute('SELECT 1')
        return received
    finally:
        await connection.close()


def _submit_booking(api: httpx.Client) -> None:
    response = api.post(BOOKINGS_URL, json=BOOKING_REQUEST)
    assert response.status_code == 200
    assert response.json() == {'status': 'ok', 'booking_id': 5, 'total_amount': '8400.00'}


def _wait_for_empty_queue(database: TestDatabase) -> None:
    wait_until(
        ready=lambda: database.fetch(query='SELECT id FROM pgqueuer LIMIT 1') == [],
        description='PgQueuer to finish all jobs',
        timeout=20,
    )
