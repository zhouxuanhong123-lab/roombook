"""Exercise the controller against simulated providers and two real local databases."""
import asyncio
from argparse import Namespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy.orm import Session

from backend.database import Booking, Gate, connect, initialize
from backend.domain import BookingInput, BookingView
from backend.service import BookingService
from maintenance import controller
from maintenance.backup import rows
from maintenance.provider import Stop


def test_resume_after_provider_created_project(tmp_path, monkeypatch):
    run = str(uuid4())
    args = Namespace(run=run, source="source", service="srv-demo", deploy_id=None)
    config = dict(NEON_ORG_ID="org", RENDER_OWNER_ID="workspace", NEON_REGION="test",
                  PG_VERSION="17", NEON_PROJECT_ID="source", NEON_PROJECT_LIMIT="2",
                  RENDER_SERVICE_ID="srv-demo")
    for key, value in config.items():
        monkeypatch.setenv(key, value)
    engines = {key: connect(f"sqlite:///{tmp_path}/{key}.db") for key in ("source", "target")}

    def uri(key):
        return f"postgresql://demo@{key}/neondb"

    monkeypatch.setattr(controller, "connect", lambda url: engines[controller.make_url(url).host])
    initialize(engines["source"])
    with Session(engines["source"]) as db:
        BookingService(db).reserve(BookingInput(room="B201", day="2026-10-12", title="Maintenance trial",
                                                start=540, end=600))

    class Providers:
        calls = 0
        active = "source"

        async def inspect(self, source):
            return {"org_id": "org", "pg_version": 17}

        async def projects(self, org):
            if self.calls:
                return [{"name": "roombook-" + run, "id": "target"}]
            return []

        async def uri(self, key):
            return uri(key)

        async def neon(self, method, path, **kwargs):
            if path == "/organizations/org":
                return {"plan": "free"}
            if method == "POST":
                self.calls += 1
                raise Stop("Simulated a successful creation with a lost response.")
            if path.endswith("/endpoints"):
                return {"endpoints": [{"current_state": "active"}]}
            assert path == "/projects/target"
            return {"project": dict(name="roombook-" + run, org_id="org",
                                    pg_version=17, region_id="test")}

        async def render(self, method, service, path="", **kwargs):
            if not path:
                return dict(id=service, ownerId="workspace", type="web_service",
                            serviceDetails={"url": "https://demo.test", "plan": "free"})
            if path == "/env-vars":
                return [{"envVar": {"key": "DATABASE_URL", "value": uri(self.active)}}]
            if method == "PUT":
                assert kwargs["json"] == {"value": uri("target")}
                self.active = "target"
                return {}
            return {"id": "deploy", "status": "live"}

        async def call(self, method, url):
            with Session(engines[self.active]) as db:
                if url.endswith("/bookings"):
                    return rows(db)
                row = db.get(Booking, UUID(url.split("/")[-1]))
                return BookingView.model_validate(row).model_dump(mode="json")

    providers = Providers()
    try:
        with pytest.raises(Stop):
            asyncio.run(controller.replace(providers, tmp_path, args))
        assert controller.load(tmp_path / f"{run}.json")["phase"] == "creating"
        with Session(engines["source"]) as db:
            assert db.get(Gate, 1).owner == run
        asyncio.run(controller.replace(providers, tmp_path, args))
        asyncio.run(controller.replace(providers, tmp_path, args))
        assert providers.calls == 1
        assert controller.load(tmp_path / "active.json")["project"] == "target"
        with Session(engines["target"]) as db:
            assert db.get(Gate, 1).owner == ""
            assert len(rows(db)) == 1
    finally:
        for engine in engines.values():
            engine.dispose()

