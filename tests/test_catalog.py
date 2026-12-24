import hashlib
from pathlib import Path

import httpx
import pytest

from mediarelay.catalog import Catalog
from mediarelay.connectors import TransferError, WebDAV, remote_path
from mediarelay.contracts import Destination, EdgeConfig, Rule


def test_import_and_recover_independent_destinations(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    original = source / "photo.nef"
    original.write_bytes(b"fixture bytes")
    (source / "linked.nef").symlink_to(original)
    state = tmp_path / "state"
    state.mkdir()
    config = EdgeConfig(
        rules=[Rule(destination="one"), Rule(destination="two", priority=3)]
    )
    catalog = Catalog(state)
    assert catalog.import_file(source, original, "card", config, "device")
    assert not catalog.import_file(source, original, "card", config, "device")
    assert not catalog.import_file(
        source, source / "linked.nef", "card", config, "device"
    )
    first, asset = catalog.claim()
    assert first["destination"] == "two"
    assert catalog.asset_file(asset["sha256"]).read_bytes() == original.read_bytes()
    catalog = Catalog(state)
    recovered, _ = catalog.claim()
    assert recovered["id"] == first["id"]
    catalog.finish(recovered, error=TransferError("destination_unavailable"))
    second, _ = catalog.claim()
    assert second["destination"] == "one"
    catalog.finish(second, reference="verified")
    assert catalog.claim() is None
    assert original.read_bytes() == b"fixture bytes"


def test_webdav_reconciles_ambiguous_retry_without_overwriting(tmp_path):
    content = b"fixture bytes"
    asset = {"sha256": hashlib.sha256(content).hexdigest(), "size": len(content)}
    file = tmp_path / "fixture.jpg"
    file.write_bytes(content)
    writes = []

    def respond(request):
        if request.method == "MKCOL":
            return httpx.Response(405)
        if request.method == "PUT":
            assert request.headers["If-None-Match"] == "*"
            assert request.url.path.endswith(".part")
            writes.append(request.read())
            return httpx.Response(201)
        if request.method == "MOVE":
            assert request.headers["Overwrite"] == "F"
            assert request.headers["Destination"].endswith("/photos/fixture.jpg")
            return httpx.Response(412)
        if request.method == "DELETE":
            assert request.url.path.endswith(".part")
            return httpx.Response(204)
        assert request.method == "GET"
        return httpx.Response(200, content=content)

    config = Destination(
        id="dav", kind="webdav", url="https://example.test/space", secret="test"
    )
    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        assert (
            WebDAV(config, http).upload(asset, file, "photos/fixture.jpg")
            == "photos/fixture.jpg"
        )
    assert writes == [content]


def test_remote_path_validation():
    asset = {
        "name": "a ?#.jpg",
        "source": "card",
        "sha256": "abc",
        "imported_at": "2026-01-02T00:00:00+00:00",
    }
    assert remote_path("{year}/{original_filename}", asset) == "2026/a%20_%23.jpg"
    with pytest.raises(ValueError):
        remote_path("../{original_filename}", asset)
    assert Path(asset["name"]).suffix == ".jpg"
