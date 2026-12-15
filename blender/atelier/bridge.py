"""Localhost bridge the Atelier Studio plugin polls for new items (no bpy).

Studio plugins can reach ``localhost`` through HttpService (the same way Rojo works),
but cannot read files from disk or run the FBX importer. Blender therefore publishes
jobs here, and the plugin reports back when it has built the Accessory.

Endpoints (all JSON, bound to 127.0.0.1 only):
  GET  /atelier/v1/ping                 -> {"app": "atelier", "version": "...", "schema": 1}
  GET  /atelier/v1/jobs?status=pending  -> {"jobs": [...]}
  POST /atelier/v1/jobs/<id>/claim      -> marks the job claimed
  POST /atelier/v1/jobs/<id>/result     body {"status": "built"|"failed", "message": "...", "path": "..."}
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from dataclasses import fields
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from .constants import ADDON_VERSION, BRIDGE_API_PREFIX, HANDOFF_SCHEMA_VERSION
from .handoff import STATUSES, Job

MAX_BODY = 64 * 1024


class JobStore:
    """Thread-safe job list, optionally persisted to a JSON file."""

    def __init__(self, path: str | None = None):
        self._lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._path = path
        self._listeners: list[Callable[[Job], None]] = []
        if path and os.path.exists(path):
            self._load()

    def on_change(self, fn: Callable[[Job], None]) -> None:
        self._listeners.append(fn)

    def add(self, job: Job) -> Job:
        with self._lock:
            # A newer job for the same item supersedes older pending ones.
            for other in self._jobs.values():
                if other.name == job.name and other.status == "pending":
                    other.status = "failed"
                    other.message = "Superseded by a newer export"
            self._jobs[job.id] = job
            self._save()
        self._notify(job)
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self, status: str | None = None) -> list[Job]:
        with self._lock:
            jobs = sorted(self._jobs.values(), key=lambda j: j.created_at)
        return [j for j in jobs if status is None or j.status == status]

    def update(self, job_id: str, status: str, message: str = "", result_path: str | None = None) -> Job | None:
        if status not in STATUSES:
            raise ValueError(f"Unknown status {status!r}")
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            job.status = status
            job.message = message[:500]
            if result_path:
                job.result_path = result_path[:500]
            self._save()
        self._notify(job)
        return job

    def clear_finished(self) -> None:
        with self._lock:
            self._jobs = {k: j for k, j in self._jobs.items() if j.status in ("pending", "claimed")}
            self._save()

    def _notify(self, job: Job) -> None:
        for fn in list(self._listeners):
            try:
                fn(job)
            except Exception:  # noqa: BLE001 - listeners must not break the server
                pass

    def _save(self) -> None:
        if not self._path:
            return
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump([vars(j) for j in self._jobs.values()], f, indent=1)
        os.replace(tmp, self._path)

    def _load(self) -> None:
        try:
            with open(self._path, encoding="utf-8") as f:  # type: ignore[arg-type]
                raw = json.load(f)
        except (OSError, json.JSONDecodeError):
            return
        names = {f.name for f in fields(Job)}
        for item in raw:
            job = Job(**{k: v for k, v in item.items() if k in names})
            self._jobs[job.id] = job


def _make_handler(store: JobStore) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "AtelierBridge/" + ".".join(map(str, ADDON_VERSION))

        def log_message(self, *_args: Any) -> None:  # keep Blender's console quiet
            pass

        def _send(self, code: int, payload: Any) -> None:
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _route(self) -> tuple[list[str], dict[str, list[str]]]:
            url = urlparse(self.path)
            if not url.path.startswith(BRIDGE_API_PREFIX):
                return [], {}
            parts = [p for p in url.path[len(BRIDGE_API_PREFIX) :].split("/") if p]
            return parts, parse_qs(url.query)

        def do_GET(self) -> None:  # noqa: N802
            parts, query = self._route()
            if parts == ["ping"]:
                return self._send(
                    200, {"app": "atelier", "version": ".".join(map(str, ADDON_VERSION)), "schema": HANDOFF_SCHEMA_VERSION}
                )
            if parts == ["jobs"]:
                status = (query.get("status") or [None])[0]
                return self._send(200, {"jobs": [j.to_json() for j in store.list(status)]})
            if len(parts) == 2 and parts[0] == "jobs":
                job = store.get(parts[1])
                return self._send(200, job.to_json()) if job else self._send(404, {"error": "not found"})
            self._send(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            parts, _ = self._route()
            if len(parts) != 3 or parts[0] != "jobs" or parts[2] not in ("claim", "result"):
                return self._send(404, {"error": "not found"})
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                return self._send(413, {"error": "body too large"})
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                return self._send(400, {"error": "invalid json"})
            if parts[2] == "claim":
                job = store.update(parts[1], "claimed")
            else:
                status = body.get("status")
                if status not in ("built", "failed"):
                    return self._send(400, {"error": "status must be 'built' or 'failed'"})
                job = store.update(parts[1], status, str(body.get("message", "")), body.get("path"))
            return self._send(200, job.to_json()) if job else self._send(404, {"error": "not found"})

    return Handler


class BridgeServer:
    def __init__(self, store: JobStore, port: int, host: str = "127.0.0.1"):
        self.store = store
        self.port = port
        self.host = host
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._httpd is not None

    def start(self) -> None:
        if self._httpd:
            return
        self._httpd = ThreadingHTTPServer((self.host, self.port), _make_handler(self.store))
        self._httpd.daemon_threads = True
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, name="AtelierBridge", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if not self._httpd:
            return
        self._httpd.shutdown()
        self._httpd.server_close()
        self._httpd = None
        self._thread = None
