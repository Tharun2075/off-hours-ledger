import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

FIX = Path(__file__).parent / "fixtures"
FAKE_KEY = "test-key-0000-not-real"


def load(name):
    return json.loads((FIX / name).read_text())


class Replay:
    """httpx transport that replays recorded bodies per endpoint path, in order."""

    def __init__(self, script):
        # script: {path: [(status, fixture_name), ...]}; the last entry repeats.
        self.script = {k: list(v) for k, v in script.items()}
        self.calls = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        queue = self.script[request.url.path]
        status, name = queue.pop(0) if len(queue) > 1 else queue[0]
        return httpx.Response(status, json=load(name))

    def paths(self):
        return [c.url.path for c in self.calls]


@pytest.fixture
def now():
    return datetime(2025, 12, 6, 12, 0, 5, tzinfo=timezone.utc)  # a Saturday


@pytest.fixture
def data_dir(tmp_path):
    return tmp_path / "data"
