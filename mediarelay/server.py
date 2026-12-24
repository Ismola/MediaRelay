import asyncio
import hashlib
import hmac
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import Field, SecretStr, ValidationError
from starlette.concurrency import run_in_threadpool

from .contracts import Contract, DevicePolicy, Identifier, PairRequest, Telemetry
from .readback import destinations, download_remote, get_destination, list_collection
from .web import application, bearer, digest, token

ITERATIONS = 600_000
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def database_url():
    return os.environ["MEDIARELAY_DATABASE_URL"]


def migrate():
    with psycopg.connect(database_url(), connect_timeout=5) as db:
        db.execute("SELECT pg_advisory_xact_lock(179081006)")
        db.execute(Path(__file__).with_name("schema.sql").read_text())


@asynccontextmanager
async def lifespan(app):
    pool = ConnectionPool(
        database_url(),
        min_size=1,
        max_size=8,
        timeout=4,
        open=False,
        kwargs={"row_factory": dict_row, "options": "-c statement_timeout=5000"},
    )
    pool.open()
    app.state.pool = pool
    try:
        yield
    finally:
        pool.close()


def server_stats(request):
    with request.app.state.pool.connection() as db:
        row = db.execute(
            """SELECT count(*) AS devices,
               count(*) FILTER (WHERE last_seen > now()-interval '50 seconds') AS online,
               count(*) FILTER (WHERE conflict) AS conflicts
            FROM devices WHERE NOT revoked"""
        ).fetchone()
    return [
        ("mediarelay_server_devices", "Active enrolled devices", row["devices"]),
        (
            "mediarelay_server_devices_online",
            "Recently reporting devices",
            row["online"],
        ),
        (
            "mediarelay_server_config_conflicts",
            "Devices with a policy conflict",
            row["conflicts"],
        ),
    ]


app = application("Server", lifespan, server_stats)


@app.exception_handler(PoolTimeout)
@app.exception_handler(psycopg.OperationalError)
async def unavailable(request, exc):
    from fastapi.responses import JSONResponse

    return JSONResponse({"detail": "Database temporarily unavailable"}, 503)


def audit(db, owner, event, device=None):
    db.execute(
        "INSERT INTO audit(account_id,device_id,event) VALUES (%s,%s,%s)",
        (owner, device, event),
    )


def limit(pool, key, maximum):
    minute = int(time.time()) // 60
    with pool.connection() as db:
        count = db.execute(
            """INSERT INTO request_limits VALUES (%s,%s,1)
            ON CONFLICT(key) DO UPDATE SET attempts=CASE
                WHEN request_limits.bucket=excluded.bucket THEN request_limits.attempts+1
                ELSE 1 END,bucket=excluded.bucket RETURNING attempts""",
            (key, minute),
        ).fetchone()["attempts"]
        if secrets.randbelow(32) == 0:
            db.execute("DELETE FROM request_limits WHERE bucket<%s", (minute - 5,))
            db.execute("DELETE FROM sessions WHERE expires_at<now()")
            db.execute("DELETE FROM pairings WHERE expires_at<now()")
    if count > maximum:
        raise HTTPException(429, "Too many requests")


def make_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS).hex()


def password_record(password):
    salt = secrets.token_bytes(16)
    return salt.hex() + ":" + make_password(password, salt)


def verify_password(password, record):
    salt, expected = record.split(":")
    return hmac.compare_digest(make_password(password, bytes.fromhex(salt)), expected)


def pool_for(request: Request):
    return request.app.state.pool


def owner(request: Request, pool=Depends(pool_for)):
    hashed = digest(bearer(request))
    with pool.connection() as db:
        row = db.execute(
            "SELECT account_id FROM sessions WHERE token=%s AND expires_at>now()",
            (hashed,),
        ).fetchone()
    if not row:
        raise HTTPException(401, "Session expired")
    return row["account_id"]


def session(db, account):
    value = token()
    db.execute(
        "INSERT INTO sessions VALUES (%s,%s,now()+interval '12 hours')",
        (digest(value), account),
    )
    return {"token": value}


class Credentials(Contract):
    email: str = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=12, max_length=256)
    invite: SecretStr = Field(default=SecretStr(""), max_length=128)


@app.get("/readyz")
def ready(pool=Depends(pool_for)):
    with pool.connection() as db:
        db.execute("SELECT 1 FROM devices LIMIT 1")
    return {"status": "ready"}


@app.get("/api/v1/info")
def info():
    return {
        "registration": os.environ.get("MEDIARELAY_REGISTRATION", "closed"),
        "device_settings": 1,
    }


@app.post("/api/v1/register", status_code=201)
def register(body: Credentials, pool=Depends(pool_for)):
    mode = os.environ.get("MEDIARELAY_REGISTRATION", "closed")
    limit(pool, "register", 30)
    if mode == "invite":
        expected = os.environ.get("MEDIARELAY_INVITE", "")
        if not expected or not hmac.compare_digest(
            body.invite.get_secret_value().encode(), expected.encode()
        ):
            raise HTTPException(403, "Invalid invitation")
    elif mode != "open":
        raise HTTPException(403, "Registration is closed")
    email = body.email.strip().lower()
    if not EMAIL.fullmatch(email):
        raise HTTPException(422, "Invalid email address")
    account = uuid4()
    with pool.connection() as db:
        if not db.execute(
            "INSERT INTO accounts VALUES (%s,%s,%s,now()) ON CONFLICT DO NOTHING RETURNING id",
            (account, email, password_record(body.password.get_secret_value())),
        ).fetchone():
            raise HTTPException(409, "Account already exists")
        audit(db, account, "account.created")
        return session(db, account)


@app.post("/api/v1/login")
def login(body: Credentials, pool=Depends(pool_for)):
    email = body.email.strip().lower()
    limit(pool, "login", 180)
    limit(pool, "login:" + digest(email), 8)
    with pool.connection() as db:
        account = db.execute(
            "SELECT id,password FROM accounts WHERE email=%s", (email,)
        ).fetchone()
        record = account["password"] if account else "0" * 32 + ":" + "0" * 64
        if not verify_password(body.password.get_secret_value(), record) or not account:
            raise HTTPException(401, "Invalid credentials")
        return session(db, account["id"])


@app.delete("/api/v1/session")
def logout(request: Request, account=Depends(owner), pool=Depends(pool_for)):
    with pool.connection() as db:
        db.execute(
            "DELETE FROM sessions WHERE account_id=%s AND token=%s",
            (account, digest(bearer(request))),
        )
    return {"status": "signed_out"}


@app.post("/api/v1/pair")
def pairing(body: PairRequest, pool=Depends(pool_for)):
    proof = digest(body.proof)
    limit(pool, "pair", 600)
    with pool.connection() as db:
        device = db.execute(
            "SELECT id FROM devices WHERE id=%s AND token=%s AND NOT revoked",
            (body.device_id, proof),
        ).fetchone()
        if device:
            return {"paired": True, "code": None}
        row = db.execute(
            """INSERT INTO pairings(proof,device_id,name,code,expires_at)
            VALUES (%s,%s,%s,%s,now()+interval '10 minutes')
            ON CONFLICT (proof) DO UPDATE SET
                code=CASE WHEN pairings.expires_at<now() THEN excluded.code ELSE pairings.code END,
                expires_at=CASE WHEN pairings.expires_at<now() THEN excluded.expires_at ELSE pairings.expires_at END
            WHERE pairings.device_id=excluded.device_id
            RETURNING code,expires_at""",
            (proof, body.device_id, body.name, secrets.token_hex(8)),
        ).fetchone()
        if not row:
            raise HTTPException(409, "Pairing identity changed")
        return {"paired": False, **row}


class Approval(Contract):
    code: str = Field(pattern=r"^[a-f0-9]{16}$")


@app.post("/api/v1/pair/approve")
def approve(body: Approval, account=Depends(owner), pool=Depends(pool_for)):
    limit(pool, "approve:" + str(account), 12)
    with pool.connection() as db:
        pending = db.execute(
            "SELECT * FROM pairings WHERE code=%s AND expires_at>now() AND NOT approved FOR UPDATE",
            (body.code,),
        ).fetchone()
        if not pending:
            raise HTTPException(404, "Pairing code expired or used")
        device = db.execute(
            """INSERT INTO devices(id,account_id,name,token) VALUES (%s,%s,%s,%s)
            ON CONFLICT (id) DO UPDATE SET account_id=excluded.account_id,name=excluded.name,
                token=excluded.token,revoked=false,revision=0,desired=NULL,reported=NULL,
                conflict=false,last_seen=NULL
            WHERE devices.revoked RETURNING id""",
            (pending["device_id"], account, pending["name"], pending["proof"]),
        ).fetchone()
        if not device:
            raise HTTPException(409, "Active device must first be revoked")
        db.execute("DELETE FROM commands WHERE device_id=%s", (device["id"],))
        db.execute(
            "UPDATE pairings SET approved=true WHERE proof=%s", (pending["proof"],)
        )
        audit(db, account, "device.paired", device["id"])
    return device


@app.get("/api/v1/devices")
def devices(account=Depends(owner), pool=Depends(pool_for)):
    with pool.connection() as db:
        return db.execute(
            """SELECT id,name,revision,desired,reported,last_seen,conflict,revoked,
                    coalesce(last_seen > now()-interval '50 seconds',false) AND NOT revoked AS online
            FROM devices WHERE account_id=%s ORDER BY name,id""",
            (account,),
        ).fetchall()


class Desired(Contract):
    revision: int = Field(ge=0)
    policy: DevicePolicy


@app.put("/api/v1/devices/{device_id}/desired")
def configure(
    device_id: Identifier, body: Desired, account=Depends(owner), pool=Depends(pool_for)
):
    with pool.connection() as db:
        device = db.execute(
            """SELECT desired FROM devices
            WHERE id=%s AND account_id=%s AND revision=%s AND NOT revoked FOR UPDATE""",
            (device_id, account, body.revision),
        ).fetchone()
        if not device:
            raise HTTPException(409, "Device or revision unavailable")
        policy = body.policy.model_dump(mode="json", exclude_none=True)
        edge = {**(device["desired"] or {}).get("edge", {}), **policy.get("edge", {})}
        if edge:
            policy["edge"] = edge
        revision = db.execute(
            "UPDATE devices SET revision=revision+1,desired=%s WHERE id=%s RETURNING revision",
            (Jsonb(policy), device_id),
        ).fetchone()
        audit(db, account, "config.desired", device_id)
    return revision


class Command(Contract):
    action: Literal["camera.scan", "sync.retry"]
    id: UUID
    ttl_seconds: int = Field(default=300, ge=15, le=3600)


@app.post("/api/v1/devices/{device_id}/commands")
def command(
    device_id: Identifier, body: Command, account=Depends(owner), pool=Depends(pool_for)
):
    limit(pool, "command:" + str(account), 30)
    with pool.connection() as db:
        exists = db.execute(
            "SELECT id FROM devices WHERE account_id=%s AND id=%s AND NOT revoked FOR UPDATE",
            (account, device_id),
        ).fetchone()
        if not exists:
            raise HTTPException(404, "Device unavailable")
        inserted = db.execute(
            """INSERT INTO commands(id,device_id,action,expires_at)
            VALUES (%s,%s,%s,now()+make_interval(secs => %s)) ON CONFLICT DO NOTHING RETURNING id""",
            (body.id, device_id, body.action, body.ttl_seconds),
        ).fetchone()
        if inserted:
            audit(db, account, body.action + ".queued", device_id)
    return {"id": body.id}


@app.delete("/api/v1/devices/{device_id}")
def revoke(device_id: Identifier, account=Depends(owner), pool=Depends(pool_for)):
    with pool.connection() as db:
        result = db.execute(
            "UPDATE devices SET revoked=true WHERE id=%s AND account_id=%s AND NOT revoked RETURNING id",
            (device_id, account),
        ).fetchone()
        if not result:
            raise HTTPException(404, "Device unavailable")
        audit(db, account, "device.revoked", device_id)
    return {"status": "revoked"}


@app.get("/api/v1/audit")
def events(account=Depends(owner), pool=Depends(pool_for)):
    with pool.connection() as db:
        return db.execute(
            "SELECT event,device_id,created_at FROM audit WHERE account_id=%s ORDER BY id DESC LIMIT 100",
            (account,),
        ).fetchall()


def read_owner(account, pool):
    with pool.connection() as db:
        return db.execute(
            "SELECT email FROM accounts WHERE id=%s", (account,)
        ).fetchone()["email"]


@app.get("/api/v1/read")
def read_destinations(account=Depends(owner), pool=Depends(pool_for)):
    return [{"id": item.id} for item in destinations(read_owner(account, pool))]


@app.get("/api/v1/read/{identifier}")
def read_collection(
    identifier: Identifier,
    path: str = "",
    account=Depends(owner),
    pool=Depends(pool_for),
):
    limit(pool, "read:" + str(account), 40)
    return list_collection(get_destination(read_owner(account, pool), identifier), path)


@app.get("/api/v1/read/{identifier}/download")
def read_original(
    identifier: Identifier, path: str, account=Depends(owner), pool=Depends(pool_for)
):
    limit(pool, "download:" + str(account), 12)
    return download_remote(get_destination(read_owner(account, pool), identifier), path)


def active_device(db, proof):
    row = db.execute(
        "SELECT * FROM devices WHERE token=%s AND NOT revoked FOR UPDATE", (proof,)
    ).fetchone()
    if not row:
        raise HTTPException(401)
    return row


def heartbeat(pool, proof, payload):
    with pool.connection() as db:
        device = active_device(db, proof)
        revision = device["revision"]
        desired = device["desired"]
        policy = payload.policy.model_dump()
        edge = (desired or {}).get("edge", {})
        if payload.settings is not None:
            policy["edge"] = {**edge, **payload.settings.model_dump(exclude_none=True)}
            if desired is not None and not edge:
                desired = {**desired, "edge": policy["edge"]}
        elif edge:
            policy["edge"] = edge
        conflict = bool(
            desired is not None
            and payload.local_changes
            and payload.revision != revision
            and policy != desired
        )
        if desired is None or (
            payload.local_changes and not conflict and policy != desired
        ):
            revision += 1
            desired = policy
            audit(db, device["account_id"], "config.reported", device["id"])
        db.execute(
            """UPDATE devices SET revision=%s,desired=%s,reported=%s,conflict=%s,last_seen=now()
            WHERE id=%s""",
            (
                revision,
                Jsonb(desired),
                Jsonb(payload.model_dump(exclude_none=True)),
                conflict,
                device["id"],
            ),
        )
        pending = db.execute(
            """SELECT id,action,expires_at FROM commands WHERE device_id=%s
            AND expires_at>now() AND completed_at IS NULL ORDER BY created_at LIMIT 10""",
            (device["id"],),
        ).fetchall()
    return {
        "revision": revision,
        "policy": desired
        if payload.settings is not None
        else {key: value for key, value in desired.items() if key != "edge"},
        "conflict": conflict,
        "commands": [
            {
                "id": str(row["id"]),
                "action": row["action"],
                "expires_at": row["expires_at"].isoformat(),
            }
            for row in pending
        ],
    }


def acknowledge(pool, proof, identifier):
    with pool.connection() as db:
        device = active_device(db, proof)
        done = db.execute(
            """UPDATE commands SET completed_at=now() WHERE id=%s AND device_id=%s
            AND completed_at IS NULL AND expires_at>now() RETURNING action""",
            (identifier, device["id"]),
        ).fetchone()
        if done:
            audit(db, device["account_id"], done["action"] + ".completed", device["id"])


@app.post("/api/v1/device/heartbeat")
def heartbeat_http(body: Telemetry, request: Request, pool=Depends(pool_for)):
    proof = digest(bearer(request))
    limit(pool, "heartbeat:" + proof, 24)
    return heartbeat(pool, proof, body)


@app.websocket("/api/v1/device/events")
async def device_events(ws: WebSocket):
    pool = ws.app.state.pool
    try:
        proof = digest(bearer(ws))

        def authorize():
            limit(pool, "ws:" + proof, 12)
            with pool.connection() as db:
                active_device(db, proof)

        await run_in_threadpool(authorize)
    except (HTTPException, PoolTimeout, psycopg.Error):
        await ws.close(code=1008)
        return
    await ws.accept()
    try:
        while True:
            data = await asyncio.wait_for(ws.receive_json(), 75)
            if isinstance(data, dict) and set(data) == {"completed"}:
                await run_in_threadpool(
                    acknowledge, pool, proof, UUID(data["completed"])
                )
            else:
                await run_in_threadpool(limit, pool, "heartbeat:" + proof, 24)
                payload = Telemetry.model_validate(data)
                state = await run_in_threadpool(heartbeat, pool, proof, payload)
                await ws.send_json(state)
    except WebSocketDisconnect:
        pass
    except (
        HTTPException,
        ValidationError,
        ValueError,
        TypeError,
        TimeoutError,
        PoolTimeout,
        psycopg.Error,
    ):
        await ws.close(code=1008)
