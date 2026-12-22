from pathlib import Path

import asyncpg
import pytest

from tests_functional.support import TestDatabase, run_command

GENERATE_DATA_SQL: Path = Path(__file__).resolve().parents[1] / 'sql' / 'generate_data.sql'


def test_generated_data_is_consistent(empty_database: TestDatabase) -> None:
    run_command(database=empty_database, command='hotel-booking-migrate')

    empty_database.execute(GENERATE_DATA_SQL.read_text(encoding='utf-8'))

    counts = empty_database.fetch(
        query="""
        SELECT (SELECT count(*) FROM bookings) AS bookings,
               (SELECT count(*) FROM booking_status_history) AS history,
               (SELECT count(*) FROM payments) AS payments,
               (SELECT count(*) FROM refunds) AS refunds,
               (SELECT count(*) FROM hotel_daily_stats) AS daily_stats,
               (SELECT count(DISTINCT status) FROM bookings) AS statuses
        """
    )[0]
    assert counts['bookings'] == 3125
    assert counts['history'] > counts['bookings']
    assert counts['payments'] > 0 and counts['refunds'] > 0 and counts['daily_stats'] > 0
    assert counts['statuses'] == 5
    assert empty_database.fetch(
        query="""
        SELECT
            (SELECT count(*) FROM bookings AS booking
             WHERE booking.status <> (
                 SELECT history.new_status FROM booking_status_history AS history
                 WHERE history.booking_id = booking.id
                 ORDER BY history.changed_at DESC, history.id DESC
                 LIMIT 1
             )) AS status_mismatches,
            (SELECT count(*) FROM booking_summary AS booking
             JOIN payments AS payment ON payment.booking_id = booking.id
             WHERE booking.status <> 'cancelled' AND payment.amount <> booking.total_amount) AS payment_mismatches,
            (SELECT count(*) FROM refunds AS refund
             JOIN payments AS payment ON payment.id = refund.payment_id
             WHERE refund.amount <> payment.amount) AS refund_mismatches,
            (SELECT count(*) FROM pg_trigger
             WHERE NOT tgisinternal AND tgenabled <> 'O') AS disabled_triggers
        """
    ) == [{'status_mismatches': 0, 'payment_mismatches': 0, 'refund_mismatches': 0, 'disabled_triggers': 0}]


def test_generator_preserves_existing_bookings(database: TestDatabase) -> None:
    with pytest.raises(asyncpg.RaiseError, match='пустая база'):
        database.execute(GENERATE_DATA_SQL.read_text(encoding='utf-8'))

    assert database.fetch(query='SELECT count(*) AS n FROM bookings') == [{'n': 4}]
