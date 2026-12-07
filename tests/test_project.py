import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.database import Booking, connect, initialize
from backend.domain import BookingInput, overlaps
from backend.main import create_app
from backend.service import BookingService, Conflict
from maintenance.backup import backup, freeze, probe, read_backup, release, remove_probe, restore, rows
from maintenance.provider import Cloud, Stop, reconcile

SAMPLE = dict(room="A101", day="2026-10-12", title="Programming Seminar", start=540, end=600)


@pytest.mark.parametrize(("start", "end", "expected"), [
    (540, 600, True), (570, 630, True), (480, 540, False), (600, 660, False),
    (500, 700, True), (545, 550, True),
])
def test_overlap(start, end, expected):
    assert overlaps(start, end, 540, 600) is expected


@pytest.mark.parametrize("bounds", [(600, 600), (600, 500), (-1, 200), (0, 1441)])
def test_bad_intervals(bounds):
    with pytest.raises(ValueError):
        overlaps(*bounds, 540, 600)


def test_api_database_path(tmp_path):
    app = create_app(f"sqlite:///{tmp_path}/api.db")
    with TestClient(app) as client:
        reply = client.post("/bookings", json=SAMPLE)
        assert reply.status_code == 201
        created = reply.json()
        assert {k: created[k] for k in SAMPLE} == SAMPLE
        with Session(app.state.engine) as db:
            assert db.get(Booking, UUID(created["id"])).day == date(2026, 10, 12)
        assert client.get("/bookings/" + created["id"]).json() == created
        assert client.post("/bookings", json=SAMPLE).status_code == 409
        assert client.post("/bookings", json={**SAMPLE, "start": 600, "end": 660}).status_code == 201
        assert client.post("/bookings", json={**SAMPLE, "room": "A102"}).status_code == 201
        assert client.get("/bookings", params={"room": "B201"}).json() == []
        assert client.post("/bookings", json={**SAMPLE, "end": 500}).status_code == 422
        assert client.get(f"/bookings/{uuid4()}").status_code == 404
        freeze(app.state.engine, "run")
        assert client.post("/bookings", json=SAMPLE).status_code == 503


def test_concurrent_reservations(tmp_path):
    engine = connect(f"sqlite:///{tmp_path}/race.db")
    initialize(engine)

    def attempt(_):
        with Session(engine) as db:
            try:
                BookingService(db).reserve(BookingInput(**SAMPLE))
                return "created"
            except Conflict:
                return "conflict"

    try:
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(attempt, range(2))) == ["conflict", "created"]
    finally:
        engine.dispose()


def test_restore_and_replay(tmp_path):
    source = connect(f"sqlite:///{tmp_path}/source.db")
    target = connect(f"sqlite:///{tmp_path}/target.db")
    try:
        initialize(source)
        with Session(source) as db:
            BookingService(db).reserve(BookingInput(**SAMPLE))
        path = tmp_path / "copy.json"
        freeze(source, "run")
        backup(source, path, "src", "run")
        body = read_backup(path, "src", "run")
        assert body["rule"] == {"2026-10-12/A101": True}
        restore(target, body)
        restore(target, body)
        marker = uuid4()
        probe(target, "run", marker)
        with Session(target) as db:
            assert db.get(Booking, marker).title == "maintenance-run"
        remove_probe(target, "run", marker)
        with Session(target) as db:
            assert rows(db) == body["rows"]
        release(target, "run")
        with Session(target) as db:
            BookingService(db).reserve(BookingInput(**{**SAMPLE, "room": "A102"}))
    finally:
        source.dispose()
        target.dispose()


def test_missing_or_damaged_backup(tmp_path):
    path = tmp_path / "backup.json"
    with pytest.raises(FileNotFoundError):
        read_backup(path, "src", "run")
    path.write_text(json.dumps({"body": {"rows": []}, "sha256": "bad"}))
    with pytest.raises(ValueError):
        read_backup(path, "src", "run")


@pytest.mark.parametrize(("statuses", "method", "ok"), [
    ([503, 200], "GET", True), ([429, 429, 429], "GET", False),
    ([503], "POST", False), ([403], "GET", False),
])
def test_provider_failures(statuses, method, ok, monkeypatch):
    remaining = list(statuses)

    async def no_wait(_):
        return None

    monkeypatch.setattr(asyncio, "sleep", no_wait)

    def respond(request):
        return httpx.Response(remaining.pop(0), json={"result": "ok"})

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await Cloud(client).call(method, "https://provider.test/resource")

    if ok:
        assert asyncio.run(exercise()) == {"result": "ok"}
    else:
        with pytest.raises(Stop):
            asyncio.run(exercise())
    assert remaining == []


@pytest.mark.parametrize("ids", [[], ["one"], ["one", "two"]])
def test_interrupted_creation(ids):
    projects = [{"id": item, "name": "roombook-run"} for item in ids]
    if len(ids) == 1:
        assert reconcile(projects, "roombook-run") == "one"
    else:
        with pytest.raises(Stop):
            reconcile(projects, "roombook-run")

