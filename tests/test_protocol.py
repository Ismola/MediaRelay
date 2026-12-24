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
