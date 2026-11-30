"""Which comparison measures actually go with winning, from the same game state.

For every baseline row (a top-tier player in one match) we take
    win above chance = won (1/0) - win probability of their team at a control time,
where the win probability comes from the trained model (soul lead, objectives, heroes alive).
The control time is when the measure starts counting: laning measures are checked from 0:00,
measures from 20:00 on from 20:00, everything else from 10:00 (after the laning phase).

Each measure is standardised within its hero (value minus the hero's median, divided by the
hero's spread), and we fit the slope of win above chance on it. The slope is the change in win
chance per standard deviation, signed so that positive = being better on it helps. The error
comes from a bootstrap over matches (teammates share one result).

A measure is judged in reviews only when the slope points the expected way and is clearly
above noise (more than 2 standard errors). The rest are shown as "playstyle, not judged".

Caveat: the measures cover the rest of the game, so part of what they pick up is still the
advantage a team builds after the control time. This removes the head start, not all of it.

    python -m deadlock_review.measure_value
"""

from __future__ import annotations

import json
import random
import statistics
from pathlib import Path

from .api import Api
from .metrics import METRICS
from .winprob import TIER_BY_ID, _team, load, win_prob_state

RAW = Path("baselines/raw.jsonl")
OUT = Path("baselines/measure_value.json")
BOOT = 300
MIN_ROWS = 150

CONTROL_S = {
    "souls_per_min_10": 0, "lane_deaths": 0, "lane_ganks": 0, "lane_time_away": 0,
    "fight_presence_early": 0, "fight_damage_early": 0,
    "fight_presence_late": 1200, "fight_damage_late": 1200,
}
DEFAULT_CONTROL_S = 600


def compact_single(m: dict) -> dict:
    """The win model's match format, from a single-match metadata response (numeric objective ids)."""
    return {
        "id": m["match_id"], "win": _team(m["winning_team"]), "dur": m["duration_s"],
        "o": [[o["destroyed_time_s"], _team(o["team"]), TIER_BY_ID[o["team_objective_id"]]]
              for o in m.get("objectives") or [] if o.get("destroyed_time_s") and o.get("team_objective_id") in TIER_BY_ID],
        "p": [{"t": _team(pl["team"]), "h": pl["hero_id"],
               "nw": [[x["time_stamp_s"], x["net_worth"]] for x in pl.get("stats") or []],
               "d": [[d["game_time_s"], d.get("death_duration_s") or 0] for d in pl.get("death_details") or []]}
              for pl in m["players"]],
    }


def hero_spread(values: list[float]) -> float:
    """Robust spread: the middle half's width scaled to a standard deviation (falls back to stdev)."""
    v = sorted(values)
    if len(v) < 5:
        return 0.0
    q1, q3 = v[len(v) // 4], v[(3 * len(v)) // 4]
    s = (q3 - q1) / 1.349
    return s if s > 0 else (statistics.pstdev(v) or 0.0)


def _slope(pts: list[tuple[float, float]]) -> float:
    n = len(pts)
    mx = sum(x for x, _ in pts) / n
    my = sum(y for _, y in pts) / n
    sxx = sum((x - mx) ** 2 for x, _ in pts)
    return sum((x - mx) * (y - my) for x, y in pts) / sxx if sxx else 0.0


def build(cache: str = ".cache") -> dict:
    api = Api(cache, verbose=False)
    model = (load() or {}).get("model")
    if not model or not model.get("pooled"):
        raise SystemExit("no win probability model - run python -m deadlock_review.winprob first")
    rows = [json.loads(line) for line in RAW.read_text().splitlines() if line]
    compact, prob = {}, {}
    for mid in {r["match_id"] for r in rows}:
        try:
            compact[mid] = compact_single(api.metadata(mid))
        except Exception as e:
            print(f"[value] {mid}: no metadata ({e})")

    def p_win(r, t):
        c = compact.get(r["match_id"])
        if c is None:
            return None
        team = next((pl["t"] for pl in c["p"] if pl["h"] == r["hero_id"]), None)
        if team is None or c["dur"] <= t:
            return None
        key = (r["match_id"], team, t)
        if key not in prob:
            prob[key] = win_prob_state(model, c, team, t)
        return prob[key]

    by_hero: dict[int, list[dict]] = {}
    for r in rows:
        by_hero.setdefault(r["hero_id"], []).append(r)

    out = {"rows": len(rows), "matches": len(compact), "measures": {}}
    rng = random.Random(7)
    for key, (label, higher_better) in METRICS.items():
        t = CONTROL_S.get(key, DEFAULT_CONTROL_S)
        pts_by_match: dict[int, list[tuple[float, float]]] = {}
        for hid, rs in by_hero.items():
            vals = [r[key] for r in rs if r.get(key) is not None]
            sd = hero_spread(vals)
            if sd <= 0:
                continue
            med = statistics.median(vals)
            for r in rs:
                if r.get(key) is None:
                    continue
                p = p_win(r, t)
                if p is None:
                    continue
                pts_by_match.setdefault(r["match_id"], []).append(((r[key] - med) / sd, float(r["won"]) - p))
        pts = [x for v in pts_by_match.values() for x in v]
        if len(pts) < MIN_ROWS:
            continue
        sign = -1 if higher_better is False else 1
        slope = sign * _slope(pts)
        mids = list(pts_by_match)
        boots = []
        for _ in range(BOOT):
            sample = [x for mid in rng.choices(mids, k=len(mids)) for x in pts_by_match[mid]]
            boots.append(sign * _slope(sample))
        se = statistics.pstdev(boots)
        judged = higher_better is not None and slope > 2 * se
        out["measures"][key] = {"label": label, "per_sd": slope, "se": se, "n": len(pts),
                                "control_s": t, "judged": judged,
                                "expected_direction": None if higher_better is None else
                                ("higher" if higher_better else "lower")}
    OUT.write_text(json.dumps(out, indent=1))
    return out


def load_values() -> dict:
    return (json.loads(OUT.read_text()).get("measures") or {}) if OUT.exists() else {}


def main(argv=None) -> int:
    out = build()
    ms = sorted(out["measures"].items(), key=lambda kv: -kv[1]["per_sd"])
    print(f"{out['rows']} rows from {out['matches']} matches; win chance per standard deviation better:")
    for k, v in ms:
        tag = "judged" if v["judged"] else ("style" if v["expected_direction"] is None else "not judged")
        print(f"  {v['label'][:62]:62} {100 * v['per_sd']:+5.1f}% ±{200 * v['se']:.1f}  (from {v['control_s'] // 60}:00)  {tag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
