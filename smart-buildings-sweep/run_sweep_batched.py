#!/usr/bin/env python3
"""Batched baseline sweep: one (scenario, policy) pair per evaluate.py call.

Why this exists (2026-11-28, GM-ordered fix):
  The old run_baseline_sweep.py ran a WHOLE scenario (5 policies, 66-81 min)
  in one evaluate.py call, while the runtime swaps the VM about hourly.
  A scenario almost never finished before the VM died, so progress crawled:
  33/150 in ~20h, with a 3.5h stretch of zero completions. Completed pairs
  were skipped on restart, but the in-flight pair's work was always lost.

This runner makes the unit of work ONE pair (13-31 min < VM lifetime):
  - every pair writes its summary.json immediately on completion;
  - a kill loses at most one in-flight pair;
  - restart resumes exactly at the next missing pair.
Batches: each invocation runs at most --max-pairs (default 5, ~40-60 min
with 2 workers), then exits. The hourly watchdog starts the next batch.
Queue order is policy-major so decision-relevant means converge first:
  transfer, pid_water, pid, bang_bang, fixed_setpoint (per policy,
  scenarios in sorted order). Two concurrent pairs are always different
  scenarios, so no two evaluate.py processes share a scenario.

Usage (from the kaggle/smart-buildings dir):
    python3 -u run_sweep_batched.py [--max-pairs 5] [--pairs B/W/P ...]
    # one pair as a smoke test:
    python3 -u run_sweep_batched.py --pairs building_train_8/singapore_7/transfer
"""
import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

KIT = Path(__file__).resolve().parent / "starter-kit"
SCENARIOS_DIR = KIT / "smart_buildings" / "training_scenarios"
RESULTS_DIR = KIT / "smart_buildings" / "results"
LOG = Path(__file__).resolve().parent / "run_baseline_sweep.log"
# Decision-relevant policies first: transfer (v0.3) vs pid_water vs pid.
POLICY_ORDER = ["transfer", "pid_water", "pid", "bang_bang", "fixed_setpoint"]
WORKERS = 2


def log(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def scenario_list() -> list[tuple[str, str]]:
    out = []
    for bdir in sorted(SCENARIOS_DIR.iterdir()):
        if not bdir.is_dir():
            continue
        for wdir in sorted(bdir.iterdir()):
            if (wdir / "config.gin").exists():
                out.append((bdir.name, wdir.name))
    return out


def is_done(building: str, weather: str, policy: str) -> bool:
    s = RESULTS_DIR / building / weather / policy / "summary.json"
    try:
        d = json.loads(s.read_text())
        return int(d.get("total_steps", 0)) == 8640
    except Exception:
        return False


def missing_pairs() -> list[tuple[str, str, str]]:
    """All missing (scenario, policy) pairs, policy-major order."""
    scenarios = scenario_list()
    pairs: list[tuple[str, str, str]] = []
    for policy in POLICY_ORDER:
        for building, weather in scenarios:
            if not is_done(building, weather, policy):
                pairs.append((building, weather, policy))
    return pairs


def run_pair(pair: tuple[str, str, str]) -> str:
    building, weather, policy = pair
    log(f"START {building}/{weather}/{policy}")
    t0 = time.time()
    cmd = [
        str(KIT / ".venv" / "bin" / "python"),
        "-m", "smart_buildings.evaluate",
        "--policies", policy,
        "--buildings", building,
        "--weathers", weather,
    ]
    r = subprocess.run(cmd, cwd=str(KIT), capture_output=True, text=True)
    dt = (time.time() - t0) / 60.0
    if r.returncode != 0:
        log(f"FAIL {building}/{weather}/{policy} rc={r.returncode} ({dt:.1f}m)\n{r.stderr[-2000:]}")
        return "FAIL"
    if is_done(building, weather, policy):
        log(f"DONE {building}/{weather}/{policy} in {dt:.1f}m")
        return "DONE"
    log(f"FAIL {building}/{weather}/{policy} rc=0 but no 8640-step summary.json ({dt:.1f}m)")
    return "FAIL"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-pairs", type=int, default=5,
                    help="max pairs this invocation runs, then exits (default 5; 0 = all)")
    ap.add_argument("--workers", type=int, default=2,
                    help="parallel evaluate.py workers (default 2; 4-5 on the 8-core ModelScope CPU)")
    ap.add_argument("--pairs", nargs="*", default=None,
                    help="explicit pairs as building/weather/policy (overrides queue)")
    args = ap.parse_args()

    if args.pairs:
        queue = []
        for spec in args.pairs:
            b, w, p = spec.split("/")
            queue.append((b, w, p))
    else:
        queue = missing_pairs()
    total_missing = len(missing_pairs()) if not args.pairs else len(queue)
    batch = queue if args.max_pairs <= 0 else queue[: args.max_pairs]
    log(f"batch start: {len(batch)} pairs this run, {total_missing} missing overall, {args.workers} workers")
    if not batch:
        log("batch done: nothing missing, sweep complete")
        return
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        results = list(ex.map(run_pair, batch))
    done = results.count("DONE")
    remaining = len(missing_pairs())
    log(f"batch done: {done}/{len(batch)} pairs DONE, {remaining} missing overall")


if __name__ == "__main__":
    main()
