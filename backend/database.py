import os
from datetime import date
from uuid import UUID, uuid4

from dotenv import load_dotenv
from sqlalchemy import String, create_engine, select, update
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

load_dotenv()


class Base(DeclarativeBase):
    pass


class Booking(Base):
    __tablename__ = "bookings"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    room: Mapped[str] = mapped_column(String(8))
    day: Mapped[date]
    start: Mapped[int]
    end: Mapped[int]
    title: Mapped[str] = mapped_column(String(80))


class Gate(Base):
    __tablename__ = "write_gate"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(default="")


def connect(url: str):
    url = make_url(url)
    if url.drivername in {"postgres", "postgresql", "postgresql+psycopg"}:
        url = url.set(drivername="postgresql+psycopg")
        options = {"connect_timeout": 10, "options": "-c statement_timeout=30000"}
    else:
        options = {"check_same_thread": False, "timeout": 10}
    return create_engine(url, connect_args=options, pool_pre_ping=True, hide_parameters=True)


def initialize(engine):
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        if db.get(Gate, 1) is None:
            db.add(Gate(id=1, owner=""))


def lock_writes(db: Session) -> Gate:
    """An UPDATE takes the transaction's write lock before reading any bookings."""
    changed = db.execute(update(Gate).where(Gate.id == 1).values(owner=Gate.owner))
    if changed.rowcount != 1:
        raise RuntimeError("Write gate missing")
    return db.get(Gate, 1, populate_existing=True)


def records(db: Session):
    return db.scalars(select(Booking).order_by(Booking.id)).all()


def default_url():
    if os.getenv("RENDER") and not os.getenv("DATABASE_URL"):
        raise RuntimeError("Set DATABASE_URL before starting Render")
    return os.getenv("DATABASE_URL", "sqlite:///./roombook.db")

