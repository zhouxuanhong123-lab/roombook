"""Shared validation and the interval rule for one campus timetable."""
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Room = Literal["A101", "A102", "B201"]


def overlaps(start: int, end: int, other_start: int, other_end: int) -> bool:
    """Compare half-open minute intervals on the same day and in the same room."""
    if not (0 <= start < end <= 1440 and 0 <= other_start < other_end <= 1440):
        raise ValueError("Enter a valid time interval within one day.")
    return start < other_end and other_start < end


class BookingInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    room: Room
    day: date
    title: str = Field(min_length=1, max_length=80)
    start: int = Field(strict=True, ge=0, lt=1440)
    end: int = Field(strict=True, gt=0, le=1440)

    @model_validator(mode="after")
    def check_order(self):
        if self.start >= self.end:
            raise ValueError("End time must be later than start time.")
        return self


class BookingView(BookingInput):
    model_config = ConfigDict(from_attributes=True)
    id: UUID

