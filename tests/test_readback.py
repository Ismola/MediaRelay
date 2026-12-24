import httpx
import pytest
from fastapi import HTTPException

from mediarelay.readback import ReadDestination, destination_url, list_collection


def test_read_listing_scopes_results_to_approved_collection(monkeypatch):
    destination = ReadDestination(
        id="cloud",
        owner="owner@example.test",
        url="https://cloud.example.test/space",
        secret="test",
    )
    xml = b"""<d:multistatus xmlns:d="DAV:">
      <d:response><d:href>/space/photo.jpg</d:href><d:propstat><d:prop>
      <d:getcontentlength>22</d:getcontentlength></d:prop></d:propstat></d:response>
      <d:response><d:href>https://unrelated.test/space/no.jpg</d:href></d:response>
      <d:response><d:href>/space/%2e%2e/private.jpg</d:href></d:response>
    </d:multistatus>"""

    def respond(request):
        assert request.method == "PROPFIND"
        assert request.headers["Depth"] == "1"
        return httpx.Response(207, content=xml)

    monkeypatch.setattr(
        "mediarelay.readback.client_for",
        lambda config: httpx.Client(transport=httpx.MockTransport(respond)),
    )
    assert [item["path"] for item in list_collection(destination, "")] == ["photo.jpg"]
    with pytest.raises(HTTPException):
        destination_url(destination, "../private.jpg")
