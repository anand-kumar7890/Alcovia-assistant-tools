import os
import tempfile

os.environ.setdefault("ALCOVIA_LOG_PATH", os.path.join(tempfile.mkdtemp(), "actions_log.jsonl"))

import json  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.store import LOG_PATH  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture(autouse=True)
def clean_state(client):
    client.post("/reset")
    yield


@pytest.fixture(scope="session")
def client():
    return TestClient(app)


@pytest.fixture
def call(client):
    def _call(tool, caller, role, **args):
        r = client.post(f"/tools/{tool}", json={"caller_id": caller, "role": role, "args": args})
        assert r.status_code == 200
        return r.json()
    return _call


@pytest.fixture
def log_lines():
    return lambda: [json.loads(x) for x in LOG_PATH.read_text().splitlines() if x.strip()]


def raw(name):
    return json.loads((DATA / f"{name}.json").read_text())
