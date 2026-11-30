"""Markdown report."""

from __future__ import annotations

from .analysis import Finding, Fight, rank_key
from .match import Match, fmt_t

TEAM_NAMES = {0: "Hidden King (team 0)", 1: "Archmother (team 1)"}
PERCENT_KEYS = {"isolated_death_share", "fight_presence", "fight_presence_early", "fight_presence_late", "needed_present", "needed_farming",
                "objectives_defended", "objectives_taken_present", "lane_time_away"}


def _team_label(m: Match, team: int, focus_team: int | None) -> str:
    base = TEAM_NAMES.get(team, f"team {team}")
    if focus_team is None:
        return base
    return f"{base} - {'your team' if team == focus_team else 'enemy'}"


def render(m: Match, fights: list[Fight], findings: list[Finding], focus_slots: set[int],
           extras: dict | None = None, top_n: int = 8) -> str:
    extras = extras or {}
    focus = [m.players[s] for s in focus_slots if s in m.players]
    focus_team = focus[0].team if focus else None
    L: list[str] = []
    w = L.append

    won = focus_team is not None and m.winning_team == focus_team
    w(f"# Match {m.match_id} review")
    w("")
    w(f"Duration **{fmt_t(m.duration)}** · winner: **{_team_label(m, m.winning_team, focus_team)}**"
      + (f" · you played **{', '.join(p.hero for p in focus)}** ({'win' if won else 'loss'})" if focus else ""))
    if not m.replay_ok:
        w("")
        w(f"> Replay data unavailable ({m.replay_error}). Position-based checks were skipped.")
    w("")

    # ----- scoreboard
    w("## Scoreboard")
    w("")
    w("| Team | Hero | K/D/A | Souls |")
    w("|---|---|---|---|")
    for team in (0, 1):
        for p in sorted(m.team(team), key=lambda p: -p.net_worth):
            mark = " ⬅ you" if p.slot in focus_slots else ""
            w(f"| {team} | {p.hero}{mark} | {p.kills}/{p.deaths_n}/{p.assists} | {p.net_worth:,} |")
    w("")

    # ----- soul difference
    ref_team = focus_team if focus_team is not None else 1
    w(f"## Soul difference ({_team_label(m, ref_team, focus_team)} minus the other team)")
    w("")
    w("| Time | Difference |")
    w("|---|---|")
    times = sorted({t for p in m.players.values() for t in p.nw_by_time})
    for t in times:
        diff = m.team_networth(ref_team, t) - m.team_networth(1 - ref_team, t)
        w(f"| {fmt_t(t)} | {diff:+,} |")
    w("")

    # ----- fights
    if fights:
        w("## Team fights")
        w("")
        w("| Time | Deaths (team 0 / team 1) | Winner | Objective taken after? |")
        w("|---|---|---|---|")
        for f in fights:
            win = "even" if f.winner is None else _team_label(m, f.winner, focus_team)
            conv = "—" if f.winner is None else ("yes" if f.converted else "**no**")
            w(f"| {fmt_t(f.start + 10)}–{fmt_t(f.end)} | {f.losses.get(0, 0)} / {f.losses.get(1, 0)} | {win} | {conv} |")
        w("")

    # ----- team findings
    team_f = sorted([f for f in findings if f.slot is None], key=lambda f: f.t)
    if team_f:
        w("## Team-level issues")
        w("")
        for f in team_f:
            who = _team_label(m, f.team, focus_team)
            w(f"- **{fmt_t(f.t)}** ({who}) {f.title}" + (f" — {f.detail}" if f.detail else ""))
        w("")

    # ----- focus players
    for p in focus:
        pf = [f for f in findings if f.slot == p.slot]
        bad = sorted([f for f in pf if not f.good], key=rank_key)
        good = sorted([f for f in pf if f.good and (f.wpa is None or f.wpa > 0.005 or "already count" in f.wpa_how)], key=rank_key)
        w(f"## Your biggest mistakes - {p.hero}")
        w("")
        w("Ranked by how much each one changed your team's chance of winning (win probability model "
          "fitted on recent top-tier matches; see README).")
        w("")
        for i, f in enumerate(bad[:top_n], 1):
            cost = (f"{100 * f.wpa:+.1f}% win chance" + ("" if "estimated" not in f.wpa_how else ", estimated")) if f.wpa is not None else f"impact {f.impact:.1f}"
            w(f"{i}. **{f.title}** ({cost})" + (f"  \n   {f.detail}" if f.detail else ""))
        if len(bad) > top_n:
            w(f"\n_{len(bad) - top_n} smaller issues not shown._")
        if good:
            w("")
            w("**What went well:**")
            for f in good:
                note = (f" (counted in {f.wpa_how.split('already count for: ')[-1]})" if f.wpa is not None and abs(f.wpa) < 0.0005 and "already count" in f.wpa_how
                        else f" ({100 * f.wpa:+.1f}% win chance)" if f.wpa is not None else "")
                w(f"- {f.title}{note} — {f.detail}")
        ult_info = extras.get("ult", {}).get(p.slot)
        if ult_info:
            w("")
            w("**Ultimate timeline** (cooldown from your upgrades and cooldown items at the time of each cast):")
            w("")
            w("| Cast | Cooldown | Ready again | Modifiers |")
            w("|---|---|---|---|")
            for t, cd, notes in ult_info:
                ready = fmt_t(t + cd) if cd and t + cd < m.duration else "after the game ended"
                w(f"| {fmt_t(t)} | {cd:.0f}s | {ready} | {', '.join(notes) or 'none'} |")
        w("")

    # ----- rotations: objectives
    for slot, visits in (extras.get("objectives") or {}).items():
        if not visits:
            continue
        p = m.players[slot]
        w(f"## Rotations - objectives ({p.hero})")
        w("")
        w("Every objective that fell, and whether you got within 40 m of it in the 15 s before.")
        w("")
        w("| Time | Objective | Lane | Your team | You | Teammates there |")
        w("|---|---|---|---|---|---|")
        for v in visits:
            if not v.alive:
                you = "dead"
            elif v.closest_m is None:
                you = "no position data"
            elif v.there:
                you = "**there**"
            elif v.busy:
                you = f"fighting elsewhere ({v.closest_m:.0f} m)"
            else:
                you = f"{v.closest_m:.0f} m away" + (" ⚠" if v.lost and v.closest_m > 100 else "")
            w(f"| {fmt_t(v.t)} | {v.kind} | {v.lane} | {'lost it' if v.lost else 'took it'} | {you} | {v.allies_there} |")
        w("")

    # ----- counter items
    for slot, needs in (extras.get("counters") or {}).items():
        if not needs:
            continue
        w(f"## Situational buys ({m.players[slot].hero})")
        w("")
        role = (extras.get("role") or {}).get(slot)
        if role:
            w(f"Your role: **{role.label}**. {role.describe()}. {role.ranking_note()}. Items that don't work with your damage are left out.")
            w("")
        for n in needs:
            got = (f"you bought {n.bought[0][0]} at {fmt_t(n.bought[0][1])}" if n.bought
                   else "teammates had it" if n.covered else "**you didn't buy one**")
            since = f" Clear from about {fmt_t(n.since)}." if n.since else ""
            level = "clear need" if n.strength >= 0.6 else ("worth considering" if n.strength >= 0.3 else "mostly covered")
            w(f"- **{n.title}** ({level}) - {got}  ")
            w(f"  {n.why.rstrip('.')}.{since}  ")
            options = ", ".join(f"{i['name']} (T{i.get('item_tier')})" for i in n.items[:6])
            if n.decision:
                d, mg, nb, ns, minute = n.decision
                w(f"  Buying one around {minute}:00 vs not: **{100 * d:+.1f} wins/100** (±{100 * mg:.1f}; {nb:,} top-tier buyers vs {ns:,} who didn't, same situation).  ")
            if n.own:
                w(f"  {n.own}.  ")
            if n.covered:
                w("  Already on your team: " + ", ".join(f"{h} ({it}, {fmt_t(bt)})" for h, _, it, bt in n.covered) + ".  ")
            options = ", ".join(
                f"{i['name']} (T{i.get('item_tier')}" + (f"; top {m.players[slot].hero}s buy it in {n.top[i['id']][0]:.0%} of games, ~{fmt_t(n.top[i['id']][1])}" if n.top.get(i['id'], (0,))[0] >= 0.005 else "; rare at top tier")
                + (f"; {100 * n.value[i['id']][0]:+.1f} ±{100 * n.value[i['id']][1]:.1f} wins/100 vs expected"
                   + {"first": " as the first on your team", "dup": " with one already on your team", "own_first": " as your first resist item"}.get(n.value[i['id']][-1], "")
                   if i['id'] in n.value else "") + ")"
                for i in n.items[:5])
            w(f"  Options: {options}")
        w("")

    # ----- comparison with top-tier baselines
    for slot, brows in (extras.get("baseline") or {}).items():
        if not brows:
            continue
        p = m.players[slot]
        n = max(r["n"] for r in brows)
        w(f"## How you compare with top-tier {p.hero} players")
        w("")
        w(f"Your numbers in this game next to recent {p.hero} games at Phantom+ (up to {n} games). "
          "**Better than** = share of those games you beat on that measure; under 20% is flagged. "
          "Only measures that go with winning in top-tier games (from the same game state) are judged.")
        if n < 15:
            w("")
            w(f"> Only {n} top-tier games collected so far - treat these as rough.")
        w("")
        w("| Measure | You | Top tier: 25% / median / 75% | Better than |")
        w("|---|---|---|---|")
        for r in brows:
            share = r["key"] in PERCENT_KEYS
            f = (lambda v: f"{v:.0%}") if share else (lambda v: f"{v:,.2f}" if abs(v) < 10 else f"{v:,.0f}")
            if r.get("noise"):
                cell = f"not judged (no clear link to winning): higher than {r['pct']:.0%} of them"
            elif r["better_than"] is None:
                cell = f"playstyle, not judged: higher than {r['pct']:.0%} of them"
            else:
                flag = " ⚠" if r["better_than"] < 0.2 else (" ✅" if r["better_than"] >= 0.8 else "")
                cell = f"{r['better_than']:.0%}{flag}"
            w(f"| {r['label']} | {f(r['you'])} | {f(r['p25'])} / {f(r['p50'])} / {f(r['p75'])} | {cell} |")
        w("")

    # ----- team fight damage
    rows = extras.get("fight_damage") or []
    if rows:
        w("## Team fight damage")
        w("")
        w("Damage to enemy heroes during each fight. **In fight** = seconds alive and either within 60 m of the fight or trading damage in it. "
          "**Expected** is the player's share of their team's damage given hero role (damage per soul "
          "for that hero across recent matches), souls at the time and seconds in the fight. "
          "Perfect fights don't exist: under 50% of expected is flagged, 160%+ is highlighted.")
        w("")
        team_rows = extras.get("team_damage") or []
        for f in fights:
            fr = [r for r in rows if r.fight is f]
            if not fr:
                continue
            win = "even" if f.winner is None else _team_label(m, f.winner, focus_team)
            tr = {team: (dmg, share) for ff, team, dmg, share in team_rows if ff is f}
            tot = sum(v[0] for v in tr.values()) or 1
            w(f"**Fight {fmt_t(f.deaths[0][0])}–{fmt_t(f.end)}** — winner: {win}. Damage share: "
              + " · ".join(f"team {team} {tr[team][0]:,} ({tr[team][0] / tot:.0%} of damage, {tr[team][1]:.0%} of souls)"
                           for team in sorted(tr)))
            w("")
            w("| Team | Hero | In fight | Damage | Expected | Rating |")
            w("|---|---|---|---|---|---|")
            for r in sorted(fr, key=lambda r: (r.player.team != (focus_team if focus_team is not None else 0), -r.damage)):
                if r.present_s == 0 and r.damage == 0:
                    rating = "not there"
                elif r.ratio is None:
                    rating = "too short to judge"
                elif r.ratio < 0.5:
                    rating = f"**low ({r.ratio:.0%})**"
                elif r.ratio >= 1.6:
                    rating = f"**high ({r.ratio:.0%})**"
                else:
                    rating = f"ok ({r.ratio:.0%})"
                mark = " ⬅" if r.player.slot in focus_slots else ""
                w(f"| {r.player.team} | {r.player.hero}{mark} | {r.present_s}s | {r.damage:,} | {r.expected:,.0f} | {rating} |")
            w("")

    # ----- everyone else
    w("## Other players - top issues")
    w("")
    for team in (0, 1):
        for p in m.team(team):
            if p.slot in focus_slots:
                continue
            bad = sorted([f for f in findings if f.slot == p.slot and not f.good], key=rank_key)[:3]
            if not bad:
                continue
            w(f"**{p.hero}** ({_team_label(m, team, focus_team)}, {p.kills}/{p.deaths_n}/{p.assists}): "
              + "; ".join(f"{f.title}" for f in bad))
            w("")
    w("---")
    w("_Generated by deadlock-review v0.1 from the public Deadlock API (match metadata + replay). "
      "Distances come from replay positions sampled once per second._")
    return "\n".join(L)
