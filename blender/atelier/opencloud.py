"""Minimal Roblox Open Cloud Assets API client using only the standard library.

Endpoints follow https://create.roblox.com/docs/cloud/guides/usage-assets:
  POST  /assets/v1/assets            create (multipart: ``request`` JSON + ``fileContent``)
  PATCH /assets/v1/assets/{assetId}  new version (FBX content only)
  GET   /assets/v1/operations/{id}   poll the long-running operation

Roblox's reference add-on (github.com/Roblox/roblox-blender-plugin) does the same
calls through a generated OpenAPI client plus OAuth2; this client authenticates with
an Open Cloud API key (``x-api-key``) so it needs no third-party packages.
No bpy import: unit tested outside Blender.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .constants import ADDON_VERSION, OPEN_CLOUD_ASSETS_URL, OPEN_CLOUD_OPERATIONS_URL

USER_AGENT = "Atelier-Blender/" + ".".join(map(str, ADDON_VERSION))
CONTENT_TYPES = {".fbx": "model/fbx", ".gltf": "model/gltf+json", ".glb": "model/gltf-binary", ".rbxm": "model/x-rbxm"}


class OpenCloudError(Exception):
    def __init__(self, message: str, status: int | None = None, body: str = ""):
        super().__init__(message)
        self.status = status
        self.body = body


@dataclass
class Creator:
    kind: str  # "user" or "group"
    id: int

    def to_json(self) -> dict[str, Any]:
        if self.kind == "group":
            return {"groupId": str(self.id)}
        return {"userId": str(self.id)}


def build_multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]) -> tuple[bytes, str]:
    """Encode ``multipart/form-data``. ``files`` maps field -> (filename, data, content type)."""
    boundary = "----atelier" + uuid.uuid4().hex
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode() + value.encode() + b"\r\n")
    for name, (filename, data, ctype) in files.items():
        safe = filename.replace('"', "_")
        head = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{safe}"\r\nContent-Type: {ctype}\r\n\r\n'
        ).encode()
        parts.append(head + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def content_type_for(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext not in CONTENT_TYPES:
        raise OpenCloudError(f"Unsupported file type {ext!r}")
    return CONTENT_TYPES[ext]


Transport = Callable[[urllib.request.Request, float], tuple[int, bytes]]


def _urllib_transport(req: urllib.request.Request, timeout: float) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https host
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


class OpenCloudClient:
    def __init__(self, api_key: str, transport: Transport | None = None, timeout: float = 60.0):
        if not api_key:
            raise OpenCloudError("No Open Cloud API key set in the Atelier add-on preferences.")
        self._key = api_key
        self._transport = transport or _urllib_transport
        self._timeout = timeout

    # -- low level -----------------------------------------------------------------
    def _request(self, method: str, url: str, body: bytes | None = None, ctype: str | None = None) -> dict[str, Any]:
        headers = {"x-api-key": self._key, "User-Agent": USER_AGENT, "Accept": "application/json"}
        if ctype:
            headers["Content-Type"] = ctype
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        status, raw = self._transport(req, self._timeout)
        text = raw.decode("utf-8", "replace")
        if status >= 400:
            raise OpenCloudError(_error_message(status, text), status, text)
        try:
            return json.loads(text) if text else {}
        except json.JSONDecodeError as e:
            raise OpenCloudError(f"Invalid JSON from Open Cloud: {e}", status, text) from e

    # -- assets --------------------------------------------------------------------
    def create_asset(
        self,
        path: str,
        display_name: str,
        creator: Creator,
        description: str = "Uploaded from Atelier",
        asset_type: str = "Model",
    ) -> dict[str, Any]:
        request = {
            "assetType": asset_type,
            "displayName": display_name[:50],
            "description": description[:1000],
            "creationContext": {"creator": creator.to_json()},
        }
        return self._upload("POST", OPEN_CLOUD_ASSETS_URL, request, path)

    def update_asset(self, asset_id: int, path: str, asset_type: str = "Model") -> dict[str, Any]:
        request = {"assetType": asset_type, "assetId": str(asset_id)}
        return self._upload("PATCH", f"{OPEN_CLOUD_ASSETS_URL}/{int(asset_id)}", request, path)

    def _upload(self, method: str, url: str, request: dict[str, Any], path: str) -> dict[str, Any]:
        with open(path, "rb") as f:
            data = f.read()
        body, ctype = build_multipart(
            {"request": json.dumps(request)},
            {"fileContent": (os.path.basename(path), data, content_type_for(path))},
        )
        return self._request(method, url, body, ctype)

    def get_operation(self, operation: str) -> dict[str, Any]:
        op_id = operation.rsplit("/", 1)[-1]
        return self._request("GET", f"{OPEN_CLOUD_OPERATIONS_URL}/{op_id}")

    def wait_for_operation(
        self,
        operation: dict[str, Any],
        timeout: float = 120.0,
        interval: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> dict[str, Any]:
        """Poll until ``done``; return the operation's ``response`` (the asset)."""
        op = operation
        deadline = time.monotonic() + timeout
        while not op.get("done"):
            if time.monotonic() > deadline:
                raise OpenCloudError("Timed out waiting for Roblox to process the upload.")
            sleep(interval)
            op = self.get_operation(op.get("path") or op.get("operationId") or "")
        if "error" in op:
            err = op["error"]
            raise OpenCloudError(f"Upload failed: {err.get('message') or err}")
        return op.get("response", {})


def asset_id_from_response(response: dict[str, Any]) -> int:
    try:
        return int(response["assetId"])
    except (KeyError, TypeError, ValueError) as e:
        raise OpenCloudError(f"Open Cloud response had no assetId: {response}") from e


def _error_message(status: int, text: str) -> str:
    detail = text
    try:
        data = json.loads(text)
        detail = data.get("message") or data.get("errors") or data.get("title") or text
    except (json.JSONDecodeError, AttributeError):
        pass
    hints = {
        401: "check the API key",
        403: "the API key needs the 'assets' read+write permission for this creator",
        429: "rate limited, try again shortly",
    }
    hint = f" ({hints[status]})" if status in hints else ""
    return f"Open Cloud HTTP {status}{hint}: {str(detail)[:300]}"
