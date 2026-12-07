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

    app = FastAPI(title="RoomBook · 教室预约", lifespan=lifespan)

    def session(request: Request):
        with Session(request.app.state.engine, expire_on_commit=False) as db:
            yield db

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request, exc):
        log.error("database operation failed: %s", type(exc).__name__)
        return JSONResponse({"detail": "数据库暂时不可用，请稍后重试"}, status_code=503)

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
            raise HTTPException(404, "找不到这条预约")
        return row

    @app.post("/bookings", response_model=BookingView, status_code=201)
    def reserve(data: BookingInput, db=Depends(session)):
        try:
            row = BookingService(db).reserve(data)
        except Conflict:
            raise HTTPException(409, "该教室在此时段已有预约")
        except Paused:
            raise HTTPException(503, "数据库维护中，暂停新增预约")
        log.info("booking created: %s", row.id)
        return row

    return app


app = create_app()

