import asyncio
import fcntl
import hmac
import json
import logging
import os
import re
import shutil
import threading
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.responses import FileResponse
from prometheus_client import Counter
from pydantic import Field, SecretStr
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from . import __version__
from .catalog import Catalog, StorageFull
from .connectors import TransferError, endpoint, remote_path, upload
from .contracts import Contract, EdgeConfig, Policy, Telemetry
from .sources import discover_ptp, mounted_usb, scan_camera, scan_folders
from .web import application, bearer, private_write, token

LOG = logging.getLogger(__name__)
TRANSFERS = Counter("mediarelay_transfers", "Transfer attempts", ["result"])
DUMMY = {
    "imported_at": "2026-01-01T00:00:00+00:00",
    "name": "example.jpg",
    "sha256": "a" * 64,
    "source": "card",
}
HEX = re.compile(r"[0-9a-f]{64}")


def serialized(config, *, secrets=False):
    result = config.model_dump(mode="json")
    for item, original in zip(result["destinations"], config.destinations, strict=True):
        item["secret"] = original.secret.get_secret_value() if secrets else ""
    return result


class Relay:
    def __init__(self, path):
        self.path = path
        self.stop = threading.Event()
        self.scan = threading.Event()
        self.lock = threading.RLock()
        self.catalog = Catalog(path)
        key_path = path / "access-token"
        if not key_path.exists():
            private_write(key_path, token() + "\n")
        self.access = key_path.read_text().strip()
        self.id = self.catalog.get("id")
        if not self.id:
            import uuid

            self.id = uuid.uuid4().hex
            self.catalog.set("id", self.id)
        self.folders = {
            f"folder-{index}": Path(item)
            for index, item in enumerate(
                os.environ.get("MEDIARELAY_SOURCES", "/sources").split(":")
            )
            if item
        }
        self.cameras = 0
        self.scan_error = None
        self.server_connected = False

    def config(self):
        value = self.catalog.get("config")
        if value is not None:
            return EdgeConfig.model_validate_json(value)
        initial = os.environ.get("MEDIARELAY_CONFIG")
        if initial:
            return EdgeConfig.model_validate_json(Path(initial).read_text())
        return EdgeConfig(enable_ptp=os.environ.get("MEDIARELAY_PTP") == "1")

    def save(self, config, local=True):
        self.catalog.set("config", json.dumps(serialized(config, secrets=True)))
        if local:
            self.catalog.set("local_changes", "1")
        self.scan.set()

    def queue(self):
        with self.catalog.connect() as db:
            return {
                row[0]: row[1]
                for row in db.execute("SELECT status,count(*) FROM job GROUP BY status")
            }

    def import_loop(self):
        last = 0
        while not self.stop.is_set():
            force = self.scan.wait(2)
            self.scan.clear()
            config = self.config()
            if not force and time.monotonic() - last < config.policy.poll_seconds:
                continue
            last = time.monotonic()
            ports = discover_ptp() if config.enable_ptp else []
            self.cameras = len(ports)
            if not force and not config.policy.automatic_import:
                continue
            try:
                scan_folders(self, config)
                camera_failed = False
                for port in ports:
                    if not self.stop.is_set() and not scan_camera(
                        port, self, config, force
                    ):
                        camera_failed = True
                self.scan_error = "camera_unavailable" if camera_failed else None
            except StorageFull:
                self.scan_error = "storage_reserve"
            except (OSError, ValueError):
                self.scan_error = "source_unavailable"
                LOG.warning("import_failed")

    def transfer_loop(self):
        while not self.stop.is_set():
            item = self.catalog.claim()
            if not item:
                self.stop.wait(2)
                continue
            job, asset = item
            asset["device_id"] = self.id
            destination = next(
                (
                    entry
                    for entry in self.config().destinations
                    if entry.id == job["destination"]
                ),
                None,
            )
            try:
                if destination is None:
                    raise TransferError("destination_removed", False)
                file = self.catalog.asset_file(asset["sha256"])
                if not file.is_file() or file.stat().st_size != asset["size"]:
                    raise TransferError("local_asset_missing", False)
                reference = upload(destination, asset, file, job["target"])
            except (TransferError, OSError) as exc:
                error = (
                    exc if isinstance(exc, TransferError) else TransferError("local_io")
                )
                self.catalog.finish(job, error=error)
                TRANSFERS.labels(error.code).inc()
            else:
                self.catalog.finish(job, reference=reference)
                TRANSFERS.labels("completed").inc()

    def report(self):
        return Telemetry(
            version=__version__,
            revision=int(self.catalog.get("policy_revision", "0")),
            local_changes=self.catalog.get("local_changes") == "1",
            policy=self.config().policy,
            queue=sum(
                n
                for state, n in self.queue().items()
                if state not in {"COMPLETED", "CANCELLED"}
            ),
            cameras=self.cameras,
            free_bytes=shutil.disk_usage(self.path).free,
        )

    def apply_report(self, response, report, connection):
        with self.lock:
            if (
                self.catalog.get("connection") != connection
                or self.report().policy != report.policy
            ):
                return
            revision = response.get("revision")
            if response.get("conflict"):
                self.catalog.set("config_conflict", "1")
            elif isinstance(revision, int) and revision >= int(
                self.catalog.get("policy_revision", "0")
            ):
                policy = Policy.model_validate(response["policy"])
                with self.catalog.connect() as db:
                    config = self.config()
                    if config.policy != policy:
                        config.policy = policy
                        db.execute(
                            "INSERT OR REPLACE INTO settings VALUES ('config',?)",
                            (json.dumps(serialized(config, secrets=True)),),
                        )
                    db.executemany(
                        "INSERT OR REPLACE INTO settings VALUES (?,?)",
                        [
                            ("policy_revision", str(revision)),
                            ("local_changes", "0"),
                            ("config_conflict", "0"),
                        ],
                    )

    async def sync(self):
        agent = "MediaRelay-Edge/" + __version__
        async with httpx.AsyncClient(
            timeout=12, trust_env=False, headers={"User-Agent": agent}
        ) as client:
            delay = 2
            while True:
                connection = self.catalog.get("connection")
                if connection and connection != "{}":
                    settings = json.loads(connection)
                    url, proof = settings["url"], settings["proof"]
                    try:
                        if not settings.get("paired"):
                            state = await client.post(
                                url + "/api/v1/pair",
                                json={
                                    "device_id": self.id,
                                    "name": settings["name"],
                                    "proof": proof,
                                },
                            )
                            state.raise_for_status()
                            payload = state.json()
                            settings.update(payload)
                            if self.catalog.get("connection") == connection:
                                self.catalog.set("connection", json.dumps(settings))
                        else:
                            websocket = (
                                url.replace("https://", "wss://", 1)
                                + "/api/v1/device/events"
                            )
                            async with connect(
                                websocket,
                                additional_headers={"Authorization": "Bearer " + proof},
                                open_timeout=10,
                                close_timeout=2,
                                max_size=32_768,
                                user_agent_header=agent,
                                proxy=None,
                            ) as stream:
                                while self.catalog.get("connection") == connection:
                                    report = self.report()
                                    await stream.send(report.model_dump_json())
                                    state = json.loads(
                                        await asyncio.wait_for(stream.recv(), 12)
                                    )
                                    self.server_connected = True
                                    self.apply_report(state, report, connection)
                                    for command in state.get("commands", []):
                                        if datetime.fromisoformat(
                                            command["expires_at"]
                                        ) > datetime.now(UTC):
                                            if command["action"] == "camera.scan":
                                                self.scan.set()
                                            elif command["action"] == "sync.retry":
                                                with self.catalog.connect() as db:
                                                    db.execute(
                                                        "UPDATE job SET status='QUEUED',next_at=0 "
                                                        "WHERE status IN ('FAILED','RETRY_SCHEDULED')"
                                                    )
                                            await stream.send(
                                                json.dumps({"completed": command["id"]})
                                            )
                                    delay = 2
                                    await asyncio.sleep(15)
                        delay = 2
                    except (
                        httpx.HTTPError,
                        WebSocketException,
                        OSError,
                        ValueError,
                        TimeoutError,
                        KeyError,
                    ):
                        self.server_connected = False
                        delay = min(60, delay * 2)
                else:
                    self.server_connected = False
                await asyncio.sleep(delay)


@asynccontextmanager
async def lifespan(app):
    path = Path(os.environ.get("MEDIARELAY_STATE", "state"))
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (path / ".lock").open("a") as exclusive:
        fcntl.flock(exclusive, fcntl.LOCK_EX | fcntl.LOCK_NB)
        relay = Relay(path)
        app.state.relay = relay
        workers = [
            threading.Thread(target=target, daemon=True)
            for target in (relay.import_loop, relay.transfer_loop)
        ]
        for worker in workers:
            worker.start()
        connection = asyncio.create_task(relay.sync())
        try:
            yield
        finally:
            relay.stop.set()
            connection.cancel()
            await asyncio.gather(connection, return_exceptions=True)


def edge_stats(request):
    relay = request.app.state.relay
    queue = relay.queue()
    return [
        ("mediarelay_edge_cameras", "Detected cameras", relay.cameras),
        (
            "mediarelay_edge_storage_free_bytes",
            "Available storage",
            shutil.disk_usage(relay.path).free,
        ),
        (
            "mediarelay_edge_queue",
            "Jobs awaiting transfer",
            sum(
                queue.get(state, 0)
                for state in ("QUEUED", "RETRY_SCHEDULED", "PAUSED", "UPLOADING")
            ),
        ),
    ]


app = application("Edge", lifespan, edge_stats)


def authenticated(request: Request):
    relay = request.app.state.relay
    if not hmac.compare_digest(bearer(request), relay.access):
        raise HTTPException(401, "Invalid access key")
    return relay


@app.get("/readyz")
def ready(request: Request):
    request.app.state.relay.catalog.get("id")
    return {"status": "ready"}


@app.get("/api/v1/status")
def status(relay=Depends(authenticated)):
    connection = json.loads(relay.catalog.get("connection", "{}"))
    return {
        "device": relay.id,
        "version": __version__,
        "cameras": relay.cameras,
        "queue": relay.queue(),
        "storage_free": shutil.disk_usage(relay.path).free,
        "sources": list(relay.folders)
        + [source for root in relay.folders.values() for source in mounted_usb(root)],
        "import_error": relay.scan_error,
        "pairing": {
            key: connection.get(key)
            for key in ("url", "name", "code", "paired", "expires_at")
        },
        "config_conflict": relay.catalog.get("config_conflict") == "1",
        "server_connected": relay.server_connected,
    }


@app.post("/api/v1/import")
def start_import(relay=Depends(authenticated)):
    relay.scan.set()
    return {"status": "scheduled"}


@app.get("/api/v1/assets")
def assets(offset: int = 0, relay=Depends(authenticated)):
    with relay.catalog.connect() as db:
        return [
            dict(row)
            for row in db.execute(
                "SELECT sha256,size,name,source,imported_at FROM asset ORDER BY imported_at DESC LIMIT 100 OFFSET ?",
                (max(0, offset),),
            )
        ]


@app.get("/api/v1/assets/{checksum}")
def download(checksum: str, relay=Depends(authenticated)):
    if not HEX.fullmatch(checksum):
        raise HTTPException(404)
    with relay.catalog.connect() as db:
        row = db.execute(
            "SELECT name FROM asset WHERE sha256=?", (checksum,)
        ).fetchone()
    file = relay.catalog.asset_file(checksum)
    if row is None or not file.is_file():
        raise HTTPException(404)
    return FileResponse(
        file, filename=row["name"], media_type="application/octet-stream"
    )


@app.get("/api/v1/jobs")
def jobs(offset: int = 0, relay=Depends(authenticated)):
    with relay.catalog.connect() as db:
        return [
            dict(row)
            for row in db.execute(
                "SELECT id,sha256,destination,status,error,attempts FROM job ORDER BY id DESC LIMIT 100 OFFSET ?",
                (max(0, offset),),
            )
        ]


class JobAction(Contract):
    action: str


@app.post("/api/v1/jobs/{job_id}")
def job_action(job_id: int, change: JobAction, relay=Depends(authenticated)):
    transitions = {
        "pause": ("PAUSED", ("QUEUED", "RETRY_SCHEDULED")),
        "resume": ("QUEUED", ("PAUSED", "FAILED")),
        "cancel": ("CANCELLED", ("QUEUED", "PAUSED", "FAILED", "RETRY_SCHEDULED")),
    }
    if change.action not in transitions:
        raise HTTPException(422, "Unknown action")
    state, allowed = transitions[change.action]
    placeholders = ",".join("?" for _ in allowed)
    with relay.catalog.connect() as db:
        updated = db.execute(
            f"UPDATE job SET status=?,next_at=0 WHERE id=? AND status IN ({placeholders})",
            (state, job_id, *allowed),
        ).rowcount
    if not updated:
        raise HTTPException(409, "Job state has changed")
    return {"status": state}


@app.get("/api/v1/settings")
def settings(relay=Depends(authenticated)):
    return serialized(relay.config())


@app.put("/api/v1/settings")
def update_settings(config: EdgeConfig, relay=Depends(authenticated)):
    with relay.lock:
        current = relay.config()
        existing = {item.id: item for item in current.destinations}
        ids = set()
        try:
            for dest in config.destinations:
                dest.url = endpoint(
                    dest.url, allow_http=os.environ.get("MEDIARELAY_ALLOW_HTTP") == "1"
                )
                if dest.kind == "s3" and (
                    not dest.username
                    or not re.fullmatch(
                        r"[a-z0-9][a-z0-9.\-]{1,61}[a-z0-9]", dest.bucket
                    )
                ):
                    raise ValueError("S3 requires an access key and bucket name")
                if dest.id in ids:
                    raise ValueError("Duplicate destination")
                ids.add(dest.id)
                previous = existing.get(dest.id)
                if previous and (
                    previous.kind,
                    previous.url,
                    previous.bucket,
                    previous.region,
                ) != (dest.kind, dest.url, dest.bucket, dest.region):
                    raise ValueError("Use a new destination ID when changing endpoint")
                if (
                    previous
                    and not dest.secret.get_secret_value()
                    and previous.username == dest.username
                ):
                    dest.secret = previous.secret
                if not dest.secret.get_secret_value():
                    raise ValueError("Destination credentials are required")
            for rule in config.rules:
                if rule.destination not in ids:
                    raise ValueError("Unknown rule destination")
                remote_path(rule.path, DUMMY)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

        relay.save(config, local=current.policy != config.policy)
        with relay.catalog.connect() as db:
            for asset in db.execute("SELECT * FROM asset").fetchall():
                relay.catalog.enqueue_rules(
                    db, {**dict(asset), "device_id": relay.id}, config
                )
    return serialized(config)


class Link(Contract):
    url: str = Field(max_length=1024)
    name: str = Field(min_length=1, max_length=64)


@app.post("/api/v1/link")
def link(body: Link, relay=Depends(authenticated)):
    try:
        url = endpoint(body.url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    relay.catalog.set(
        "connection", json.dumps({"url": url, "name": body.name, "proof": token()})
    )
    relay.catalog.set("policy_revision", "0")
    relay.catalog.set("local_changes", "1")
    return {"status": "starting"}


@app.delete("/api/v1/link")
def unlink(relay=Depends(authenticated)):
    with relay.lock:
        relay.catalog.set("connection", "{}")
        relay.server_connected = False
    return {"status": "unlinked"}


@app.post("/api/v1/settings/accept-remote")
def accept_remote(relay=Depends(authenticated)):
    relay.catalog.set("local_changes", "0")
    return {"status": "scheduled"}


class WiFi(Contract):
    ssid: str = Field(min_length=1, max_length=32)
    password: SecretStr
    priority: int = Field(default=10, ge=0, le=100)


@app.get("/api/v1/network")
def network(relay=Depends(authenticated)):
    return network_request("GET", "/status")


@app.get("/api/v1/network/scan")
def network_scan(relay=Depends(authenticated)):
    return network_request("GET", "/scan")


@app.post("/api/v1/network")
def network_join(body: WiFi, relay=Depends(authenticated)):
    return network_request(
        "POST",
        "/join",
        {
            "ssid": body.ssid,
            "password": body.password.get_secret_value(),
            "priority": body.priority,
        },
    )


def network_request(method, path, body=None):
    socket = os.environ.get(
        "MEDIARELAY_NETWORK_SOCKET", "/run/mediarelay-network/network.sock"
    )
    try:
        with httpx.Client(
            transport=httpx.HTTPTransport(uds=socket), timeout=5
        ) as client:
            response = client.request(method, "http://localhost" + path, json=body)
    except httpx.RequestError as exc:
        raise HTTPException(503, "Network agent unavailable") from exc
    if response.is_error:
        raise HTTPException(response.status_code, "Network request rejected")
    return response.json()
