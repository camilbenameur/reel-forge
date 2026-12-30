"""The voice worker module, loaded with a fake RunPod SDK and a fake model (no GPU, no network)."""

import base64
import importlib.util
import sys
import tempfile
import types
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "workers" / "voice" / "app.py"


class _App:
    def __init__(self, name):
        self.name = name

    def queue(self, **options):
        return lambda function: function


@pytest.fixture
def worker(monkeypatch):
    sdk = types.SimpleNamespace(App=_App, Model=lambda name: name, local_entrypoint=lambda function: function)
    monkeypatch.setitem(sys.modules, "runpod", sdk)
    spec = importlib.util.spec_from_file_location("voice_worker_app", APP)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_reference_excerpt_is_deleted_when_the_model_fails(worker, reference_voice, tmp_path, monkeypatch):
    temp = tmp_path / "worker-temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    seen = []

    class Model:
        def create_voice_clone_prompt(self, ref_audio, **options):
            seen.append(Path(ref_audio).is_file())
            raise RuntimeError("CUDA out of memory")
    monkeypatch.setattr(worker, "_qwen", lambda key, model: Model())
    audio = base64.b64encode((reference_voice / "reference.wav").read_bytes()).decode()
    result = worker.voice({"reference": {"audio_b64": audio, "text": "This is the reference sentence."}, "language": "en",
                           "segments": [{"text": "Hello."}]})
    assert result["ok"] is False and "CUDA out of memory" in result["error"]
    assert seen == [True] and list(temp.iterdir()) == []
