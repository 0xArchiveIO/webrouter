"""Measure reserve-and-settle pairs on one shared window: throughput and SQL latency.

    uv run python -m tests.gateway.accounting.bench

Runs SQLite (WAL, threads in one process), then PostgreSQL when
``WEBROUTER_TEST_POSTGRES_URL`` or ``WEBROUTER_TEST_POSTGRES=docker`` provides
one, at 1, 4 and 16 concurrent connections. Each pair is one reserve and one
settle, including the event and outbox writes, with no provider time between.
A measurement, not a test: nothing here asserts a number.
"""

from __future__ import annotations

import statistics
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from tests.gateway.accounting import postgres
from tests.gateway.accounting.admission import Outcome, reserve
from tests.gateway.accounting.concurrency import contend
from tests.gateway.accounting.db import Db, connect_postgres, connect_sqlite
from tests.gateway.accounting.schema import create_schema, ensure_window
from tests.gateway.accounting.settlement import settle

PAIRS_PER_WORKER = 300


def _run(connect: Callable[[], Db], workers: int) -> str:
    setup = connect()
    window = ensure_window(setup, f"shared-{uuid.uuid4().hex[:8]}", "day", 10**15)

    def worker(db: Db, index: int) -> list[float]:
        timings = []
        for pair in range(PAIRS_PER_WORKER):
            started = time.perf_counter()
            assert reserve(db, f"{window}-{index}-{pair}", [window], 100, lease_until=10**12) is Outcome.ADMITTED
            settle(db, f"{window}-{index}-{pair}", 90)
            timings.append((time.perf_counter() - started) * 1000)
        return timings

    started = time.perf_counter()
    per_worker = contend(connect, workers, worker)
    elapsed = time.perf_counter() - started
    timings = sorted(t for worker_timings in per_worker for t in worker_timings)
    cuts = statistics.quantiles(timings, n=100)
    rate = len(timings) / elapsed
    spread = f"p50 {cuts[49]:6.2f} ms  p95 {cuts[94]:6.2f} ms  p99 {cuts[98]:6.2f} ms"
    return f"{workers:>3} conn  {rate:8.0f} pairs/s  {spread}"


def _sqlite() -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "bench.sqlite3")
        create_schema(connect_sqlite(path))
        for workers in (1, 4, 16):
            print("sqlite    ", _run(lambda: connect_sqlite(path), workers))


def _postgres(url: str) -> None:
    schema = f"bench_{uuid.uuid4().hex[:8]}"
    admin = connect_postgres(url, "public")
    admin.execute(f'CREATE SCHEMA "{schema}"')
    admin.commit()
    try:
        create_schema(connect_postgres(url, schema))
        for workers in (1, 4, 16):
            print("postgres  ", _run(lambda: connect_postgres(url, schema), workers))
    finally:
        admin.execute(f'DROP SCHEMA "{schema}" CASCADE')
        admin.commit()


def main() -> None:
    _sqlite()
    try:
        with postgres.server() as url:
            _postgres(url)
    except postgres.Unavailable as reason:
        print(f"postgres   skipped: {reason}")


if __name__ == "__main__":
    main()
