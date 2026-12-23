"""The contract between the pipeline and a serverless GPU provider.

The pipeline (voice, long-form, CLI) only talks to ``GPUProvider``. A provider turns "run this function with this request" into
jobs on some serverless GPU platform: submit, track, cancel, deploy, and tell what it costs. Providers live in
``reelforge/gpu/providers/`` and are chosen by ``REELFORGE_GPU_PROVIDER`` (see ``registry``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol, runtime_checkable

from ..secrets import redact


class GPUError(RuntimeError):
    """A GPU call failed. `fixable`: the request is wrong (retrying is pointless); `job`: the provider's job id."""

    def __init__(self, message: str, *, fixable: bool = False, job: str | None = None, status: int | None = None):
        super().__init__(redact(message))
        self.fixable, self.job, self.status = fixable, job, status


@dataclass
class Result:
    """Output of a GPU function and what the provider says about it (waiting time, billed compute time)."""

    output: dict[str, Any]
    job: str
    queue_s: float                # queue + cold start
    compute_s: float              # execution of the function
    total_s: float                # measured client side, upload and download included
    function: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


Journal = Callable[[str, Result], None]


@runtime_checkable
class GPUProvider(Protocol):
    """What a serverless GPU provider must offer. ``name`` is the value of ``REELFORGE_GPU_PROVIDER``.

    Job lifecycle guarantees every implementation must keep (the daily spend cap relies on them):
    - a job that times out, whose polling fails, or that is interrupted is cancelled before the error is raised;
    - every job that ends (completed, failed, timed out, cancelled) is passed to the ``journal`` callable once;
    - a submission is never repeated when the job may already exist."""

    name: str

    # --- jobs ---
    def submit(self, function: str, request: dict[str, Any], *, job_timeout_s: int | None = None) -> str:
        """Start a job of `function`; return its id."""

    def wait(self, function: str, job: str, *, timeout_s: float = 1800.0, t0: float | None = None) -> Result:
        """Track the job until it ends; raise ``GPUError`` if it failed or timed out (after cancelling it)."""

    def cancel(self, function: str, job: str) -> None:
        """Stop a job; never raises."""

    def call(self, function: str, request: dict[str, Any], *, timeout_s: float = 1800.0) -> Result:
        """``submit`` then ``wait``."""

    def call_many(self, function: str, requests: list[dict[str, Any]], *, timeout_s: float = 1800.0) -> list[Result]:
        """Submit every request at once, then wait for each; order kept; the jobs still running are cancelled on failure."""

    @staticmethod
    def credentials_problem() -> str | None:
        """None when the credentials are available, else a message saying how to provide them."""

    # --- management (``python -m reelforge.gpu``); `deploy` and `undeploy` are static: they need no credentials to be built ---
    @staticmethod
    def deploy() -> int:
        """Publish the worker code; starts no GPU. Returns a process exit code."""

    @staticmethod
    def undeploy() -> int:
        """Remove what ``deploy`` published. Returns a process exit code."""

    def balance(self) -> float:
        """Account balance in USD."""

    def status_lines(self) -> list[str]:
        """Human-readable lines: balance, running workers, forgotten resources."""

    # --- cost (`estimate_cost` is static: the cost journal calls it on the class) ---
    @staticmethod
    def estimate_cost(gpu: str, compute_s: float) -> float:
        """Estimated cost in USD of a job that computed for `compute_s` on card `gpu` (billing overheads included)."""

    def plan_estimate(self, jobs: int, segments: int = 0, gpu: str = "?") -> float:
        """Cautious cost in USD of `jobs` jobs carrying `segments` segments, to refuse a call before submitting it."""
