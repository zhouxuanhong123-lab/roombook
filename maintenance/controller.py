"""Run from the project root: python -m maintenance.controller --help."""
import argparse
import asyncio
import json
import logging
import os
import time
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from dotenv import load_dotenv
from filelock import FileLock, Timeout
from sqlalchemy.engine import make_url

from backend.database import connect
from .backup import backup, freeze, probe, read_backup, release, remove_probe, restore, save_json
from .provider import Cloud, Stop, reconcile

load_dotenv()
log = logging.getLogger("maintenance")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def checkpoint(path, state, phase, **values):
    state.update(phase=phase, **values)
    save_json(path, state)
    log.info("run=%s phase=%s", state["run"], phase)


def database_identity(url):
    parsed = make_url(url)
    return parsed.host, parsed.port or 5432, parsed.database, parsed.username


async def configured_url(cloud, service):
    params = {"limit": 100}
    while True:
        page = await cloud.render("GET", service, "/env-vars", params=params)
        for entry in page:
            if entry["envVar"]["key"] == "DATABASE_URL":
                return entry["envVar"]["value"]
        if len(page) < 100:
            raise Stop("Render 服务未直接配置 DATABASE_URL")
        params["cursor"] = page[-1]["cursor"]


async def ready_uri(cloud, project):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        items = (await cloud.neon("GET", f"/projects/{project}/endpoints"))["endpoints"]
        if any(e["current_state"] in ("active", "idle") and not e.get("disabled") for e in items):
            return await cloud.uri(project)
        await asyncio.sleep(4)
    raise Stop("目标实例就绪超时")


async def live(cloud, service, deploy):
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        result = await cloud.render("GET", service, f"/deploys/{deploy}")
        if result["status"] == "live":
            return
        if result["status"].endswith("failed") or result["status"] in ("canceled", "deactivated"):
            raise Stop("Render 部署失败，请检查部署记录")
        await asyncio.sleep(5)
    raise Stop("Render 部署就绪超时")


async def replace(cloud, folder, args, engine_factory=None):
    if engine_factory is None:
        engine_factory = connect
    path = folder / f"{args.run}.json"
    active_file = folder / "active.json"
    cfg = dict(source=args.source, service=args.service, org=os.environ["NEON_ORG_ID"],
               owner=os.environ["RENDER_OWNER_ID"], region=os.environ["NEON_REGION"],
               version=int(os.environ["PG_VERSION"]))
    if path.exists():
        state = load(path)
        if any(state[k] != v for k, v in cfg.items()):
            raise Stop("运行记录与指定资源不一致")
        if state["phase"] == "done":
            log.info("该维护请求已完成")
            return
    else:
        active = load(active_file)["project"] if active_file.exists() else os.environ["NEON_PROJECT_ID"]
        if args.source != active or args.service != os.environ["RENDER_SERVICE_ID"]:
            raise Stop("授权标识与当前配置不符")
        state = dict(**cfg, run=args.run, phase="preflight", marker=str(uuid4()))
        save_json(path, state)

    source, service, org = state["source"], state["service"], state["org"]
    source_info = await cloud.inspect(source)
    website = await cloud.render("GET", service)
    if (source_info.get("org_id") != org or website["ownerId"] != cfg["owner"]
            or website["type"] != "web_service" or website["id"] != service
            or website["serviceDetails"].get("plan") != "free"):
        raise Stop("项目或后端的工作区不符")
    base = website["serviceDetails"]["url"].rstrip("/")
    name = "roombook-" + state["run"]
    archive = folder / f"{args.run}.backup.json"
    marker = UUID(state["marker"])

    if state["phase"] == "preflight":
        plan = await cloud.neon("GET", f"/organizations/{org}")
        projects = await cloud.projects(org)
        if (plan["plan"] != "free" or len(projects) >= int(os.environ["NEON_PROJECT_LIMIT"])
                or any(p["name"] == name for p in projects)):
            raise Stop("需要有剩余项目配额的免费组织，以及未使用过的运行名称")
        uri = await cloud.uri(source)
        if (database_identity(await configured_url(cloud, service)) != database_identity(uri)
                or source_info["pg_version"] != cfg["version"]):
            raise Stop("源库连接或 PostgreSQL 版本与配置不符")
        engine = engine_factory(uri)
        try:
            freeze(engine, args.run)
            backup(engine, archive, source, args.run)
        finally:
            engine.dispose()
        checkpoint(path, state, "backed_up")

    body = read_backup(archive, source, args.run)
    if state["phase"] == "backed_up":
        checkpoint(path, state, "creating")
        project = dict(name=name, org_id=org, region_id=cfg["region"], pg_version=cfg["version"])
        reply = await cloud.neon("POST", "/projects", json={"project": project})
        checkpoint(path, state, "created", target=reply["project"]["id"])
    elif state["phase"] == "creating":
        target = reconcile(await cloud.projects(org), name)
        checkpoint(path, state, "created", target=target)

    target = state["target"]
    target_info = (await cloud.neon("GET", f"/projects/{target}"))["project"]
    if (target == source or target_info["name"] != name or target_info["org_id"] != org
            or target_info["pg_version"] != cfg["version"] or target_info["region_id"] != cfg["region"]):
        raise Stop("目标实例与本次请求不符")
    uri = await ready_uri(cloud, target)
    engine = engine_factory(uri)
    try:
        if state["phase"] == "created":
            restore(engine, body)
            checkpoint(path, state, "restored")
        if state["phase"] == "restored":
            await cloud.render("PUT", service, "/env-vars/DATABASE_URL", json={"value": uri})
            checkpoint(path, state, "switching")
            deployment = await cloud.render("POST", service, "/deploys", json={})
            checkpoint(path, state, "deploying", deploy=deployment["id"])
        if state["phase"] == "switching":
            if not args.deploy_id:
                raise Stop("部署请求结果未确认，请核对 Render 后用 --deploy-id 指定部署")
            checkpoint(path, state, "deploying", deploy=args.deploy_id)
        if state["phase"] == "deploying":
            await live(cloud, service, state["deploy"])
            if database_identity(await configured_url(cloud, service)) != database_identity(uri):
                raise Stop("Render 的连接配置与新实例不符")
            received = await cloud.call("GET", base + "/bookings")
            if sorted(received, key=lambda x: x["id"]) != body["rows"]:
                raise Stop("API 返回的业务记录与备份不符")
            checkpoint(path, state, "probing")
        if state["phase"] == "probing":
            probe(engine, args.run, marker)
            observed = await cloud.call("GET", f"{base}/bookings/{marker}")
            if observed["title"] != f"maintenance-{args.run}" or observed["id"] != str(marker):
                raise Stop("后端未读到新库中的受控写入")
            remove_probe(engine, args.run, marker)
            checkpoint(path, state, "verified", count=len(body["rows"]), sha256=load(archive)["sha256"])
        if state["phase"] == "verified":
            save_json(active_file, {"project": target, "run": args.run, "verified": True})
            release(engine, args.run)
            checkpoint(path, state, "done")
    finally:
        engine.dispose()


async def run(args, cloud_factory=Cloud):
    folder = Path(os.getenv("STATE_DIR", "state"))
    folder.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(timeout=20) as client:
        cloud = cloud_factory(client)
        if args.command == "replace":
            with FileLock(str(folder / "replace.lock"), timeout=0):
                await replace(cloud, folder, args)
            return
        with FileLock(str(folder / "monitor.lock"), timeout=0):
            while True:
                active = folder / "active.json"
                project = load(active)["project"] if active.exists() else os.getenv("NEON_PROJECT_ID")
                if project and cloud.can_monitor():
                    try:
                        await cloud.inspect(project)
                    except Stop as exc:
                        log.warning("%s", exc)
                else:
                    log.info("本地模式：配置 Neon 后启用云状态查询")
                if args.command == "check":
                    return
                await asyncio.sleep(max(5, int(os.getenv("CHECK_SECONDS", "300"))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    subs.add_parser("check")
    subs.add_parser("monitor")
    change = subs.add_parser("replace")
    change.add_argument("--source", required=True)
    change.add_argument("--service", required=True)
    change.add_argument("--run", required=True, type=lambda s: str(UUID(s)))
    change.add_argument("--deploy-id")
    folder = Path(os.getenv("STATE_DIR", "state"))
    folder.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(
                            folder / "maintenance.log", encoding="utf-8")])
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        asyncio.run(run(parser.parse_args()))
    except (Stop, Timeout) as exc:
        log.error("%s", exc)
        raise SystemExit(1)
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        log.error("操作中止 (%s)，请检查配置、备份和运行记录", type(exc).__name__)
        raise SystemExit(1)


if __name__ == "__main__":
    main()

