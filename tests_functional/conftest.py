import os
import socket
import subprocess
import sys
from collections.abc import Iterator
from contextlib import AbstractContextManager
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import pytest

from tests_functional.support import TestDatabase, application_process, wait_until

SQL_DIR: Path = Path(__file__).resolve().parents[1] / 'sql'


@pytest.fixture
def database() -> Iterator[TestDatabase]:
    admin_url = os.environ.get('TEST_DATABASE_URL')
    if not admin_url:
        raise pytest.UsageError('Set TEST_DATABASE_URL to a PostgreSQL URI for a role with CREATEDB')
    database_name = f'hotel_booking_test_{uuid4().hex}'
    admin = TestDatabase(dsn=admin_url)
    admin.execute(f'CREATE DATABASE {database_name}')
    test_db = TestDatabase(dsn=urlsplit(admin_url)._replace(path=f'/{database_name}').geturl())
    try:
        _prepare_database(test_db)
        yield test_db
    finally:
        admin.execute(f'DROP DATABASE {database_name} WITH (FORCE)')


def _prepare_database(database: TestDatabase) -> None:
    database.execute((SQL_DIR / 'schema.sql').read_text(encoding='utf-8'))
    database.execute((SQL_DIR / 'demo_data.sql').read_text(encoding='utf-8'))
    subprocess.run(
        [str(Path(sys.executable).with_name('hotel-booking-init-queue'))],
        env={**os.environ, 'DATABASE_URL': database.dsn},
        check=True,
        timeout=15,
    )
    subprocess.run(
        [str(Path(sys.executable).with_name('hotel-booking-migrate'))],
        env={**os.environ, 'DATABASE_URL': database.dsn},
        check=True,
        timeout=30,
    )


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
