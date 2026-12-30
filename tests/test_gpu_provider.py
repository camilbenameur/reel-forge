"""The provider-neutral GPU layer: registry, selection by configuration, interface conformance. No network."""

import pytest

from reelforge import costs
from reelforge.gpu import registry
from reelforge.gpu.base import GPUError, GPUProvider, Result
from reelforge.gpu.providers.runpod_fake import KEY, FakeRunPod, client
from reelforge.testing import voice_output


class DoubleProvider:
    """A provider written against the interface only: jobs complete at once, nothing leaves the process."""

    name = "double"

    def __init__(self, journal=None, **kw):
        self.journal, self.jobs, self.cancelled = journal, [], []

    @staticmethod
    def credentials_problem():
        return None

    def submit(self, function, request, *, job_timeout_s=None):
        self.jobs.append((function, request))
        return f"d-{len(self.jobs)}"

    def wait(self, function, job, *, timeout_s=1800.0, t0=None):
        res = Result({"ok": True, "gpu": "double-card"}, job, 0.0, 2.0, 2.0, function)
        if self.journal:
            self.journal(function, res)
        return res

    def cancel(self, function, job):
        self.cancelled.append(job)

    def call(self, function, request, *, timeout_s=1800.0):
        return self.wait(function, self.submit(function, request))

    def call_many(self, function, requests, *, timeout_s=1800.0, on_result=None):
        results = [self.call(function, r) for r in requests]
        for i, res in enumerate(results):
            if on_result:
                on_result(i, res)
        return results

    @staticmethod
    def deploy():
        return 0

    @staticmethod
    def undeploy():
        return 0

    def balance(self):
        return 1.0

    def status_lines(self):
        return ["double: ok"]

    @staticmethod
    def estimate_cost(gpu, compute_s, queue_s=0.0):
        return round(compute_s * 0.001, 5)

    @staticmethod
    def plan_estimate(jobs, segments=0, gpu="?"):
        return jobs * 0.01


@pytest.fixture
def double(monkeypatch):
    monkeypatch.setitem(registry._PROVIDERS, "double", DoubleProvider)
    monkeypatch.setenv(registry.ENV_VAR, "double")
    return DoubleProvider


def test_default_provider_is_the_bundled_adapter(monkeypatch):
    assert registry.provider_name() == "runpod"
    monkeypatch.setenv("RUNPOD_API_KEY", KEY)
    p = registry.create()
    assert p.name == "runpod" and isinstance(p, GPUProvider)


def test_provider_name_is_read_from_configuration(monkeypatch):
    monkeypatch.setenv(registry.ENV_VAR, " RunPod ")
    assert registry.provider_name() == "runpod"
    assert registry.provider_name("other") == "other"


def test_unknown_provider_gives_a_clear_error(monkeypatch):
    monkeypatch.setenv(registry.ENV_VAR, "nowhere")
    for call in (registry.create, registry.provider_class, registry.credentials_problem):
        with pytest.raises(GPUError, match="unknown GPU provider 'nowhere'.*REELFORGE_GPU_PROVIDER.*available: ") as e:
            call()
        assert e.value.fixable


def test_unknown_provider_stops_the_management_cli(monkeypatch):
    from reelforge.gpu import __main__ as cli
    monkeypatch.setenv(registry.ENV_VAR, "nowhere")
    with pytest.raises(SystemExit, match="unknown GPU provider"):
        cli.main(["balance"])


def test_a_registered_provider_is_selected_by_configuration(double):
    p = registry.create(journal=None)
    assert isinstance(p, DoubleProvider) and isinstance(p, GPUProvider)
    assert "double" in registry.names()


def test_methods_called_on_the_class_are_static_in_the_interface():
    import inspect
    for name in ("credentials_problem", "estimate_cost", "deploy", "undeploy"):
        assert isinstance(inspect.getattr_static(GPUProvider, name), staticmethod), name


def test_registration_by_import_path(monkeypatch):
    monkeypatch.setitem(registry._PROVIDERS, "lazy", f"{__name__}:DoubleProvider")
    assert registry.provider_class("lazy") is DoubleProvider


def test_the_pipeline_only_needs_the_interface(double, tmp_path):
    """Voice client, cost journal, CLI and cap all work with a provider that is not the bundled one."""
    from reelforge.gpu import __main__ as cli
    from reelforge.gpu import voice as gv
    vc = gv.VoiceClient(reel_dir=tmp_path)
    assert isinstance(vc.client, DoubleProvider)
    res = vc.client.call("voice", {})
    assert res.compute_s == 2.0
    (line,) = costs.Ledger(costs.gpu_ledger_path()).lines()
    assert line["cost_usd"] == 0.002 and line["gpu"] == "double-card"
    assert cli.main(["balance"]) == 0 and cli.main(["deploy"]) == 0 and cli.main(["stop"]) == 0 and cli.main(["status"]) == 0


def test_voice_provider_probe_asks_the_selected_provider(double, monkeypatch):
    from reelforge import providers
    assert providers.GPUVoice.probe.__name__ == "probe"
    monkeypatch.setattr(DoubleProvider, "credentials_problem", staticmethod(lambda: "double needs DOUBLE_KEY"))
    voice = providers.GPUVoice.__new__(providers.GPUVoice)
    voice._client = None
    with pytest.raises(providers.ProviderError, match="DOUBLE_KEY"):
        voice.probe()


def test_adapter_conforms_and_keeps_the_lifecycle_guarantees():
    fake = FakeRunPod(voice_output, stuck=True)
    p = client(fake)
    assert isinstance(p, GPUProvider)
    with pytest.raises(GPUError, match="cancelled"):
        p.call("voice", {"segments": [{"text": "a"}]}, timeout_s=30)
    assert fake.cancelled == ["job-0"]


def test_every_builtin_provider_declares_its_environment():
    assert registry.env_prefixes()
