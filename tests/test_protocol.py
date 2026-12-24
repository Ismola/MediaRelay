import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from mediarelay.contracts import Policy, Telemetry
from mediarelay.edge import app as edge
from mediarelay.server import app as server
from mediarelay.server import migrate


def test_edge_offline(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIARELAY_STATE", str(tmp_path))
    with TestClient(edge) as client:
        assert client.get("/readyz").status_code == 200
        assert client.get("/api/v1/status").status_code == 401
        auth = {
            "Authorization": "Bearer " + (tmp_path / "access-token").read_text().strip()
        }
        status = client.get("/api/v1/status", headers=auth).json()
        assert status["device"] and not status["pairing"]["paired"]
        assert client.post("/api/v1/import", json={}, headers=auth).status_code == 200
        assert client.get("/api/v1/assets/" + "a" * 64, headers=auth).status_code == 404


def test_preview_manual_transfer_and_destination_identity(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIARELAY_STATE", str(tmp_path))
    file = tmp_path / "original.jpg"
    file.write_bytes(b"test jpg")
    with TestClient(edge) as client:
        relay = client.app.state.relay
        relay.stop.set()
        auth = {"Authorization": "Bearer " + relay.access}
        assert relay.catalog.import_file(
            tmp_path, file, "manual", relay.config(), relay.id
        )
        settings = client.get("/api/v1/settings", headers=auth).json()
        target = {
            "id": "test",
            "kind": "webdav",
            "url": "https://first.example.test/",
            "secret": "example",
        }
        settings["destinations"] = [target]
        assert (
            client.put(
                "/api/v1/settings?apply_existing=false", json=settings, headers=auth
            ).status_code
            == 200
        )
        selected = client.get(
            "/api/v1/assets?extension=JPG&source=manual", headers=auth
        ).json()
        checksum = selected[0]["sha256"]
        response = client.post(
            "/api/v1/rules/preview",
            headers=auth,
            json={
                "asset": checksum,
                "rules": [
                    {"destination": "test", "path": "Photos/{original_filename}"}
                ],
            },
        )
        assert response.json()["decisions"][0]["target"] == "Photos/original.jpg"
        assert client.get("/api/v1/jobs", headers=auth).json() == []
        request = {"destination": "test", "assets": [checksum]}
        assert (
            client.post("/api/v1/transfers/manual", headers=auth, json=request).json()[
                "queued"
            ]
            == 1
        )
        assert (
            client.post("/api/v1/transfers/manual", headers=auth, json=request).json()[
                "existing"
            ]
            == 1
        )
        settings["destinations"] = []
        assert (
            client.put("/api/v1/settings", headers=auth, json=settings).status_code
            == 200
        )
        settings["destinations"] = [{**target, "url": "https://other.example.test"}]
        assert (
            client.put("/api/v1/settings", headers=auth, json=settings).status_code
            == 422
        )
        assert client.get("/api/v1/storage", headers=auth).json()["assets"] == 1


@pytest.mark.skipif(
    not os.environ.get("MEDIARELAY_TEST_DB"),
    reason="dedicated test PostgreSQL required",
)
def test_pairing_commands_conflicts_and_revocation(monkeypatch):
    monkeypatch.setenv("MEDIARELAY_DATABASE_URL", os.environ["MEDIARELAY_TEST_DB"])
    monkeypatch.setenv("MEDIARELAY_REGISTRATION", "open")
    migrate()
    with TestClient(server) as client:
        assert client.get("/readyz").status_code == 200

        def register():
            account = {
                "email": f"{uuid4().hex}@example.test",
                "password": "test-password-123",
            }
            response = client.post("/api/v1/register", json=account)
            assert response.status_code == 201
            return {"Authorization": "Bearer " + response.json()["token"]}

        owner, other = register(), register()
        identifier = uuid4().hex
        proof = uuid4().hex
        device = {"Authorization": "Bearer " + proof}
        pair_request = {"device_id": identifier, "name": "Camera", "proof": proof}
        code = client.post("/api/v1/pair", json=pair_request).json()["code"]
        assert (
            client.post(
                "/api/v1/pair/approve", json={"code": code}, headers=owner
            ).status_code
            == 200
        )
        assert client.post("/api/v1/pair", json=pair_request).json()["paired"]
        assert client.get("/api/v1/devices", headers=other).json() == []
        report = Telemetry(
            version="test",
            revision=0,
            policy=Policy(),
            queue=0,
            cameras=0,
            free_bytes=100,
        )
        with client.websocket_connect("/api/v1/device/events", headers=device) as ws:
            ws.send_json(report.model_dump())
            first = ws.receive_json()
            assert first["revision"] == 1
            url = f"/api/v1/devices/{identifier}"
            update = {"revision": 1, "policy": Policy(poll_seconds=40).model_dump()}
            assert (
                client.put(url + "/desired", json=update, headers=other).status_code
                == 409
            )
            assert (
                client.put(url + "/desired", json=update, headers=owner).json()[
                    "revision"
                ]
                == 2
            )
            order = {"action": "camera.scan", "id": str(uuid4())}
            assert (
                client.post(url + "/commands", json=order, headers=owner).status_code
                == 200
            )
            report.revision = 1
            report.local_changes = True
            ws.send_json(report.model_dump())
            state = ws.receive_json()
            assert state["conflict"]
            assert state["commands"][0]["id"] == order["id"]
            ws.send_json({"completed": order["id"]})
            ws.send_json(report.model_dump())
            assert ws.receive_json()["commands"] == []
        assert client.delete(url, headers=owner).status_code == 200
        assert (
            client.post(
                "/api/v1/device/heartbeat", json=report.model_dump(), headers=device
            ).status_code
            == 401
        )


@pytest.mark.skipif(
    not os.environ.get("MEDIARELAY_TEST_DB"),
    reason="dedicated test PostgreSQL required",
)
def test_account_keeps_multiple_devices_and_offline_settings(monkeypatch):
    monkeypatch.setenv("MEDIARELAY_DATABASE_URL", os.environ["MEDIARELAY_TEST_DB"])
    monkeypatch.setenv("MEDIARELAY_REGISTRATION", "open")
    migrate()
    with TestClient(server) as client:
        person = {
            "email": f"{uuid4().hex}@example.test",
            "password": "test-password-123",
        }
        account = client.post("/api/v1/register", json=person).json()["token"]
        login = {"Authorization": f"Bearer {account}"}
        devices = []
        for name in ("Studio", "Travel"):
            identifier, proof = uuid4().hex, uuid4().hex
            code = client.post(
                "/api/v1/pair",
                json={"device_id": identifier, "name": name, "proof": proof},
            ).json()["code"]
            assert (
                client.post(
                    "/api/v1/pair/approve", json={"code": code}, headers=login
                ).status_code
                == 200
            )
            assert (
                client.post(
                    "/api/v1/pair/approve", json={"code": code}, headers=login
                ).status_code
                == 404
            )
            devices.append((identifier, proof))
        client.delete("/api/v1/session", headers=login)
        refreshed = client.post("/api/v1/login", json=person).json()["token"]
        login = {"Authorization": f"Bearer {refreshed}"}
        assert len(client.get("/api/v1/devices", headers=login).json()) == 2
        first = devices[0]
        staged = client.put(
            f"/api/v1/devices/{first[0]}/desired",
            headers=login,
            json={
                "revision": 0,
                "policy": {
                    "edge": {"hotspot_mode": "always", "storage_quota_mib": 512}
                },
            },
        )
        assert staged.json()["revision"] == 1
        rows = client.get("/api/v1/devices", headers=login).json()
        assert all(not row["online"] for row in rows)
        assert rows[0]["desired"]["edge"]["hotspot_mode"] == "always"
        assert rows[1]["desired"] is None
        payload = Telemetry(
            version="legacy",
            revision=0,
            policy=Policy(),
            queue=0,
            cameras=0,
            free_bytes=100,
        ).model_dump(exclude_none=True)
        device_auth = {"Authorization": "Bearer " + first[1]}
        legacy = client.post(
            "/api/v1/device/heartbeat", headers=device_auth, json=payload
        ).json()
        assert "edge" not in legacy["policy"]
        payload["settings"] = {"hotspot_mode": "no_internet"}
        payload["activity"] = {
            "transferring": 1,
            "waiting": 2,
            "paused": 0,
            "failed": 0,
            "completed": 7,
            "storage_total": 200,
        }
        reply = client.post(
            "/api/v1/device/heartbeat", headers=device_auth, json=payload
        ).json()
        assert reply["policy"]["edge"]["hotspot_mode"] == "always"
        payload["revision"] = reply["revision"]
        payload["settings"] = reply["policy"]["edge"]
        assert (
            client.post(
                "/api/v1/device/heartbeat", headers=device_auth, json=payload
            ).status_code
            == 200
        )
        row = client.get("/api/v1/devices", headers=login).json()[0]
        assert row["online"] and row["reported"]["activity"]["transferring"] == 1
        assert row["reported"]["revision"] == row["revision"]


def test_gallery_preview_and_camera_metadata(tmp_path, monkeypatch):
    import io

    from PIL import Image

    monkeypatch.setenv("MEDIARELAY_STATE", str(tmp_path))
    original = tmp_path / "original.jpg"
    exif = Image.Exif()
    exif[271] = "Example"
    exif[272] = "Example Camera"
    exif[306] = "2024:07:08 09:00:00"
    Image.new("RGB", (800, 600)).save(original, exif=exif)
    with TestClient(edge) as client:
        relay = client.app.state.relay
        relay.stop.set()
        auth = {"Authorization": "Bearer " + relay.access}
        assert relay.catalog.import_file(
            tmp_path, original, "usb", relay.config(), relay.id
        )
        image = client.get("/api/v1/assets", headers=auth).json()[0]
        assert image["metadata"]["camera_model"] == "Example Camera"
        assert image["metadata"]["capture_date"] == "2024-07-08"
        route = f"/api/v1/assets/{image['sha256']}/thumbnail"
        assert client.get(route).status_code == 401
        result = client.get(route, headers=auth)
        assert (
            result.status_code == 200 and result.headers["content-type"] == "image/jpeg"
        )
        preview = Image.open(io.BytesIO(result.content))
        assert preview.size == (480, 360) and not preview.getexif()
