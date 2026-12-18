"""One small connection wrapper over SQLite (WAL) and PostgreSQL (pg8000).

The ledger writes its SQL once with ``?`` placeholders; this wrapper turns them
into pg8000's ``%s`` and hides the two transaction styles. SQLite takes the
database write lock up front with ``BEGIN IMMEDIATE``; PostgreSQL opens a
transaction on the first statement and the ledger locks the rows it needs with
``SELECT ... FOR UPDATE`` in a stable order.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any, Literal
from urllib.parse import unquote, urlsplit

Dialect = Literal["sqlite", "postgres"]


class Db:
    """A single connection, used by one thread at a time."""

    def __init__(self, conn: Any, dialect: Dialect) -> None:
        self.conn = conn
        self.dialect: Dialect = dialect
        self._in_tx = False

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Any:
        if self.dialect == "postgres":
            sql = sql.replace("?", "%s")
        cursor = self.conn.cursor()
        cursor.execute(sql, tuple(params))
        return cursor

    def rows(self, sql: str, params: Sequence[Any] = ()) -> list[tuple[Any, ...]]:
        """Run a read; outside a transaction it ends the implicit one PostgreSQL opened."""
        found = [tuple(row) for row in self.execute(sql, params).fetchall()]
        if self.dialect == "postgres" and not self._in_tx:
            self.conn.commit()
        return found

    @contextmanager
    def transaction(self) -> Iterator[Db]:
        """Commit on success; roll back every change on any exception."""
        if self.dialect == "sqlite":
            self.execute("BEGIN IMMEDIATE")
        self._in_tx = True
        try:
            yield self
        except BaseException:
            self._in_tx = False
            self.rollback()
            raise
        self._in_tx = False
        self.commit()

    def for_update(self) -> str:
        """The row-lock clause; SQLite already holds the whole-database write lock."""
        return " FOR UPDATE" if self.dialect == "postgres" else ""

    def commit(self) -> None:
        if self.dialect == "sqlite":
            if self.conn.in_transaction:
                self.execute("COMMIT")
        else:
            self.conn.commit()

    def rollback(self) -> None:
        if self.dialect == "sqlite":
            if self.conn.in_transaction:
                self.execute("ROLLBACK")
        else:
            self.conn.rollback()

    def close(self) -> None:
        self.conn.close()


def connect_sqlite(path: str) -> Db:
    """Open a WAL-mode SQLite connection; autocommit, so transactions are explicit."""
    conn = sqlite3.connect(path, isolation_level=None, timeout=60, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")
    conn.execute("PRAGMA foreign_keys=ON")
    return Db(conn, "sqlite")


def connect_postgres(url: str, schema: str) -> Db:
    """Open a pg8000 connection whose ``search_path`` is the test's own schema."""
    import pg8000.dbapi

    parts = urlsplit(url)
    conn = pg8000.dbapi.connect(
        user=unquote(parts.username or "postgres"),
        password=unquote(parts.password) if parts.password else None,
        host=parts.hostname or "localhost",
        port=parts.port or 5432,
        database=parts.path.lstrip("/") or "postgres",
    )
    db = Db(conn, "postgres")
    db.execute(f'SET search_path TO "{schema}"')
    conn.commit()
    return db
