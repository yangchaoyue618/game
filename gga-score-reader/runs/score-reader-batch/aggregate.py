"""Aggregate a full-game measurement batch: per game, raw_best, the
normalization rule, and the normalized score, plus the public-split mean
(the leaderboard rule: unweighted mean over the games).

Reads <run>/<game>/episode.json as the runner wrote it. A game without a
score (no reader yet, or wall-capped) is listed with its caveat and counts
as 0 in the mean, as on the leaderboard.

Usage: .venv/bin/python aggregate.py --run runs/full-games-v0
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from gga.scoring import floor_of, normalize
from gga.spec import load_games

GAMES = ("off_line", "asteroid_capitalist", "blarglike", "cavebots")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", type=Path, required=True, help="run directory, e.g. runs/full-games-v0")
    args = ap.parse_args()
    specs = load_games()
    rows = []
    for game in GAMES:
        spec = specs[game]
        sc = spec.scoring or {}
        path = args.run / game / "episode.json"
        if not path.exists():
            rows.append((game, "not run", None, sc.get("reference"), floor_of(sc), None, None))
            continue
        meta = json.loads(path.read_text())
        raw = meta.get("raw_best")
        speed = (meta.get("render_stats") or {}).get("speed")
        if raw is None:
            rows.append((game, meta.get("status", "?") + " (no score)", None,
                         sc.get("reference"), floor_of(sc), speed, None))
            continue
        score = normalize(raw, sc["reference"], sc.get("direction", "maximize"), floor_of(sc))
        rows.append((game, meta.get("status", "?"), raw, sc.get("reference"), floor_of(sc),
                     speed, score))
    print(f"{'game':20s} {'status':16s} {'raw_best':>9s} {'ref':>6s} {'floor':>6s} {'speed':>6s} {'norm':>6s}")
    scored = {}
    for game, status, raw, ref, floor, speed, score in rows:
        print(f"{game:20s} {status[:16]:16s} "
              f"{'-' if raw is None else str(raw):>9s} "
              f"{'-' if ref is None else str(ref):>6s} "
              f"{'-' if floor is None else str(floor):>6s} "
              f"{'-' if speed is None else f'{speed:.2f}':>6s} "
              f"{'-' if score is None else f'{score:.4f}':>6s}")
        if score is not None:
            scored[game] = score
    played = {g: s for g, s in scored.items()}
    mean = sum(scored.values()) / len(GAMES)   # unscored games count as 0
    print(f"mean over the {len(GAMES)} sample games "
          f"({len(played)} scored, the rest count as 0): {mean:.4f}")
    print("for the 16-game public mean, run: "
          f".venv/bin/python -m gga.scoring --run {args.run}")


if __name__ == "__main__":
    main()
