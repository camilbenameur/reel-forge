"""Management of the serverless GPU functions, through the provider chosen by REELFORGE_GPU_PROVIDER (default: the bundled adapter).

    python -m reelforge.gpu deploy              publish the voice app (from workers/voice)
    python -m reelforge.gpu status              endpoints, active workers, balance, today's spend
    python -m reelforge.gpu balance             provider account balance
    python -m reelforge.gpu stop                remove the app (nothing can run or cost anything any more)
    python -m reelforge.gpu costs [--days N]    estimated GPU spend, per day and per function

Nothing costs money at rest: functions scale down to zero workers when idle. `deploy` and `stop` start no GPU. Provider
credentials come from the environment, the repository .env or ~/.config/reelforge/secrets.env (see the Providers section
of the README).
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from .. import config, costs
from . import registry
from .base import GPUError


def _provider(*, credentials: bool = True):
    """The selected provider; without `credentials`, its class (`deploy` and `undeploy` need no key to be built)."""
    try:
        return registry.create() if credentials else registry.provider_class()
    except GPUError as exc:
        raise SystemExit(str(exc)) from None


def status() -> int:
    for line in _provider().status_lines():
        print(line)
    return 0


def cost_report(days: int) -> int:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    per_day: dict[str, float] = defaultdict(float)
    per_function: dict[str, float] = defaultdict(float)
    lines = [line for line in costs.gpu_lines() if line.get("ts", "") >= since]
    for line in lines:
        per_day[line["ts"][:10]] += line.get("cost_usd", 0)
        per_function[line.get("function", "?")] += line.get("cost_usd", 0)
    for day in sorted(per_day):
        print(f"{day}  {per_day[day]:.4f} USD")
    for fn, cost in sorted(per_function.items(), key=lambda x: -x[1]):
        print(f"  {fn:<14} {cost:.4f} USD")
    for line in lines:
        if line.get("type") == costs.GPU_SUBMITTED:
            print(f"  job {line.get('job')} ({line.get('function', '?')}, {line['ts']}): no end recorded, planned cost counted; "
                  "still running, or left by a killed process (check the provider console)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m reelforge.gpu", description=__doc__.splitlines()[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sp = p.add_subparsers(dest="command", required=True)
    sp.add_parser("deploy", help="publish the voice app")
    sp.add_parser("status", help="endpoints, workers, balance, today's spend")
    sp.add_parser("balance", help="provider account balance")
    sp.add_parser("stop", help="remove the app")
    c = sp.add_parser("costs", help="estimated GPU spend per day and per function")
    c.add_argument("--days", type=int, default=7)
    return p


def main(argv: list[str] | None = None) -> int:
    config.init_env()               # repository-root .env (same lookup as the main CLI), whatever the current directory
    a = build_parser().parse_args(argv)
    if a.command == "costs":
        return cost_report(a.days)
    if a.command == "deploy":
        return _provider(credentials=False).deploy()
    if a.command == "stop":
        return _provider(credentials=False).undeploy()
    if a.command == "balance":
        print(f"{_provider().balance():.2f} USD")
        return 0
    return status()


if __name__ == "__main__":
    raise SystemExit(main())
