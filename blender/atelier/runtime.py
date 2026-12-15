"""Process-wide state: the Studio bridge server and background upload workers."""

from __future__ import annotations

import os
import queue
import threading

import bpy

from . import paths
from .bridge import BridgeServer, JobStore
from .handoff import Job
from .opencloud import Creator, OpenCloudClient, OpenCloudError, asset_id_from_response

_store: JobStore | None = None
_server: BridgeServer | None = None
_results: queue.Queue[tuple[str, str, str]] = queue.Queue()  # (collection name, kind, payload)
_active_uploads: set[str] = set()


def store() -> JobStore:
    global _store
    if _store is None:
        _store = JobStore(os.path.join(paths.cache_dir(), "bridge_jobs.json"))
        _store.on_change(
            lambda job: _results.put((job.name, "job", job.status + ("" if not job.message else f": {job.message}")))
        )
    return _store


def server() -> BridgeServer | None:
    return _server


def start_bridge(port: int) -> BridgeServer:
    global _server
    if _server and _server.running:
        return _server
    _server = BridgeServer(store(), port)
    _server.start()
    return _server


def stop_bridge() -> None:
    global _server
    if _server:
        _server.stop()
    _server = None


def submit_job(job: Job) -> Job:
    return store().add(job)


# -- uploads -------------------------------------------------------------------------
def is_uploading(name: str) -> bool:
    return name in _active_uploads


def start_upload(name: str, path: str, api_key: str, creator: Creator, asset_id: int | None, then_send: Job | None) -> None:
    """Upload on a worker thread; results are applied on the main thread by a timer."""
    _active_uploads.add(name)

    def work():
        try:
            client = OpenCloudClient(api_key)
            if asset_id:
                op = client.update_asset(asset_id, path)
            else:
                op = client.create_asset(path, name, creator)
            response = client.wait_for_operation(op)
            new_id = asset_id or asset_id_from_response(response)
            _results.put((name, "uploaded", str(new_id)))
            if then_send is not None:
                then_send.asset_id = int(new_id)
                submit_job(then_send)
        except OpenCloudError as e:
            _results.put((name, "error", str(e)))
        except Exception as e:  # noqa: BLE001 - surface anything to the UI
            _results.put((name, "error", f"{type(e).__name__}: {e}"))
        finally:
            _active_uploads.discard(name)

    threading.Thread(target=work, name=f"AtelierUpload:{name}", daemon=True).start()
    if not bpy.app.timers.is_registered(_drain):
        bpy.app.timers.register(_drain, first_interval=0.5)


def _drain():
    changed = False
    while True:
        try:
            name, kind, payload = _results.get_nowait()
        except queue.Empty:
            break
        coll = bpy.data.collections.get(name)
        if coll is None or not coll.atelier.is_item:
            continue
        if kind == "uploaded":
            coll.atelier.asset_id = payload
            coll.atelier.status = f"Uploaded as asset {payload}"
        elif kind == "error":
            coll.atelier.status = payload
        elif kind == "job":
            coll.atelier.status = f"Studio: {payload}"
        changed = True
    if changed:
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
    return 0.5


def ensure_drain_timer() -> None:
    if not bpy.app.timers.is_registered(_drain):
        bpy.app.timers.register(_drain, first_interval=0.5, persistent=True)


def shutdown() -> None:
    stop_bridge()
    if bpy.app.timers.is_registered(_drain):
        bpy.app.timers.unregister(_drain)
