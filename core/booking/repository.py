"""SQLite persistence for bookings.

The service layer depends on the ``BookingRepository`` protocol below, so a
different backend (Postgres, in-memory for tests) can be plugged in without
touching business logic.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncIterator, Protocol, cast

import aiosqlite

from core.booking.models import Booking, BookingStatus

SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    username TEXT,
    full_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    service_id TEXT NOT NULL,
    service_name TEXT NOT NULL,
    price TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_bookings_user
    ON bookings (user_id, starts_at);

CREATE INDEX IF NOT EXISTS idx_bookings_start
    ON bookings (starts_at);

-- Two active bookings with the same start time are impossible, even if two
-- updates race each other. Overlapping (but different) starts are checked by
-- ``BookingService``.
CREATE UNIQUE INDEX IF NOT EXISTS idx_bookings_active_start
    ON bookings (starts_at)
    WHERE status IN ('pending', 'confirmed');
"""


class BookingRepository(Protocol):
    async def init(self) -> None: ...

    async def create(
        self,
        *,
        user_id: int,
        username: str | None,
        full_name: str,
        phone: str,
        service_id: str,
        service_name: str,
        price: str,
        starts_at: datetime,
        duration_minutes: int,
        created_at: datetime,
        status: BookingStatus = "pending",
    ) -> Booking: ...

    async def get(self, booking_id: int) -> Booking | None: ...

    async def transition(
        self,
        booking_id: int,
        status: BookingStatus,
        allowed_from: tuple[BookingStatus, ...],
    ) -> Booking | None: ...

    async def list_active_between(
        self,
        start: datetime,
        end: datetime,
    ) -> list[Booking]: ...

    async def list_pending(self, limit: int = 20) -> list[Booking]: ...

    async def list_pending_older_than(self, cutoff: datetime) -> list[Booking]: ...

    async def list_active_upcoming(
        self,
        now: datetime,
        limit: int,
        offset: int = 0,
    ) -> list[Booking]: ...

    async def list_user_upcoming(
        self,
        user_id: int,
        now: datetime,
    ) -> list[Booking]: ...


def _to_db(value: datetime) -> str:
    """Serialize an aware datetime to sortable UTC ISO-8601."""
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def _row_to_booking(row: aiosqlite.Row) -> Booking:
    return Booking(
        id=row["id"],
        user_id=row["user_id"],
        username=row["username"],
        full_name=row["full_name"],
        phone=row["phone"],
        service_id=row["service_id"],
        service_name=row["service_name"],
        price=row["price"],
        starts_at=datetime.fromisoformat(row["starts_at"]),
        duration_minutes=row["duration_minutes"],
        status=cast(BookingStatus, row["status"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


class SQLiteBookingRepository:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    @asynccontextmanager
    async def _connect(self) -> AsyncIterator[aiosqlite.Connection]:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = await aiosqlite.connect(self._db_path)
        connection.row_factory = aiosqlite.Row
        try:
            yield connection
        finally:
            await connection.close()

    async def init(self) -> None:
        async with self._connect() as db:
            await db.executescript(SCHEMA)
            await db.commit()

    async def create(
        self,
        *,
        user_id: int,
        username: str | None,
        full_name: str,
        phone: str,
        service_id: str,
        service_name: str,
        price: str,
        starts_at: datetime,
        duration_minutes: int,
        created_at: datetime,
        status: BookingStatus = "pending",
    ) -> Booking:
        async with self._connect() as db:
            cursor = await db.execute(
                """
                INSERT INTO bookings (
                    user_id, username, full_name, phone, service_id,
                    service_name, price, starts_at, duration_minutes,
                    status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    username,
                    full_name,
                    phone,
                    service_id,
                    service_name,
                    price,
                    _to_db(starts_at),
                    duration_minutes,
                    status,
                    _to_db(created_at),
                ),
            )
            await db.commit()
            row = await self._fetch_one(db, cursor.lastrowid)
        if row is None:  # pragma: no cover - cannot happen after INSERT
            raise RuntimeError("booking was not stored")
        return _row_to_booking(row)

    async def get(self, booking_id: int) -> Booking | None:
        async with self._connect() as db:
            row = await self._fetch_one(db, booking_id)
        return _row_to_booking(row) if row else None

    async def transition(
        self,
        booking_id: int,
        status: BookingStatus,
        allowed_from: tuple[BookingStatus, ...],
    ) -> Booking | None:
        """Atomically change status only if the current one is allowed."""
        placeholders = ", ".join("?" for _ in allowed_from)
        async with self._connect() as db:
            cursor = await db.execute(
                f"""
                UPDATE bookings SET status = ?
                WHERE id = ? AND status IN ({placeholders})
                """,
                (status, booking_id, *allowed_from),
            )
            await db.commit()
            if cursor.rowcount == 0:
                return None
            row = await self._fetch_one(db, booking_id)
        return _row_to_booking(row) if row else None

    async def list_active_between(
        self,
        start: datetime,
        end: datetime,
    ) -> list[Booking]:
        async with self._connect() as db:
            cursor = await db.execute(
                """
                SELECT * FROM bookings
                WHERE status IN ('pending', 'confirmed')
                  AND starts_at >= ? AND starts_at < ?
                ORDER BY starts_at
                """,
                (_to_db(start), _to_db(end)),
            )
            rows = await cursor.fetchall()
        return [_row_to_booking(row) for row in rows]

    async def list_pending(self, limit: int = 20) -> list[Booking]:
        async with self._connect() as db:
            cursor = await db.execute(
                """
                SELECT * FROM bookings
                WHERE status = 'pending'
                ORDER BY starts_at
                LIMIT ?
                """,
                (limit,),
            )
            rows = await cursor.fetchall()
        return [_row_to_booking(row) for row in rows]

    async def list_pending_older_than(self, cutoff: datetime) -> list[Booking]:
        async with self._connect() as db:
            cursor = await db.execute(
                """
                SELECT * FROM bookings
                WHERE status = 'pending' AND created_at <= ?
                ORDER BY starts_at
                """,
                (_to_db(cutoff),),
            )
            rows = await cursor.fetchall()
        return [_row_to_booking(row) for row in rows]

    async def list_active_upcoming(
        self,
        now: datetime,
        limit: int,
        offset: int = 0,
    ) -> list[Booking]:
        async with self._connect() as db:
            cursor = await db.execute(
                """
                SELECT * FROM bookings
                WHERE status IN ('pending', 'confirmed')
                  AND starts_at >= ?
                ORDER BY starts_at
                LIMIT ? OFFSET ?
                """,
                (_to_db(now), limit, offset),
            )
            rows = await cursor.fetchall()
        return [_row_to_booking(row) for row in rows]

    async def list_user_upcoming(self, user_id: int, now: datetime) -> list[Booking]:
        async with self._connect() as db:
            cursor = await db.execute(
                """
                SELECT * FROM bookings
                WHERE user_id = ?
                  AND status IN ('pending', 'confirmed')
                  AND starts_at >= ?
                ORDER BY starts_at
                """,
                (user_id, _to_db(now)),
            )
            rows = await cursor.fetchall()
        return [_row_to_booking(row) for row in rows]

    @staticmethod
    async def _fetch_one(
        db: aiosqlite.Connection,
        booking_id: int,
    ) -> aiosqlite.Row | None:
        cursor = await db.execute(
            "SELECT * FROM bookings WHERE id = ?",
            (booking_id,),
        )
        return await cursor.fetchone()


__all__ = ["BookingRepository", "SQLiteBookingRepository"]
