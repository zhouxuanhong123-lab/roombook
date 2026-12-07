import asyncio

import httpx

from maintenance.provider import Cloud


def test_last_empty_page_can_repeat_cursor(monkeypatch):
    monkeypatch.setenv("NEON_API_KEY", "fake")
    calls = []

    def reply(request):
        cursor = request.url.params.get("cursor")
        calls.append(cursor)
        projects = [] if cursor else [{"id": "p1", "name": "course"}]
        return httpx.Response(200, json={"projects": projects, "pagination": {"cursor": "p1"}})

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            return await Cloud(client).projects("course-org")

    assert asyncio.run(exercise()) == [{"id": "p1", "name": "course"}]
    assert calls == [None, "p1"]


def test_uri_requests_direct_endpoint(monkeypatch):
    monkeypatch.setenv("NEON_API_KEY", "fake")

    def reply(request):
        assert request.url.params["pooled"] == "false"
        return httpx.Response(200, json={"uri": "postgresql://test.invalid/neondb"})

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            return await Cloud(client).uri("course-project")

    assert asyncio.run(exercise()) == "postgresql://test.invalid/neondb"
