import json
import urllib.request

import pytest

from atelier.bridge import BridgeServer, JobStore
from atelier.handoff import Job


def job(name="Hoodie"):
    return Job(
        name=name, kind="layered", accessory_type="Jacket", attachment="BodyFrontAttachment", body_type="Rthro", asset_id=1
    )


@pytest.fixture
def server(tmp_path):
    store = JobStore(str(tmp_path / "jobs.json"))
    srv = BridgeServer(store, port=0)
    srv.start()
    yield srv
    srv.stop()


def call(srv, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{srv.port}/atelier/v1{path}", data=data, method=method)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_ping(server):
    status, data = call(server, "GET", "/ping")
    assert status == 200 and data["app"] == "atelier"


def test_job_lifecycle(server):
    j = server.store.add(job())
    status, data = call(server, "GET", "/jobs?status=pending")
    assert [x["id"] for x in data["jobs"]] == [j.id]
    assert call(server, "POST", f"/jobs/{j.id}/claim", {})[1]["status"] == "claimed"
    assert call(server, "GET", "/jobs?status=pending")[1]["jobs"] == []
    status, data = call(server, "POST", f"/jobs/{j.id}/result", {"status": "built", "message": "ok", "path": "Workspace.Hoodie"})
    assert status == 200 and data["status"] == "built" and data["resultPath"] == "Workspace.Hoodie"


def test_bad_result_status(server):
    j = server.store.add(job())
    assert call(server, "POST", f"/jobs/{j.id}/result", {"status": "pending"})[0] == 400


def test_unknown_job(server):
    assert call(server, "POST", "/jobs/nope/claim", {})[0] == 404
    assert call(server, "GET", "/nope")[0] == 404


def test_newer_job_supersedes_pending(tmp_path):
    store = JobStore()
    a = store.add(job())
    b = store.add(job())
    assert store.get(a.id).status == "failed"
    assert store.get(b.id).status == "pending"


def test_persistence(tmp_path):
    path = str(tmp_path / "jobs.json")
    j = JobStore(path).add(job())
    assert JobStore(path).get(j.id).name == "Hoodie"


def test_listener_called():
    store = JobStore()
    seen = []
    store.on_change(seen.append)
    store.add(job())
    assert len(seen) == 1
