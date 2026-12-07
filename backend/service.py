from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import Booking, lock_writes
from .domain import BookingInput, overlaps


class Conflict(Exception):
    pass


class Paused(Exception):
    pass


class BookingService:
    def __init__(self, db: Session):
        self.db = db

    def reserve(self, data: BookingInput) -> Booking:
        with self.db.begin():
            if lock_writes(self.db).owner:
                raise Paused
            existing = self.db.scalars(select(Booking).where(
                Booking.room == data.room, Booking.day == data.day
            ))
            if any(overlaps(data.start, data.end, row.start, row.end) for row in existing):
                raise Conflict
            row = Booking(**data.model_dump())
            self.db.add(row)
            self.db.flush()
        return row

