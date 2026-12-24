import base64
import hashlib
import re
from datetime import datetime
from pathlib import PurePosixPath
from typing import Protocol
from urllib.parse import quote, urlsplit

import httpx

CHUNK = 256 * 1024
VARIABLE = re.compile(r"\{([a-z_]+)\}")


class TransferError(Exception):
    def __init__(self, code, retryable=True):
        self.code = code
        self.retryable = retryable
        super().__init__(code)


class Connector(Protocol):
    def upload(self, asset, file, target) -> str: ...


def endpoint(value, *, allow_http=False):
    parsed = urlsplit(value)
    schemes = {"https", "http"} if allow_http else {"https"}
    if (
        parsed.scheme not in schemes
        or not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "use an HTTPS endpoint without embedded credentials or query parameters"
        )
    _ = parsed.port
    return value.rstrip("/")


def remote_path(template, asset):
    date = datetime.fromisoformat(asset["imported_at"])
    substitutions = {
        "year": f"{date.year:04}",
        "month": f"{date.month:02}",
        "day": f"{date.day:02}",
        "date": date.date().isoformat(),
        "import_date": date.date().isoformat(),
        "device_id": asset.get("device_id", "edge"),
        "original_filename": asset["name"],
        "extension": PurePosixPath(asset["name"]).suffix.lstrip("."),
        "checksum": asset["sha256"],
        "source": asset["source"],
    }

    def replace(match):
        if match[1] not in substitutions:
            raise ValueError("unknown template variable")
        return re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", substitutions[match[1]])

    expanded = VARIABLE.sub(replace, template.strip("/"))
    parts = expanded.split("/")
    if (
        not all(parts)
        or any(part in {".", ".."} or len(part.encode()) > 255 for part in parts)
        or any(character in expanded for character in "{}\\")
        or len(expanded.encode()) > 1024
    ):
        raise ValueError("invalid destination path")
    return "/".join(quote(part, safe="") for part in parts)


def check(response, accepted):
    status = response.status_code
    if status in accepted:
        return
    if status in {401, 403}:
        raise TransferError("destination_auth", False)
    if status in {400, 405, 412, 413, 415, 422}:
        raise TransferError(f"destination_http_{status}", False)
    raise TransferError(f"destination_http_{status}")


class WebDAV:
    def __init__(self, config, client):
        self.client = client
        self.url = config.url.rstrip("/")
        self.mode = config.mode

    def _verify(self, url, asset):
        with self.client.stream(
            "GET", url, headers={"Accept-Encoding": "identity"}
        ) as response:
            check(response, {200})
            total = 0
            checksum = hashlib.sha256()
            for chunk in response.iter_bytes(CHUNK):
                total += len(chunk)
                if total > asset["size"]:
                    raise TransferError("remote_conflict", False)
                checksum.update(chunk)
            if total != asset["size"] or checksum.hexdigest() != asset["sha256"]:
                raise TransferError("remote_conflict", False)

    def upload(self, asset, file, target):
        url = self.url
        segments = target.split("/")
        for segment in segments[:-1]:
            url += "/" + segment
            response = self.client.request("MKCOL", url)
            check(response, {200, 201, 204, 405})
        url += "/" + segments[-1]
        with file.open("rb") as stream:
            response = self.client.put(
                url,
                content=iter(lambda: stream.read(CHUNK), b""),
                headers={
                    "If-None-Match": "*",
                    "Content-Length": str(asset["size"]),
                    "Content-Type": "application/octet-stream",
                },
            )
        if response.status_code == 412 and self.mode == "PUSH_WITH_VERIFICATION":
            self._verify(url, asset)
        else:
            check(response, {200, 201, 204})
            if self.mode == "PUSH_WITH_VERIFICATION":
                self._verify(url, asset)
        return target


class Immich:
    def __init__(self, config, client):
        self.client = client
        self.url = config.url.rstrip("/")
        self.mode = config.mode

    def upload(self, asset, file, target):
        with file.open("rb") as stream:
            response = self.client.post(
                self.url + "/assets",
                headers={"x-immich-checksum": asset["sha1"]},
                data={
                    "deviceAssetId": asset["sha256"],
                    "deviceId": asset["device_id"],
                    "fileCreatedAt": asset["imported_at"],
                    "fileModifiedAt": asset["imported_at"],
                },
                files={
                    "assetData": (asset["name"], stream, "application/octet-stream")
                },
            )
        check(response, {200, 201})
        remote = response.json()["id"]
        if not re.fullmatch(r"[a-fA-F0-9-]{36}", remote):
            raise TransferError("invalid_remote_reference", False)
        if self.mode == "PUSH_WITH_VERIFICATION":
            metadata = self.client.get(self.url + "/assets/" + remote)
            check(metadata, {200})
            expected = base64.b64encode(bytes.fromhex(asset["sha1"])).decode()
            if metadata.json().get("checksum") != expected:
                raise TransferError("remote_conflict", False)
        return remote


CONNECTORS = {"opencloud": WebDAV, "webdav": WebDAV, "immich": Immich}


def upload(config, asset, file, target):
    secret = config.secret.get_secret_value()
    headers = {"x-api-key": secret} if config.kind == "immich" else {}
    auth = (
        (config.username, secret)
        if config.username and config.kind != "immich"
        else None
    )
    if not auth and config.kind != "immich":
        headers["Authorization"] = "Bearer " + secret
    try:
        with httpx.Client(
            timeout=config.timeout_seconds,
            headers=headers,
            auth=auth,
            trust_env=False,
        ) as client:
            return CONNECTORS[config.kind](config, client).upload(asset, file, target)
    except httpx.RequestError as exc:
        raise TransferError("destination_unavailable") from exc
    except (ValueError, KeyError) as exc:
        raise TransferError("invalid_destination_response") from exc
