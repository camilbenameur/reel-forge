"""A fake RunPod with no network, for the tests of the RunPod adapter and of everything built on the GPU provider.

Registered as a pytest plugin by tests/conftest.py. Fixtures: fake_runpod, fake_voice."""

from __future__ import annotations

import io
import json
import urllib.error

import pytest

from ...testing import voice_output
from .runpod import RunPodProvider

KEY = "rpa_TESTFAKEKEY0123456789"


class Response:
    def __init__(self, body):
        self._body = json.dumps(body).encode()

    def read(self, n=-1):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeRunPod:
    """Each job goes IN_QUEUE, then IN_PROGRESS, then COMPLETED; `output(function, request)` builds the output."""

    def __init__(self, output, steps=2, http_failures=0, stuck=False, key=KEY, failure_code=503, final_status="COMPLETED"):
        self.output, self.steps, self.http_failures, self.stuck, self.key = output, steps, http_failures, stuck, key
        self.failure_code, self.final_status = failure_code, final_status
        self.jobs: dict[str, dict] = {}
        self.requests: list = []
        self.cancelled: list[str] = []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        assert req.headers["Authorization"] == f"Bearer {self.key}"
        if self.http_failures:
            self.http_failures -= 1
            raise urllib.error.HTTPError(req.full_url, self.failure_code, "busy", {}, io.BytesIO(b"overloaded"))
        path = req.full_url.split("/flash/")[1]
        function = req.headers["X-flash-endpoint"]
        if path == "run":
            request = json.loads(req.data)["input"]["request"]
            jid = f"job-{len(self.jobs)}"
            self.jobs[jid] = {"n": 0, "function": function, "request": request}
            return Response({"id": jid, "status": "IN_QUEUE"})
        if path.startswith("cancel/"):
            self.cancelled.append(path.split("/")[1])
            return Response({"status": "CANCELLED"})
        jid = path.split("/")[1]
        j = self.jobs[jid]
        j["n"] += 1
        if self.stuck or j["n"] <= self.steps:
            return Response({"id": jid, "status": "IN_PROGRESS" if j["n"] > 1 else "IN_QUEUE"})
        return Response({"id": jid, "status": self.final_status, "delayTime": 1500, "executionTime": 4200,
                         "output": self.output(j["function"], j["request"])})


def client(fake, **kw):
    """RunPodProvider wired to `fake`, with a simulated clock (no real waiting)."""
    t = [0.0]

    def clock():
        return t[0]

    def sleep(s):
        t[0] += s

    return RunPodProvider(kw.pop("key", getattr(fake, "key", KEY)), opener=fake, sleep=sleep, clock=clock, **kw)


@pytest.fixture
def fake_runpod(monkeypatch, isolated_env):
    """Install a FakeRunPod (fake voice outputs) and a fake key: every RunPodProvider() created during the test talks to the
    fake, without waiting. `fake_runpod.output` can be replaced; `.requests/.jobs/.cancelled` tell what happened."""
    fake = FakeRunPod(voice_output)
    monkeypatch.setenv("RUNPOD_API_KEY", KEY)
    original = RunPodProvider.__init__

    def init(self, *args, **kw):
        t = [0.0]
        kw.setdefault("opener", fake)
        kw.setdefault("sleep", lambda s: t.__setitem__(0, t[0] + s))
        kw.setdefault("clock", lambda: t[0])
        original(self, *args, **kw)

    monkeypatch.setattr(RunPodProvider, "__init__", init)
    return fake


@pytest.fixture
def fake_voice(fake_runpod):
    """The voice functions return 24 kHz FLACs whose duration is proportional to the word count (SECONDS_PER_WORD)."""
    fake_runpod.output = voice_output
    return fake_runpod


