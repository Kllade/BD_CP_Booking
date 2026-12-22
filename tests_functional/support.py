import asyncio
import os
import secrets
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import ClassVar
from urllib.parse import urlsplit

import asyncpg
from pgqueuer import AsyncpgDriver, Queries

APP_DB_PASSWORD: str = secrets.token_hex(24)


@dataclass(frozen=True, slots=True)
class TestDatabase:
    """Isolated PostgreSQL instance database used by one test."""

    __test__: ClassVar[bool] = False

    dsn: str
    """Connection URI of the database owner."""

    @property
    def app_dsn(self) -> str:
        """Connection URI of the application role, which the API and the worker use."""
        url = urlsplit(self.dsn)
        host = url.netloc.rpartition('@')[2]
        return url._replace(netloc=f'hotel_app:{APP_DB_PASSWORD}@{host}').geturl()

    def execute(self, query: str) -> None:
        asyncio.run(self._execute(query))

    def fetch(self, query: str) -> list[dict[str, object]]:
        return asyncio.run(self._fetch(query))

    async def _execute(self, query: str) -> None:
        connection = await asyncpg.connect(self.dsn)
        try:
            await connection.execute(query)
        finally:
            await connection.close()

    async def _fetch(self, query: str) -> list[dict[str, object]]:
        connection = await asyncpg.connect(self.dsn)
        try:
            return [dict(row) for row in await connection.fetch(query)]
        finally:
            await connection.close()


def move_booking(*, database: TestDatabase, booking_id: int, starts_in_days: int = 0) -> None:
    """Move a two-night demo booking close to today: guests can check in only during the booked dates."""
    check_in = date.today() + timedelta(days=starts_in_days)
    database.execute(
        f"UPDATE booking_rooms SET check_in = '{check_in}', check_out = '{check_in + timedelta(days=2)}' "
        f'WHERE booking_id = {booking_id}'
    )


async def publish_job(*, database: TestDatabase, entrypoint: str, payload: bytes) -> None:
    connection = await asyncpg.connect(database.dsn)
    try:
        await Queries(AsyncpgDriver(connection)).enqueue(entrypoint, payload)
    finally:
        await connection.close()


@contextmanager
def application_process(
    *,
    arguments: list[str],
    database: TestDatabase,
    log_path: Path,
    pass_fds: tuple[int, ...] = (),
) -> Iterator[subprocess.Popen[bytes]]:
    environment = {**os.environ, 'DATABASE_URL': database.app_dsn}
    with log_path.open('wb') as log:
        process = subprocess.Popen(
            [sys.executable, *arguments],
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            pass_fds=pass_fds,
        )
        try:
            yield process
        finally:
            _stop_process(process)


def _stop_process(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def wait_until(*, ready: Callable[[], bool], description: str, timeout: float = 15) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if ready():
            return
        time.sleep(0.1)
    raise TimeoutError(f'Timed out waiting for {description}')
