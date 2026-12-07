import logging
from contextlib import asynccontextmanager
from datetime import date
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .database import Booking, connect, default_url, initialize
from .domain import BookingInput, BookingView, Room
from .service import BookingService, Conflict, Paused

log = logging.getLogger("uvicorn.error")


def create_app(url=None):
    @asynccontextmanager
    async def lifespan(app):
        engine = connect(url or default_url())
        try:
            initialize(engine)
            app.state.engine = engine
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="RoomBook · Classroom Booking", lifespan=lifespan)

    def session(request: Request):
        with Session(request.app.state.engine, expire_on_commit=False) as db:
            yield db

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request, exc):
        log.error("database operation failed: %s", type(exc).__name__)
        return JSONResponse({"detail": "The database is temporarily unavailable. Please try again later."}, status_code=503)

    @app.get("/bookings", response_model=list[BookingView])
    def listings(day: date | None = None, room: Room | None = None, db=Depends(session)):
        query = select(Booking)
        if day:
            query = query.where(Booking.day == day)
        if room:
            query = query.where(Booking.room == room)
        return db.scalars(query.order_by(Booking.day, Booking.start, Booking.id)).all()

    @app.get("/bookings/{booking_id}", response_model=BookingView)
    def detail(booking_id: UUID, db=Depends(session)):
        row = db.get(Booking, booking_id)
        if row is None:
            raise HTTPException(404, "Booking not found.")
        return row

    @app.post("/bookings", response_model=BookingView, status_code=201)
    def reserve(data: BookingInput, db=Depends(session)):
        try:
            row = BookingService(db).reserve(data)
        except Conflict:
            raise HTTPException(409, "This room is already booked for that time.")
        except Paused:
            raise HTTPException(503, "Bookings are paused for database maintenance.")
        log.info("booking created: %s", row.id)
        return row

    return app


app = create_app()

