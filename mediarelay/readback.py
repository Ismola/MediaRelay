"""Opt-in, operator-configured WebDAV catalog and streaming downloads."""

import os
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree

import httpx
from fastapi import HTTPException
from pydantic import Field, SecretStr, TypeAdapter
from starlette.background import BackgroundTask
from starlette.responses import StreamingResponse

from .connectors import CHUNK, endpoint
from .contracts import Contract, Identifier

DAV = "{DAV:}"
MAX_LISTING = 1_048_576


class ReadDestination(Contract):
    id: Identifier
    owner: str = Field(max_length=254)
    url: str = Field(max_length=1024)
    username: str = Field(default="", max_length=256)
    secret: SecretStr


def destinations(owner):
    config = os.environ.get("MEDIARELAY_READ_CONFIG")
    if not config:
        return []
    entries = TypeAdapter(list[ReadDestination]).validate_json(
        Path(config).read_bytes()
    )
    return [entry for entry in entries if entry.owner.strip().lower() == owner]


def get_destination(owner, identifier):
    match = next(
        (entry for entry in destinations(owner) if entry.id == identifier), None
    )
    if not match:
        raise HTTPException(404, "Read destination unavailable")
    return match


def validated_path(value):
    if not value:
        return []
    parts = value.split("/")
    if len(parts) > 24 or any(
        not part
        or part in {".", ".."}
        or len(part.encode()) > 255
        or "\\" in part
        or any(ord(char) < 32 or ord(char) == 127 for char in part)
        for part in parts
    ):
        raise HTTPException(422, "Invalid remote path")
    return parts


def destination_url(config, path):
    return (
        endpoint(config.url)
        + "/"
        + "/".join(quote(part, safe="") for part in validated_path(path))
    )


def client_for(config):
    secret = config.secret.get_secret_value()
    auth = (config.username, secret) if config.username else None
    headers = {"Accept-Encoding": "identity"}
    if not auth:
        headers["Authorization"] = "Bearer " + secret
    return httpx.Client(auth=auth, headers=headers, timeout=20, trust_env=False)


def href_path(base, href):
    root, resource = urlsplit(base), urlsplit(href)
    if resource.netloc and (resource.scheme, resource.netloc) != (
        root.scheme,
        root.netloc,
    ):
        return None
    if not resource.path.startswith("/"):
        return None
    scoped = unquote(root.path).rstrip("/") + "/"
    target = unquote(resource.path).rstrip("/")
    if target.startswith(scoped):
        relative = target[len(scoped) :]
        if validated_path(relative):
            return relative
    return None


def list_collection(config, path):
    url = destination_url(config, path).rstrip("/") + "/"
    body = (
        b'<d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/>'
        b"<d:getcontentlength/><d:getlastmodified/></d:prop></d:propfind>"
    )
    try:
        with (
            client_for(config) as client,
            client.stream(
                "PROPFIND", url, headers={"Depth": "1"}, content=body
            ) as response,
        ):
            if response.status_code != 207:
                raise HTTPException(502, "Remote listing unavailable")
            listing = bytearray()
            for chunk in response.iter_bytes(CHUNK):
                listing.extend(chunk)
                if len(listing) > MAX_LISTING:
                    raise HTTPException(
                        502, "Remote listing exceeds the configured limit"
                    )
        if b"<!" in listing:
            raise HTTPException(502, "Unsupported remote listing")
        document = ElementTree.fromstring(listing)
    except (httpx.RequestError, ElementTree.ParseError) as exc:
        raise HTTPException(502, "Remote listing unavailable") from exc
    entries = []
    for item in document.findall(DAV + "response"):
        href = item.findtext(DAV + "href", "")
        try:
            relative = href_path(config.url, href)
        except HTTPException:
            continue
        if not relative or relative == path:
            continue
        prop = item.find(f"{DAV}propstat/{DAV}prop")
        if prop is None:
            continue
        entries.append(
            {
                "path": relative,
                "name": relative.rsplit("/", 1)[-1],
                "folder": prop.find(f"{DAV}resourcetype/{DAV}collection") is not None,
                "size": prop.findtext(DAV + "getcontentlength"),
                "modified": prop.findtext(DAV + "getlastmodified"),
            }
        )
    return entries[:500]


def download_remote(config, path):
    if not path:
        raise HTTPException(422, "A file path is required")
    url = destination_url(config, path)
    client = client_for(config)
    try:
        request = client.build_request("GET", url)
        response = client.send(request, stream=True)
    except httpx.RequestError as exc:
        client.close()
        raise HTTPException(502, "Remote transfer unavailable") from exc
    if response.status_code != 200:
        response.close()
        client.close()
        raise HTTPException(502, "Remote transfer unavailable")

    def close():
        response.close()
        client.close()

    def blocks():
        try:
            yield from response.iter_raw(CHUNK)
        finally:
            close()

    filename = quote(path.rsplit("/", 1)[-1], safe="")
    return StreamingResponse(
        blocks(),
        background=BackgroundTask(close),
        media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )
