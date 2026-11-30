"""Full-game measurement batch: the four sample games, one full episode each.

Runs the frozen v0 agent (runs/v0-submit/agent.py) for each game's own length
(10 minutes of game time) and records the score the reader now measures.
The point is the v0.2 baseline the diagnosis was missing: real full-game
raw_best per game, not 1-minute smoke numbers.

Resumable per game: a game whose <out>/<game>/episode.json already exists
with status "ok" and a non-null score is skipped. Every game is one runner
invocation, so killing this script loses at most the game in flight (the
runner's own teardown still writes that game's episode.json).

Wall-clock allowance: the three slow games render far below real time
locally (asteroid/blarglike/cavebots ~0.06-0.13x), so the runner's default
allowance (budget + 240 s) would wall-cap them at ~100 game seconds. Each
game gets its own --wall-s (see WALL_S). The allowance is a cap, not a
target: a game that renders faster simply finishes sooner.

Usage (on the ModelScope CPU instance, from the gga/ directory):
    xvfb-run -a .venv/bin/python run_full_games.py --out runs/full-games-v0
    .venv/bin/python aggregate.py --run runs/full-games-v0

Resume after a kill: re-run the same command; finished games are skipped.
Cavebots has no reader yet (runs/score-reader-fix.md §5): its episode will
still record render speed, but its score stays null until a reader lands.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

GAMES = ("off_line", "asteroid_capitalist", "blarglike", "cavebots")

# Wall-clock allowance per game (seconds). Local render speeds (4 CPUs):
# off_line ~0.99x -> 600 s game ~= 610 s wall; the other three ~0.06-0.13x
# -> 600 s game needs ~4600-10000 s wall. The ModelScope instance has 8
# cores and should render somewhat faster; the caps below keep a wide margin.
WALL_S = {
    "off_line": 1200,
    "asteroid_capitalist": 10800,
    "blarglike": 10800,
    # cavebots renders ~0.33x idle (probe: 14.9 game s in 45 s wall), so a
    # 600 s game needs ~1800 s wall; 7200 leaves 4x margin for combat load.
    "cavebots": 7200,
}

AGENT = "runs/v0-submit/agent.py"


def done(out: Path, game: str) -> dict | None:
    """A finished game's episode.json, or None: status ok and a score."""
    path = out / game / "episode.json"
    if not path.exists():
        return None
    try:
        meta = json.loads(path.read_text())
    except ValueError:
        return None
    if meta.get("status") == "ok" and meta.get("score") is not None:
        return meta
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True, help="run directory, e.g. runs/full-games-v0")
    ap.add_argument("--games", nargs="+", default=list(GAMES), choices=list(GAMES),
                    help="which games to run (default: all four)")
    ap.add_argument("--agent", default=AGENT, help="agent to measure (default: frozen v0)")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and exit")
    args = ap.parse_args()

    plan = []
    for game in args.games:
        meta = done(args.out, game)
        if meta is not None:
            plan.append((game, "skip", meta))
        else:
            plan.append((game, "run", None))
    for game, action, meta in plan:
        if action == "skip":
            print(f"{game}: skip (already scored: raw_best={meta.get('raw_best')}, "
                  f"score={meta.get('score')})", flush=True)
        else:
            print(f"{game}: run (wall_s={WALL_S[game]}, agent={args.agent})", flush=True)
    if args.dry_run:
        return
    if not any(a == "run" for _, a, _ in plan):
        print("all requested games already scored", flush=True)
        return
    for game, action, _ in plan:
        if action == "skip":
            continue
        cmd = [sys.executable, "-m", "gga.runner", "--game", game, "--agent", args.agent,
               "--out", str(args.out), "--wall-s", str(WALL_S[game])]
        print(f"$ {' '.join(cmd)}", flush=True)
        proc = subprocess.run(cmd)
        if proc.returncode != 0:
            print(f"{game}: runner exited {proc.returncode}; stopping the batch "
                  f"(re-run to resume)", flush=True)
            sys.exit(proc.returncode)
        meta = done(args.out, game)
        if meta is None:
            print(f"{game}: finished without a score (see {args.out / game}/episode.json); "
                  f"stopping the batch", flush=True)
            sys.exit(1)
        print(f"{game}: done raw_best={meta.get('raw_best')} score={meta.get('score')}", flush=True)
    print("batch complete; aggregate with: "
          f"{sys.executable} aggregate.py --run {args.out}", flush=True)


if __name__ == "__main__":
    main()
