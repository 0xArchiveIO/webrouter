"""Run every accounting test once on SQLite (WAL) and once on PostgreSQL.

Each test gets an empty ledger: a fresh SQLite file, or its own PostgreSQL
schema dropped afterwards. ``store.connect()`` opens another connection to the
same ledger, one per concurrent worker.
"""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from tests.gateway.accounting import postgres
from tests.gateway.accounting.db import Db, connect_postgres, connect_sqlite
from tests.gateway.accounting.schema import create_schema


def _dead_connection_errors() -> tuple[type[Exception], ...]:
    """What closing a connection a crash test already killed raises; anything else still fails."""
    import pg8000.dbapi

    return (pg8000.dbapi.InterfaceError,)


class Store:
    """One empty ledger and the connections opened to it."""

    def __init__(self, dialect: str, opener: Callable[[], Db]) -> None:
        self.dialect = dialect
        self._opener = opener
        self._opened: list[Db] = []
        self.db = self.connect()

    def connect(self) -> Db:
        db = self._opener()
        self._opened.append(db)
        return db

    def close(self) -> None:
        for db in self._opened:
            with contextlib.suppress(_dead_connection_errors()):
                db.close()


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    try:
        with postgres.server() as url:
            yield url
    except postgres.Unavailable as reason:
        pytest.skip(f"PostgreSQL accounting tests skipped: {reason}")


def _sqlite_store(tmp_path: Path) -> Iterator[Store]:
    path = str(tmp_path / "ledger.sqlite3")
    store = Store("sqlite", lambda: connect_sqlite(path))
    create_schema(store.db)
    yield store
    store.close()


def _postgres_store(url: str) -> Iterator[Store]:
    schema = f"accounting_{uuid.uuid4().hex[:12]}"
    admin = connect_postgres(url, "public")
    admin.execute(f'CREATE SCHEMA "{schema}"')
    admin.commit()
    store = Store("postgres", lambda: connect_postgres(url, schema))
    create_schema(store.db)
    yield store
    store.close()
    admin.execute(f'DROP SCHEMA "{schema}" CASCADE')
    admin.commit()
    admin.close()


@pytest.fixture(params=["sqlite", "postgres"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Store]:
    if request.param == "sqlite":
        yield from _sqlite_store(tmp_path)
    else:
        yield from _postgres_store(request.getfixturevalue("postgres_url"))
