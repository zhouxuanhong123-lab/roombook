"""Small adapters for Neon projects and Render web services."""
import asyncio
import logging
import os

import httpx

NEON = "https://console.neon.tech/api/v2"
RENDER = "https://api.render.com/v1"
log = logging.getLogger("maintenance")


class Stop(RuntimeError):
    """Only raise this with a message that is safe to log."""


class Cloud:
    def can_monitor(self):
        return bool(os.getenv("NEON_API_KEY"))

    def __init__(self, client):
        self.client = client

    async def call(self, method, url, token=None, **kwargs):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        for attempt in range(3):
            try:
                reply = await self.client.request(method, url, headers=headers, **kwargs)
                if reply.is_success:
                    return reply.json() if reply.content else None
                if reply.status_code not in (408, 429, 500, 502, 503, 504):
                    raise Stop(f"The provider returned HTTP {reply.status_code}.")
            except httpx.TransportError:
                pass
            if method != "GET" or attempt == 2:
                raise Stop("The provider did not confirm the operation. Check the run state before continuing.")
            await asyncio.sleep(2 ** attempt)

    async def neon(self, method, path, **kwargs):
        return await self.call(method, NEON + path, os.environ["NEON_API_KEY"], **kwargs)

    async def render(self, method, service, path="", **kwargs):
        return await self.call(method, f"{RENDER}/services/{service}{path}",
                               os.environ["RENDER_API_KEY"], **kwargs)

    async def uri(self, project):
        data = await self.neon("GET", f"/projects/{project}/connection_uri",
                               params={"database_name": "neondb", "role_name": "neondb_owner",
                                       "pooled": "false"})
        return data["uri"]

    async def inspect(self, source):
        data = (await self.neon("GET", f"/projects/{source}"))["project"]
        endpoints = (await self.neon("GET", f"/projects/{source}/endpoints"))["endpoints"]
        states = [item["current_state"] for item in endpoints]
        log.info("source=%s endpoint_states=%s expiry=%s", source, states,
                 data.get("expires_at", "not supplied"))
        return data

    async def projects(self, org):
        params = {"org_id": org, "limit": 100}
        found = []
        while True:
            page = await self.neon("GET", "/projects", params=params)
            found.extend(page["projects"])
            cursor = page.get("pagination", {}).get("cursor")
            if not page["projects"] or not cursor:
                return found
            if cursor == params.get("cursor"):
                raise Stop("The project list returned a repeated cursor.")
            params["cursor"] = cursor


def reconcile(projects, name):
    matches = [p["id"] for p in projects if p["name"] == name]
    if len(matches) != 1:
        raise Stop("Could not identify a unique instance from the previous request. Check the provider records before creating another instance.")
    return matches[0]

