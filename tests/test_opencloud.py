import json

import pytest

from atelier.opencloud import Creator, OpenCloudClient, OpenCloudError, asset_id_from_response, build_multipart


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, req, timeout):
        self.requests.append(req)
        status, payload = self.responses.pop(0)
        return status, json.dumps(payload).encode()


def test_multipart_contains_fields(tmp_path):
    body, ctype = build_multipart({"request": '{"a":1}'}, {"fileContent": ("x.fbx", b"DATA", "model/fbx")})
    boundary = ctype.split("boundary=")[1]
    assert body.startswith(f"--{boundary}".encode())
    assert b'name="request"' in body and b'{"a":1}' in body
    assert b'filename="x.fbx"' in body and b"Content-Type: model/fbx" in body and b"DATA" in body
    assert body.endswith(f"--{boundary}--\r\n".encode())


def test_create_and_wait(tmp_path):
    f = tmp_path / "Hoodie.fbx"
    f.write_bytes(b"fbx")
    t = FakeTransport(
        [
            (200, {"path": "operations/abc", "done": False}),
            (200, {"path": "operations/abc", "done": True, "response": {"assetId": "987"}}),
        ]
    )
    c = OpenCloudClient("KEY", transport=t)
    op = c.create_asset(str(f), "Hoodie", Creator("user", 5))
    resp = c.wait_for_operation(op, sleep=lambda _s: None)
    assert asset_id_from_response(resp) == 987
    first = t.requests[0]
    assert first.get_method() == "POST"
    assert first.get_header("X-api-key") == "KEY"
    assert b'"userId": "5"' in first.data
    assert b'"assetType": "Model"' in first.data
    assert t.requests[1].full_url.endswith("/operations/abc")


def test_update_uses_patch(tmp_path):
    f = tmp_path / "Hoodie.fbx"
    f.write_bytes(b"fbx")
    t = FakeTransport([(200, {"path": "operations/x", "done": True, "response": {"assetId": "1"}})])
    OpenCloudClient("KEY", transport=t).update_asset(1, str(f))
    assert t.requests[0].get_method() == "PATCH"
    assert t.requests[0].full_url.endswith("/assets/1")


def test_group_creator():
    assert Creator("group", 7).to_json() == {"groupId": "7"}


def test_http_error_has_hint(tmp_path):
    f = tmp_path / "a.fbx"
    f.write_bytes(b"x")
    t = FakeTransport([(403, {"message": "Forbidden"})])
    with pytest.raises(OpenCloudError, match="permission"):
        OpenCloudClient("KEY", transport=t).create_asset(str(f), "a", Creator("user", 1))


def test_operation_error():
    t = FakeTransport([])
    with pytest.raises(OpenCloudError, match="Upload failed"):
        OpenCloudClient("KEY", transport=t).wait_for_operation({"done": True, "error": {"message": "moderated"}})


def test_requires_key():
    with pytest.raises(OpenCloudError):
        OpenCloudClient("")


def test_unsupported_extension(tmp_path):
    f = tmp_path / "a.obj"
    f.write_bytes(b"x")
    with pytest.raises(OpenCloudError):
        OpenCloudClient("K", transport=FakeTransport([])).create_asset(str(f), "a", Creator("user", 1))
