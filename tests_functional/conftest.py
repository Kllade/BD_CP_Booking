import os
import socket
import subprocess
from collections.abc import Iterator
from contextlib import AbstractContextManager
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import pytest

from hotel_booking.queue import initialize
from tests_functional.support import APP_DB_PASSWORD, TestDatabase, application_process, wait_until

SQL_DIR: Path = Path(__file__).resolve().parents[1] / 'sql'


@pytest.fixture
def empty_database() -> Iterator[TestDatabase]:
    admin_url = os.environ.get('TEST_DATABASE_URL')
    if not admin_url:
        raise pytest.UsageError('Set TEST_DATABASE_URL to a PostgreSQL URI for a role with CREATEDB and CREATEROLE')
    database_name = f'hotel_booking_test_{uuid4().hex}'
    admin = TestDatabase(dsn=admin_url)
    admin.execute(f'CREATE DATABASE {database_name}')
    try:
        yield TestDatabase(dsn=urlsplit(admin_url)._replace(path=f'/{database_name}').geturl())
    finally:
        admin.execute(f'DROP DATABASE {database_name} WITH (FORCE)')


@pytest.fixture
def schema(empty_database: TestDatabase) -> TestDatabase:
    """Prepare an isolated test database from the same SQL files used in psql."""
    empty_database.execute((SQL_DIR / 'migrations' / '001_schema.sql').read_text(encoding='utf-8'))
    empty_database.execute((SQL_DIR / 'migrations' / '002_room_history.sql').read_text(encoding='utf-8'))
    return empty_database


@pytest.fixture
def database(schema: TestDatabase, monkeypatch: pytest.MonkeyPatch) -> TestDatabase:
    schema.execute(f"ALTER ROLE hotel_app LOGIN PASSWORD '{APP_DB_PASSWORD}'")
    schema.execute((SQL_DIR / 'demo_data.sql').read_text(encoding='utf-8'))
    monkeypatch.setenv('DATABASE_URL', schema.dsn)
    initialize()
    return schema


@pytest.fixture
def api(*, database: TestDatabase, tmp_path: Path) -> Iterator[httpx.Client]:
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        port = listener.getsockname()[1]
        log_path = tmp_path / 'api.log'
        with application_process(
            arguments=['-m', 'uvicorn', 'hotel_booking.web.app:app', '--fd', str(listener.fileno())],
            database=database,
            log_path=log_path,
            pass_fds=(listener.fileno(),),
        ) as process:
            listener.close()
            yield from _ready_client(port=port, process=process, log_path=log_path)


def _ready_client(*, port: int, process: subprocess.Popen[bytes], log_path: Path) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=f'http://127.0.0.1:{port}', timeout=2, trust_env=False) as client:
        wait_until(
            ready=lambda: _is_api_ready(client=client, process=process, log_path=log_path),
            description=f'API to start ({log_path})',
        )
        yield client


def _is_api_ready(*, client: httpx.Client, process: subprocess.Popen[bytes], log_path: Path) -> bool:
    if process.poll() is not None:
        raise RuntimeError(log_path.read_text(encoding='utf-8'))
    try:
        return client.get('/health').is_success
    except httpx.TransportError:
        return False


@pytest.fixture
def worker(*, database: TestDatabase, tmp_path: Path) -> AbstractContextManager[subprocess.Popen[bytes]]:
    return application_process(
        arguments=['-m', 'hotel_booking.worker'],
        database=database,
        log_path=tmp_path / 'worker.log',
    )
