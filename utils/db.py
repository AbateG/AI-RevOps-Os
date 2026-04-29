"""
Database connection helpers for AI-RevOps-OS.

Design:
    * One connection per thread (Streamlit reruns are single-threaded per request,
      but Streamlit's internal worker pool may create multiple). Threads get
      their own connection from `threading.local`, eliminating the need for
      `check_same_thread=False` (which is dangerous if connections are shared).
    * WAL journaling + 5-second busy timeout for concurrent reads while writers
      are active (e.g., the data generator).
    * `query_df` returns an empty DataFrame on error rather than crashing the UI.
    * `execute` and `executemany` use explicit transactions and roll back on error.
"""
from __future__ import annotations

import atexit
import logging
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

import pandas as pd

from config.settings import DB_BUSY_TIMEOUT, DB_PATH

log = logging.getLogger(__name__)

ParamsLike = Sequence[Any] | dict[str, Any] | None

_local = threading.local()
_all_connections: list[sqlite3.Connection] = []
_lock = threading.Lock()


# ─────────────────────────────────────────────────────────────
# CONNECTION MANAGEMENT
# ─────────────────────────────────────────────────────────────
def _open_connection() -> sqlite3.Connection:
    """
    Open a new SQLite connection with sane defaults and retry logic.

    Implements exponential backoff retry (1s, 2s, 4s) for transient
    database locks that may occur during concurrent access or WAL checkpoints.
    """
    db_path = Path(DB_PATH)
    if not db_path.exists():
        log.warning("Database file does not exist yet: %s", db_path)

    max_retries = 3
    last_error: Exception | None = None

    for attempt in range(1, max_retries + 1):
        try:
            conn = sqlite3.connect(
                str(db_path),
                timeout=15.0,                # Longer timeout for WAL
                isolation_level="DEFERRED",  # explicit transactions
            )
            conn.row_factory = sqlite3.Row
            # Pragmas — applied per-connection.
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute(f"PRAGMA busy_timeout = {int(DB_BUSY_TIMEOUT)};")
            conn.execute("PRAGMA synchronous = NORMAL;")  # safe with WAL

            log.debug("Database connection established on attempt %d", attempt)
            return conn

        except sqlite3.OperationalError as e:
            last_error = e
            if attempt < max_retries:
                delay = 2 ** (attempt - 1)  # 1s, 2s, 4s
                log.warning(
                    "DB connection failed (attempt %d/%d), retrying in %ds: %s",
                    attempt, max_retries, delay, e
                )
                time.sleep(delay)
            else:
                log.error(
                    "DB connection failed after %d attempts: %s",
                    max_retries, e
                )

    if last_error:
        raise last_error
    raise RuntimeError("Unexpected: connection failed with no error recorded")


def get_connection() -> sqlite3.Connection:
    """Return a thread-local, lazily-initialized SQLite connection."""
    conn: sqlite3.Connection | None = getattr(_local, "conn", None)
    if conn is None:
        conn = _open_connection()
        _local.conn = conn
        with _lock:
            _all_connections.append(conn)
    return conn


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """
    Context-managed transaction. Commits on success, rolls back on error.

    Example:
        with transaction() as conn:
            conn.execute("UPDATE … ;")
            conn.execute("INSERT … ;")
    """
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _close_all() -> None:
    """Close every cached connection. Registered via `atexit`."""
    with _lock:
        for c in _all_connections:
            try:
                c.close()
            except Exception:  # pragma: no cover
                pass
        _all_connections.clear()


atexit.register(_close_all)


# ─────────────────────────────────────────────────────────────
# QUERY HELPERS
# ─────────────────────────────────────────────────────────────
def query_df(sql: str, params: ParamsLike = None) -> pd.DataFrame:
    """
    Execute a SELECT and return a DataFrame.

    Returns an *empty* DataFrame on error (logged) so callers can
    `if df.empty:` without ever raising into the UI.
    """
    start_time = time.time()
    try:
        conn = get_connection()
        df = pd.read_sql_query(sql, conn, params=params)
        duration = time.time() - start_time
        log.debug("query_df executed in %.3fs: %s", duration, sql[:100])
        return df
    except (sqlite3.Error, pd.errors.DatabaseError):
        duration = time.time() - start_time
        log.warning("query_df failed in %.3fs: %s | params=%r", duration, sql[:160], params)
        return pd.DataFrame()


def fetch_one(sql: str, params: ParamsLike = None) -> dict[str, Any] | None:
    """Convenience: fetch a single row as a dict, or None."""
    start_time = time.time()
    try:
        conn = get_connection()
        cursor = conn.execute(sql, params or ())
        row = cursor.fetchone()
        duration = time.time() - start_time
        log.debug("fetch_one executed in %.3fs: %s", duration, sql[:100])
        return dict(row) if row else None
    except sqlite3.Error:
        duration = time.time() - start_time
        log.warning("fetch_one failed in %.3fs: %s | params=%r", duration, sql[:160], params)
        return None


def execute(sql: str, params: ParamsLike = None) -> int:
    """
    Run a single write (INSERT/UPDATE/DELETE/DDL) inside a transaction.
    Returns the cursor `rowcount` (number of rows affected).
    """
    start_time = time.time()
    try:
        with transaction() as conn:
            cur = conn.execute(sql, params or ())
            duration = time.time() - start_time
            log.debug("execute completed in %.3fs: %s", duration, sql[:100])
            return cur.rowcount
    except sqlite3.Error:
        duration = time.time() - start_time
        log.exception("execute failed in %.3fs: %s | params=%r", duration, sql[:160], params)
        raise


def executemany(sql: str, seq_of_params: Iterable[Sequence[Any]]) -> int:
    """Run a bulk write inside a single transaction."""
    start_time = time.time()
    try:
        with transaction() as conn:
            cur = conn.executemany(sql, seq_of_params)
            duration = time.time() - start_time
            log.debug("executemany completed in %.3fs: %s", duration, sql[:100])
            return cur.rowcount
    except sqlite3.Error:
        duration = time.time() - start_time
        log.exception("executemany failed in %.3fs: %s", duration, sql[:160])
        raise


def db_exists() -> bool:
    return Path(DB_PATH).exists()


def db_size_mb() -> float:
    p = Path(DB_PATH)
    return p.stat().st_size / (1024 * 1024) if p.exists() else 0.0


def db_is_valid() -> bool:
    """
    Verify that the database file exists, is readable, and contains expected tables.

    Returns False if:
      - File doesn't exist
      - File is empty or too small
      - Cannot connect to database
      - No tables are present in schema
      - Cannot read table metadata

    This is used at startup to detect corrupted/incomplete databases and
    trigger regeneration.
    """
    db_path = Path(DB_PATH)

    # Check file existence and minimum size (SQLite header is 100 bytes)
    if not db_path.exists() or db_path.stat().st_size < 100:
        return False

    try:
        conn = sqlite3.connect(
            str(db_path),
            timeout=5.0,
            isolation_level="DEFERRED",
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA integrity_check;")

        # Count tables in schema
        cursor = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table'"
        )
        table_count = cursor.fetchone()[0]
        conn.close()

        is_valid = table_count > 0
        if not is_valid:
            log.warning("Database has no tables (corrupted or empty)")
        return is_valid

    except (sqlite3.Error, OSError) as e:
        log.warning("Database integrity check failed: %s", e)
        return False


__all__ = [
    "ParamsLike", "get_connection", "transaction",
    "query_df", "fetch_one", "execute", "executemany",
    "db_exists", "db_is_valid", "db_size_mb",
]