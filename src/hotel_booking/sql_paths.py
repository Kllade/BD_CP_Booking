import os
from pathlib import Path

SQL_DIR_ENV: str = 'HOTEL_BOOKING_SQL_DIR'


def sql_dir() -> Path:
    """Locate the repository ``sql`` directory.

    The application image copies ``sql`` next to the working directory, while a
    source checkout keeps it at the repository root. ``HOTEL_BOOKING_SQL_DIR``
    overrides both.
    """
    override = os.environ.get(SQL_DIR_ENV)
    if override:
        return Path(override)
    for candidate in (Path.cwd(), *Path.cwd().parents):
        directory = candidate / 'sql'
        if (directory / 'schema.sql').is_file():
            return directory
    raise RuntimeError(f'Cannot find the sql directory; set {SQL_DIR_ENV}')
