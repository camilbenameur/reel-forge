"""RunPod serverless adapter (provider name ``runpod``): HTTP client, deployment, balance and prices.

The functions are the RunPod app "reelforge-voice", deployed by `python -m reelforge.gpu deploy`.

Standard library only: the pipeline needs neither the RunPod SDK nor torch. The SDK is only used to deploy (workers/).

Routing: RunPod resolves the endpoint of a deployed function from three headers (application, environment, function name)
on the fixed id "flash"; no endpoint id is stored here.

    POST {base}/flash/run            {"input": {"request": {...}}}   -> {"id": job, "status": "IN_QUEUE"}
    GET  {base}/flash/status/{job}                                   -> {"status", "output", "delayTime", "executionTime"}
    POST {base}/flash/cancel/{job}

Guarantees:
- a job that exceeds its time limit, or whose polling fails, or that is interrupted (Ctrl-C, SIGTERM through the CLI), is
  CANCELLED before the error is raised; if RunPod does not confirm, it is journaled as CANCEL_FAILED, charged up to the
  execution time limit, and a warning gives its id: it may still be billing;
- every job that ends (completed, failed, timed out, cancelled) is journaled, with an estimate when RunPod gave no timing; its
  id and planned cost are journaled as soon as it is submitted, for the case where the process is killed;
- transient errors (network, 429, 5xx) are retried with growing waits; errors in the request itself are never retried. A
  submission (POST /run) is NOT retried after a 5xx or a timeout, since the job may exist already (a duplicate would be billed
  and never cancelled): only 429 and connection refusals, where the job cannot have been created, are retried;
- the key only ever leaves in the Authorization header; every error message goes through `secrets.redact`.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import socket
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from ... import costs, secrets
from ..base import GPUError, Journal, OnResult, Result, planned_takes

ROOT = Path(__file__).resolve().parents[3]
WORKER_DIR = ROOT / "workers" / "voice"
EXCLUDED = ["sox"]          # package without a Linux wheel, see EXCLUDED_FROM_DEPLOYMENT in workers/voice/app.py
GRAPHQL_URL = "https://api.runpod.io/graphql"
DEFAULT_BASE = "https://api.runpod.ai/v2"
DEFAULT_ENV = "default"
# RunPod application of each function. REELFORGE_GPU_APP_<FUNCTION> overrides one (trials on a copy).
APPS = {"voice": "reelforge-voice", "voice_design": "reelforge-voice"}
FINAL = {"COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"}
TRANSIENT = {408, 425, 429, 500, 502, 503, 504}
HTTP_ATTEMPTS = 5
POLL_ATTEMPTS = 8                  # 106.5 s of waits, not 22.5 s: the job is already paid for, a network cut must not lose it
EXECUTION_TIMEOUT_S = 900.0        # execution_timeout_ms of the functions in workers/voice/app.py

log = logging.getLogger("reelforge.gpu")


class RunPodProvider:
    name = "runpod"
    ENV_PREFIXES = ("RUNPOD_",)

    def __init__(self, key: str | None = None, *, apps: dict[str, str] | None = None, environment: str | None = None,
                 base: str | None = None, opener: Callable[..., Any] = urllib.request.urlopen,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 journal: Journal | None = None):
        self._key = (key or os.environ.get("RUNPOD_API_KEY") or "").strip()
        problem = None if self._key else self.credentials_problem()
        if problem:
            raise GPUError(problem, fixable=True)
        self.apps = {**APPS, **(apps or {})}
        self.environment = environment or os.environ.get("REELFORGE_GPU_ENV") or DEFAULT_ENV
        self.base = (base or os.environ.get("RUNPOD_ENDPOINT_BASE_URL") or DEFAULT_BASE).rstrip("/")
        self._open, self._sleep, self._clock = opener, sleep, clock
        self._journal = journal
        self._settled: set[str] = set()       # jobs that ended or were cancelled: journaled once, cancelled once
        self._late: dict[str, Result] = {}    # jobs found completed when they were about to be cancelled

    @staticmethod
    def credentials_problem() -> str | None:
        if (os.environ.get("RUNPOD_API_KEY") or "").strip():
            return None
        return ("RUNPOD_API_KEY is missing: put it in ~/.config/reelforge/secrets.env (mode 600) "
                "or in the repository .env")

    # --- HTTP -------------------------------------------------------------------------------------------------------------

    def app_of(self, function: str) -> str:
        return os.environ.get(f"REELFORGE_GPU_APP_{function.upper()}") or self.apps.get(function) or function

    def _headers(self, function: str) -> dict[str, str]:
        return {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "reelforge/1",
                "Authorization": f"Bearer {self._key}", "X-Flash-App": self.app_of(function),
                "X-Flash-Environment": self.environment, "X-Flash-Endpoint": function}

    @staticmethod
    def _never_created(exc: BaseException) -> bool:
        """True if the request cannot have reached RunPod (connection refused, DNS failure): a submission may be repeated."""
        reason = getattr(exc, "reason", exc)
        return isinstance(reason, (ConnectionRefusedError, socket.gaierror))

    def _http(self, method: str, path: str, function: str, body: Any = None, timeout: float = 60.0, *,
              safe_to_repeat: bool = True, attempts: int = HTTP_ATTEMPTS) -> dict[str, Any]:
        """`safe_to_repeat=False` (job submission): retry only when the job cannot have been created."""
        data = None if body is None else json.dumps(body).encode("utf-8")
        last: GPUError | None = None
        for attempt in range(attempts):
            req = urllib.request.Request(f"{self.base}/flash/{path}", data=data, method=method,
                                         headers=self._headers(function))
            try:
                with self._open(req, timeout=timeout) as r:
                    raw = r.read()
                return json.loads(raw.decode("utf-8") or "{}")
            except urllib.error.HTTPError as exc:
                try:
                    detail = exc.read(400).decode("utf-8", "replace").strip()
                except (OSError, http.client.HTTPException):
                    detail = "(unreadable body)"
                last = GPUError(f"RunPod {method} {path.split('/')[0]}: HTTP {exc.code} {detail}", status=exc.code,
                                fixable=exc.code in (400, 401, 403, 404, 413, 422))
                if exc.code not in TRANSIENT or (not safe_to_repeat and exc.code != 429):
                    raise last from None
            except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError, json.JSONDecodeError,
                    UnicodeDecodeError) as exc:
                last = GPUError(f"RunPod unreachable ({type(exc).__name__}: {exc})")
                if not safe_to_repeat and not self._never_created(exc):
                    raise last from None
            if attempt < attempts - 1:
                self._sleep(min(30.0, 1.5 * 2 ** attempt))
        assert last is not None
        raise last

    # --- management (RunPod SDK `rp` command and GraphQL API) ---------------------------------------------------------------

    @staticmethod
    def deploy() -> int:
        print(f"-> deploying {APPS['voice']} ({WORKER_DIR})")
        cmd = [_rp(), "flash", "deploy", "--python-version", "3.12"]
        if EXCLUDED:
            cmd += ["--exclude", ",".join(EXCLUDED)]
        return subprocess.call(cmd, cwd=WORKER_DIR)

    @staticmethod
    def undeploy() -> int:
        print(f"-> removing {APPS['voice']}")
        return subprocess.call([_rp(), "flash", "undeploy", "--app", APPS["voice"]], cwd=WORKER_DIR)

    def balance(self) -> float:
        return float(_graphql("query { myself { clientBalance } }")["myself"]["clientBalance"])

    def status_lines(self) -> list[str]:
        d = _graphql("query { myself { clientBalance currentSpendPerHr endpoints { id name workersMin workersMax "
                     "idleTimeout gpuIds } pods { id name desiredStatus costPerHr } } }")["myself"]
        lines = [f"balance: {d['clientBalance']:.2f} USD   current spend: {d['currentSpendPerHr']:.3f} USD/h",
                 f"estimated GPU spend today: {costs.gpu_spend_today():.3f} USD (cap {costs.daily_cap():.2f} USD)"]
        for e in d.get("endpoints") or []:
            lines.append(f"  endpoint {e['name']:<40} workers {e['workersMin']}..{e['workersMax']}  "
                         f"idle {e['idleTimeout']} s  {e['gpuIds']}")
        pods = d.get("pods") or []
        for p in pods:
            lines.append(f"  WARNING pod {p['name']} ({p['id']}) {p['desiredStatus']} at {p['costPerHr']} USD/h: delete it "
                         "if it was forgotten")
        if d["currentSpendPerHr"] and d["currentSpendPerHr"] > 0 and not pods:
            lines.append("  serverless workers are running right now (they stop by themselves after the idle timeout)")
        return lines

    # --- cost ---------------------------------------------------------------------------------------------------------------

    @staticmethod
    def estimate_cost(gpu: str, compute_s: float, queue_s: float = 0.0) -> float:
        return job_cost(gpu, compute_s, queue_s)

    @staticmethod
    def plan_estimate(jobs: int, segments: int = 0, gpu: str = "?") -> float:
        return plan_estimate(jobs, segments, gpu)

    # --- jobs -------------------------------------------------------------------------------------------------------------

    def submit(self, function: str, request: dict[str, Any], *, job_timeout_s: int | None = None) -> str:
        body: dict[str, Any] = {"input": {"request": request}}
        if job_timeout_s:
            body["policy"] = {"executionTimeout": int(job_timeout_s * 1000)}
        rep = self._http("POST", "run", function, body, timeout=120.0, safe_to_repeat=False)
        job = rep.get("id")
        if not job:
            raise GPUError(f"RunPod returned no job id for {function}: {str(rep)[:300]}")
        submitted = getattr(self._journal, "submitted", None)
        if submitted is not None:
            texts = [s.get("text") or "" for s in request.get("segments") or []]
            texts = texts or [request.get("text") or ""] * len(request.get("seeds") or [0])
            submitted(function, job, self.plan_estimate(1, planned_takes(texts)))
        return job

    def cancel(self, function: str, job: str) -> bool:
        """False if RunPod did not confirm: the job may still be running and billing."""
        try:
            self._http("POST", f"cancel/{job}", function, {}, timeout=30.0)
        except GPUError:
            return False
        return True

    def _record(self, function: str, job: str, status: str, output: dict[str, Any], queue_s: float, compute_s: float,
                start: float) -> Result:
        """Journal a job that ended (once): the billing time RunPod reports, or the caller's estimate. If the journal fails,
        a successful result is set aside for `call_many` to hand over before the error reaches its caller."""
        res = Result(output=output, job=job, queue_s=queue_s, compute_s=compute_s,
                     total_s=round(self._clock() - start, 3), function=function, extra={"status": status})
        if job not in self._settled:
            self._settled.add(job)
            if self._journal is not None:
                try:
                    self._journal(function, res)
                except Exception:
                    if status == "COMPLETED" and output.get("ok"):
                        self._late[job] = res
                    raise
        return res

    def _abandon(self, function: str, job: str, start: float, status: str = "CANCELLED") -> str:
        """Cancel a job that is still billing and journal a conservative estimate: the whole time since `start` at the
        card rate (unknown card: the default rate). If the cancellation fails, the job may run to its time limit: that is
        what is journaled, and a warning gives its id. No-op for a job that already ended or was already abandoned. Returns what
        became of the job, in words for an error message ("" for the no-op)."""
        if job in self._settled:
            return ""
        try:
            last = self._http("GET", f"status/{job}", function, timeout=15.0, attempts=1)
        except GPUError:
            last = {}
        if last.get("status") in FINAL:                 # it ended in the meantime: nothing to cancel, its real times are known
            output = last.get("output")
            res = self._record(function, job, last["status"], output if isinstance(output, dict) else {},
                               round((last.get("delayTime") or 0) / 1000, 3),
                               round((last.get("executionTime") or 0) / 1000, 3), start)
            if last["status"] == "COMPLETED" and res.output.get("ok"):
                self._late[job] = res
            reason = last.get("error") or res.output.get("error") or "no message"
            return f"it had ended in the meantime, {last['status']}: {str(reason)[:600]}"
        cancelled = self.cancel(function, job)
        elapsed = round(max(0.0, self._clock() - start), 3)
        if not cancelled:
            status, elapsed = "CANCEL_FAILED", max(elapsed, EXECUTION_TIMEOUT_S)
            log.warning("%s: job %s could not be cancelled, it may still be running and billing: cancel it from the RunPod "
                        "console", function, job)
        # a job still in the queue has computed nothing: it can only have been billed a cold start
        queue_s, compute_s = (elapsed, 0.0) if cancelled and last.get("status") == "IN_QUEUE" else (0.0, elapsed)
        self._record(function, job, status, {"gpu": "?", "estimated_from_elapsed": True}, queue_s, compute_s, start)
        return "cancelled" if cancelled else "it could not be cancelled and may still be billing"

    def wait(self, function: str, job: str, *, timeout_s: float = 1800.0, t0: float | None = None) -> Result:
        start = self._clock() if t0 is None else t0
        step = 1.0
        try:
            while True:
                state = self._http("GET", f"status/{job}", function, timeout=60.0, attempts=POLL_ATTEMPTS)
                status = state.get("status")
                if status in FINAL:
                    break
                if self._clock() - start > timeout_s:
                    outcome = self._abandon(function, job, start, "TIMED_OUT")
                    if job in self._late:          # it has ended well: paid for, hand it over
                        return self._late.pop(job)
                    raise GPUError(f"{function}: job {job} not finished after {timeout_s:.0f} s (last state {status}); "
                                   f"{outcome}", job=job)
                self._sleep(step)
                step = min(step * 1.4, 5.0)
        except GPUError as exc:
            if exc.job is None:                    # the polling itself failed: the job may still be running
                self._abandon(function, job, start)
                if job in self._late:
                    return self._late.pop(job)
            raise
        except BaseException:                      # Ctrl-C and the like
            self._abandon(function, job, start)
            raise
        output = state.get("output")
        queue_s = round((state.get("delayTime") or 0) / 1000, 3)
        compute_s = round((state.get("executionTime") or 0) / 1000, 3)
        if status != "COMPLETED":
            self._record(function, job, status, output if isinstance(output, dict) else {}, queue_s, compute_s, start)
            raise GPUError(f"{function}: job {job} {status}: {str(state.get('error') or output)[:600]}", job=job)
        if not isinstance(output, dict):
            self._record(function, job, status, {}, queue_s, compute_s, start)
            raise GPUError(f"{function}: unexpected output ({type(output).__name__})", job=job)
        res = self._record(function, job, status, output, queue_s, compute_s, start)
        if not output.get("ok", False):
            raise GPUError(f"{function}: {output.get('error') or 'failure without a message'}",
                           fixable=bool(output.get("correctable")), job=job)
        return res

    def call(self, function: str, request: dict[str, Any], *, timeout_s: float = 1800.0) -> Result:
        t0 = self._clock()
        job = self.submit(function, request)
        return self.wait(function, job, timeout_s=timeout_s, t0=t0)

    def call_many(self, function: str, requests: list[dict[str, Any]], *, timeout_s: float = 1800.0,
                  on_result: OnResult | None = None) -> list[Result]:
        """Submit every request at once (RunPod spreads them over its workers), then wait for each; order kept.

        If one fails, the jobs still running are cancelled (and journaled with an estimate) before the error is raised.
        `on_result` gets the successful results in request order (a job that ends early waits for those before it), and on
        failure those of the jobs found completed at that point."""
        t0 = self._clock()
        jobs: list[str] = []
        try:
            for r in requests:
                jobs.append(self.submit(function, r))
            results = []
            for i, j in enumerate(jobs):
                results.append(self.wait(function, j, timeout_s=timeout_s, t0=t0))
                if on_result is not None:
                    on_result(i, results[-1])
            return results
        except BaseException:
            for j in jobs:                         # every cancellation first: the callback may be slow, or fail
                try:
                    self._abandon(function, j, t0)
                except Exception as exc:           # a ledger line that fails must not leave the next jobs running
                    log.warning("%s: job %s: cancelling or recording it failed (%s): check it in the RunPod console",
                                function, j, secrets.redact(str(exc)))
            for i, j in enumerate(jobs):
                late = self._late.pop(j, None)
                if late is not None and on_result is not None:
                    on_result(i, late)
            raise


# --- helpers of the management commands --------------------------------------------------------------------------------

def _rp() -> str:
    for candidate in (shutil.which("rp"), str(Path(sys.executable).with_name("rp"))):
        if candidate and Path(candidate).exists():
            return candidate
    raise SystemExit("`rp` command not found: install the RunPod SDK in this venv (pip install 'runpod>=2.3', "
                     "or pip install -e '.[deploy]')")


def _graphql(query: str) -> dict:
    key = (os.environ.get("RUNPOD_API_KEY") or "").strip()
    if not key:
        raise SystemExit("RUNPOD_API_KEY is missing (~/.config/reelforge/secrets.env)")
    req = urllib.request.Request(GRAPHQL_URL, data=json.dumps({"query": query}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())["data"]
    except Exception as exc:
        raise SystemExit(secrets.redact(f"RunPod API unreachable: {exc}")) from None


# --- prices ----------------------------------------------------------------------------------------------------------------

# RunPod serverless prices (flex, per second) by card, read with `rp catalog --serverless` on 2026-11-18. Used to estimate the
# cost of a job from its execution time: it is an estimate, the real bill is read on the account balance
# (`python -m reelforge.gpu balance`). Cold starts are billed too, until the worker is ready; they are not part of
# executionTime, hence the billing factor below and the fixed costs of `job_cost`.
SURVEY_DATE = "2026-11-18"
DOLLARS_PER_HOUR = {
    "NVIDIA RTX A4000": 0.58, "NVIDIA RTX A4500": 0.58, "NVIDIA RTX 4000 Ada Generation": 0.58,
    "NVIDIA RTX 2000 Ada Generation": 0.58,
    "NVIDIA RTX A5000": 0.75, "NVIDIA GeForce RTX 3090": 0.75, "NVIDIA L4": 0.75,
    "NVIDIA GeForce RTX 4090": 1.34,
    "NVIDIA A40": 1.22, "NVIDIA RTX A6000": 1.22,
    "NVIDIA L40S": 1.89, "NVIDIA L40": 1.89, "NVIDIA RTX 6000 Ada Generation": 1.89,
}
DEFAULT_RATE = 1.34          # unknown card: the 4090 rate, so a small card is never under-estimated
# Real bill / job compute time, measured on 2026-11-18 on the account balance: 2.05 USD debited for 1.07 USD of logged
# compute. The gap comes from cold starts (1.5 to 2.5 min billed per worker) and from the 90 s of idle time billed after each
# job. The daily cap relies on this estimate: it must be cautious, not optimistic.
BILLING_FACTOR = 1.9


def dollars_per_hour(gpu: str) -> float:
    name = (gpu or "").strip().lower()
    if name and name != "?":
        for card, rate in DOLLARS_PER_HOUR.items():
            if card.lower() in name or (len(name) >= 8 and name in card.lower()):
                return rate
    return DEFAULT_RATE


def estimate(gpu: str, compute_s: float, factor: float = BILLING_FACTOR) -> float:
    """Estimated cost of a job in USD, cold starts and billed idle time included (measured factor)."""
    return round(dollars_per_hour(gpu) * compute_s / 3600.0 * factor, 5)


# Planning figures used to refuse a call BEFORE it is submitted (the daily cap must hold for the whole call, not only for what
# is already spent). A cold start and idle time are counted for EACH job, as the ledger counts them (`job_cost`, and the planned
# cost written at submission): fewer in the estimate would let an accepted call take the ledger past the cap.
COLD_START_S = 150.0
IDLE_S = 90.0
COMPUTE_S_PER_SEGMENT = 17.0         # measured on a 4090: 67 s for 4 takes of 10 s one by one (20 s batched), rounded up
COMPUTE_S_PER_JOB = 10.0             # model warm-up inside a job


def job_cost(gpu: str, compute_s: float, queue_s: float = 0.0) -> float:
    """Estimated cost in USD of a finished job. Cold start and idle time are fixed costs: the proportional factor alone
    under-counts a short isolated job by more than ten times. The wait before the job (`queue_s`) contains the cold start, and
    counts for one cold start at most: beyond that, the job was only waiting for a free worker."""
    fixed = estimate(gpu, compute_s + min(max(queue_s, 0.0), COLD_START_S) + IDLE_S, factor=1.0)
    return max(fixed, estimate(gpu, compute_s))


def plan_estimate(jobs: int, segments: int = 0, gpu: str = "?") -> float:
    """Conservative cost in USD of `jobs` jobs carrying `segments` segments in all: one cold start plus idle time per job,
    plus the compute. Unknown card: the most expensive default rate."""
    if jobs <= 0:
        return 0.0
    seconds = jobs * (COLD_START_S + IDLE_S + COMPUTE_S_PER_JOB) + max(segments, jobs) * COMPUTE_S_PER_SEGMENT
    return round(dollars_per_hour(gpu) * seconds / 3600.0, 5)
