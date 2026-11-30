# deadlock-review

Finds the biggest mistakes in a Deadlock match, for one player and for each team, using
the public [Deadlock API](https://api.deadlock-api.com): match metadata plus SQL queries
against the match replay.

## Usage

```bash
pip install -r requirements.txt
python -m deadlock_review 143558839 --hero Dynamo --html
```

The report is written to `reports/<match_id>.md`. With `--html` you also get `reports/<match_id>.html`: a visual version with a match timeline (soul difference, fights, ultimate cooldowns, deaths, objectives), a map of your deaths, kills and objectives, ranked mistakes and big plays (ultimates that won exchanges, multi-kills, objectives taken with you there, standout fight damage), comparison bars against top-tier players, and fight and objective tables. It is a single file with no scripts; open it in any browser.

| Option | Meaning |
|---|---|
| `--hero NAME` / `--account ID` | Whose mistakes to focus on (otherwise only team-level issues and a short list per player) |
| `--no-replay` | Use match metadata only (works after the replay has expired, but skips all position-based checks) |
| `--no-benchmarks` | Skip comparing item timings and ability order with top-tier players |
| `--min-badge N` | Rank used for benchmarks (default 90 = Phantom and above) |
| `--out FILE` | Where to write the report |
| `--html` | Also write the visual HTML report |
| `--wait MIN` | Keep retrying up to MIN minutes while the API fetches a new match from Steam |

Each match costs **6 replay queries**. The API allows 200 per hour per IP, and results are
cached in `.cache/`, so re-running a report is free.

## What it checks (v0.1)

**Team**
- Team fights (3+ deaths within 15 s of each other), who won them, and whether the winner took an objective within 90 s
- Objectives lost while 2+ players were dead
- Soul difference over time

**Each player**
- Deaths: alone (no ally within 30 m), outnumbered, killed during an enemy ultimate, objectives lost while dead, and whether your escape ability and ultimate were ready. For the reviewed player this reads each ability's real cooldown from the replay (`m_flCooldownStart`/`End`), which includes every upgrade, item, imbue and refund, and says when it was last used and when it came back ("Quantum Entanglement was ready for 152s and not used (last used 16:11, 19s cooldown)")
- Missing a team fight (more than 60 m from every death in it), worse when the ultimate was ready
- Ultimate quality: enemies caught, allies close enough to follow up, kills and losses in the next 15 s
- **Team fight damage:** damage to enemy heroes in each fight compared with an *expected* share, so players are judged against teammates in the same fight. The expected share uses the hero's role (damage per soul for that hero across recent matches), souls at the time, and seconds the player was actually in the fight (alive, and within 60 m or trading damage). Under 50% is flagged, 160%+ is highlighted, and short appearances aren't judged
- **Ultimate timeline:** cooldown after each cast from the ultimate's upgrades owned at the time and cooldown items (Compress Cooldown only if imbued into the ultimate), with Refresher resets
- **Rotations:**
  - *Being where you're needed:* every 5 s after 10:00, finds where your team needed help (a teammate trading damage with enemy heroes within 30 m, or 2+ enemies at one of your objectives) and whether you were there (within 60 m), fighting somewhere else, or farming 100 m+ away. Farming stretches that cost a teammate's life or an objective are flagged
  - *Objectives:* for every objective that fell (positions from the replay's `BossKilledEvent`), whether you got within 40 m in the 15 s before; own objectives lost while you were alive, 100 m+ away and not fighting are flagged
  - *Fight arrival:* for fights you had to travel to (60 m+ away 10 s before the first death), seconds until you got there
  - *Laning phase:* kills you were in on in other lanes before 10:00 (ganks), and time spent outside your lane; lanes are the three columns of the map at x = -7500 / 0 / +7500
- 3+ deaths before 10:00
- **Laning phase:** before 10:00 only your own lane counts. Fights and objectives in other lanes aren't held against you (missing them, defending them), unless you joined the fight
- Item timings and the first-maxed ability compared with top-tier players of the same hero
- **Situational buys** (`counters.py`): anti-heal when an enemy healed more per minute than 80% of players in the collected top-tier games; spirit or bullet resist when 60%+ of the damage you took was that type (replay damage types); spirit or bullet shred when 60%+ of your damage was that type and enemies built 25%+ of the matching resist; silence, disarm or stun for their carry (the richer enemy with the most damage to your team). Items are picked from the item assets by what they do (property values and descriptions), so the lists follow patches. Options are ranked for your role. The role is what your hero is meant to do at top tier, from 30 days of Phantom+ hero averages (souls, hero damage, damage taken, max health, compared across all heroes) and the healing/barrier the hero gives teammates in the collected games: carry, frontliner or support. The report also says how you played it this game. Your damage type (spirit, gun, hybrid) decides which items work at all; each item is classed by how it delivers its effect (your spirit damage, your bullets, melee, an active, or passive). Supports get cheaper items, actives and team-wide items first; frontliners get vitality and close-range items; carries get bigger scaling items; items costing more than a quarter of your souls when the need was clear rank lower. Within that, items are ranked by how often top-tier players of your hero buy them against the same enemies (`item-stats` with `enemy_hero_ids`), shown with the typical buy time. Needs you already answered count less: resist you already had from items, and anti-heal, shred or crowd control a teammate already bought (shown with their portrait, item and time). Each need says whether and when you bought an answer; clear needs you never answered are listed as mistakes

Findings are ranked by **Win Probability Added**: how much each one changed your team's chance of winning (see below).

Hero-specific settings (ultimate radius, escape ability, key items, tips) live in
`deadlock_review/heroes.py`. Dynamo, Wraith and Ivy are configured; other heroes use defaults.

## Top-tier baselines (v2)

```bash
python -m deadlock_review.collect --heroes Dynamo,Wraith,Ivy --matches 20
```

Finds recent Phantom+ matches with each hero, skips those without a stored replay (checked
for free through the salts endpoint, since most recent matches have none), analyzes the rest (5 queries per match,
throttled to 150 per hour) and stores one row per player in `baselines/raw.jsonl`, so every
match also adds data for the other 11 heroes. `baselines/summary.json` holds percentiles per
hero and measure. When it exists, reports add a **How you compare with top-tier players**
table and flag measures where you did worse than 80% of top-tier games (once at least
15 games are collected for that hero).

Measures: deaths per 10 min, share of deaths with no ally within 30 m, team fights
attended and fight damage vs expected (each split before and from 20:00, when top carries start joining
nearly every fight), ultimates per 10 min, enemies caught and allies close
per ultimate, seconds the ultimate sat ready, distance to the nearest ally, souls per
minute at 10 and 20 min, deaths before 10:00, and the rotation measures above. Lane changes
and time out of lane are *style* measures: shown next to top-tier players but never flagged.
After adding measures, `python -m deadlock_review.collect --recompute` re-runs them on every
collected match (cached queries are free); `--recompute-heroes A,B` only re-runs those heroes' rows.

Self-buff ultimates (Venator, Holliday, Yamato, ...) are scored by what you hit in the 12 s after
casting (enemies damaged, damage per 1,000 souls) instead of enemies within range of the cast.
Distance to teammates is measured in the 20 s before each team fight and objective; the
whole-game median is shown as playstyle only, since farming alone on a quiet map is fine.

### Which measures are judged

```bash
python -m deadlock_review.measure_value
```

Checks every measure against winning in the baseline games, **from the same game state**: for
each top-tier row, win above chance = result minus the team's win probability (trained model:
soul lead, objectives, heroes alive) at the time the measure starts counting (0:00 for laning
measures, 20:00 for "from 20:00" ones, 10:00 otherwise). The slope of win above chance per
standard deviation of the measure (within the hero) says how much it matters; the error comes from
a bootstrap over matches. Only measures that point the expected way and clear 2 standard errors are
judged; the rest show as "not judged (no clear link to winning)". Flagged measures are ranked by
their estimated cost: slope x how many standard deviations you were below the median, capped at
15% win chance. Results go to `baselines/measure_value.json`. Part of what a whole-game measure picks
up is still the lead a team builds after the control time, so treat the sizes as upper bounds.

## Item value above expectation (first step towards v3)

```bash
python -m deadlock_review.winprob --matches 5000
```

Raw item win rates mislead: teams that are already winning rarely buy counter items, and teams that
are behind buy them and still lose more often, so counters look bad and late "luxury" items look
great. Following xPetu's approach (judge a decision against the chance of winning at the moment it
was made, i.e. Win Probability Added), this:

1. collects recent Phantom+ matches through the bulk metadata endpoint (winner, item purchase times,
   each player's souls every few minutes; no replay queries),
2. fits a win-probability model: P(win) from the team's soul lead, one logistic regression per
   5-minute window (checked on held-out matches: predicted 20-30% at 20:00 → 28% actual, 90-100% at
   30:00 → 98%),
3. scores every purchase as result minus win chance at the moment of purchase, averaged per item
   (and per item and hero): **wins per 100 above expected**.

Example (5,000 matches): Inhibitor wins 54.7% raw but was bought at 57.3% expected (−2.5);
Spirit Burn 55.6% raw vs 55.4% expected (+0.2); Bullet Resilience 51.7% raw vs 48.4% (+3.3).
The counter-item cards show this number, treat differences inside the 95% margin as "no clear
effect", and use clear effects in the ranking. It is still not proof of cause (who buys an item
also differs), but it removes the biggest bias: being ahead or behind when it was bought.

## Win Probability Added for every event (v3)

`wpa.py` uses the same model, extended with objectives and deaths: a team's chance of winning from
its soul lead (souls every 10 s from the replay), Guardians / Walkers / Base Guardians / Shrines /
the Patron's first phase taken minus lost, and heroes alive minus theirs. One logistic model for the
whole game: objectives have one value each, souls and heroes alive change value with game time.
Fitted on 5,000 Phantom+ matches (held-out Brier 0.176; soul lead alone 0.181).

What it learned, from an even game: +1,000 souls is worth +4% early and +1.5% after 35 min; one more
hero alive ~0 early and +7% at 35 min; a Guardian +1%, a Walker +5%, a Base Guardian +4%, a Shrine +8%,
the Patron's first phase +15% (on top of the souls they give). A death of your team typically costs
under 1% before 20 min and 4-9% after 25 min (souls, objectives and deaths that usually follow).

Every finding is then scored by how much it moved your team's win chance, without counting any
swing twice. Deaths and objectives less than 20 s apart form one episode; its real swing (5 s before
the first event to 15 s after the last) is measured once and split between its events in proportion
to their typical value at that minute (a death: what deaths usually cost then; an objective: the
model's value for it), so the credits add up exactly to the real swing. Findings then take credits:

| Finding | Credit |
|---|---|
| Death | that death's share |
| Objective lost / taken | that objective's share |
| Ultimate | shares of the deaths, within 15 s, of the heroes it caught and your nearby teammates |
| Multi-kill | shares of your kills not already counted in an ultimate ("counted in ..." otherwise) |
| Missed fight | the fight's swing, shared between the teammates who weren't there |
| Fight damage | no claim of its own; the fight's swing is shown as context |

Each side claims an event once (an enemy's death can be their mistake and your play, but not two
of your plays). Mistakes and big plays are ranked by it ("-9.2% win chance"). Findings without a clean window
("3+ deaths before 10:00", "farming while needed") are converted from their old impact score with
this match's ratio between impact and measured swings, and marked as estimates. The report adds a
win-chance chart with the biggest swings and each fight's swing. Limits: the model knows souls, objectives and heroes alive but not items, ultimates ready or positions;
near the end of a game the win chance is close to 100%, so late plays show small numbers.

## Value of a soul per hero

```bash
python -m deadlock_review.winprob --matches 40000 --days 21
python -m deadlock_review.hero_value --min-games 1500
```

Is 5k souls on a support worth as much as 5k on a carry? Split by role (carry / frontliner / support)
the answer was no difference, but per hero it differs. `hero_value.py` extends the win model with,
per hero, how strong the hero is over the game (being in it, early and late) and what souls on that
hero are worth, pulled towards average unless the data says otherwise, with 95% margins.

Held-out check on 40,000 Phantom+ matches (Brier, lower is better): one soul value 0.1814; + hero
strength 0.1713; + per-hero soul values 0.1710. Both help, so the report's win chance uses this model
(`baselines/hero_soul_value.json`). Late game (35 min), souls are worth about 1.3-1.5x average on
Victor, Vindicta, Pocket and Kelvin and about 0.5-0.7x on The Doorman, Dynamo, Abrams and Apollo, whose
power comes more from abilities than from items.

## Role-aware rotation checks

```bash
python -m deadlock_review.expectations
```

Carries spend the early and mid game farming side lanes, so a missed fight or a lost objective isn't
the same mistake for every hero. From the 110 collected top-tier replays, by role and hero in 5-minute
windows: how often players join team fights (when alive), and how often they are farming 100 m+ away
when a teammate needs help. For example, at 10-15 min top carries join 80% of team fights (supports
90%) and are farming away in 51% of "teammate needs help" moments (supports 40%); after 25 min every
role joins almost every fight. "Not in the fight", "farming while your team needed you" and "your
objective fell while you were far away" are weighted by that (hero rate, pulled towards the role
when the hero has few samples), and farming moments are dropped when most top players in your role
would also have been farming and no objective fell.

## Situational items: first on the team or already covered?

```bash
python -m deadlock_review.situational
```

For every counter-item purchase in the 40,000 collected matches: did a teammate already own an item
from the same group (anti-heal, shred, silence, disarm, stun; for resist: the buyer), and did the
buyer's team beat its win chance at the moment of purchase? Wins per 100 above expected:

| Group | First on the team | A teammate already had one |
|---|---|---|
| Silence | -0.4 | -1.8 |
| Disarm | -0.5 | -1.8 |
| Stun | 0.0 | -1.1 |
| Anti-heal | +0.5 | +0.7 |
| Spirit shred | +0.3 | +0.9 |
| Bullet resist (your own) | +0.9 | -0.1 |
| Spirit resist (your own) | +1.3 | +0.8 |

A second crowd-control item on the same team is clearly worse; anti-heal and shred still help when
stacked. Values are also kept per hero and blended with the all-hero numbers by how many purchases the
hero has (weight n / (n + 1000)): Silencer as the team's first silence is +2.2 on Haze and +3.2 on
Wraith but +0.2 over all heroes; Enchanter's Emblem as a first resist item is +6.4 on Haze. The situational-buys cards show each item's number for your situation (first on your team,
already covered, or your first resist item). Limit: the data knows who bought what, not whether the
enemy needed countering.

### Buying vs not buying, in the same situation

Comparing "needed" with "not needed" purchases mixes up different kinds of games (a team facing a
heavy healer is often facing a stronger draft). The fair test, `situational.buy_vs_skip`: at every
5-minute mark from 10:00, take the teams (for resist: players) whose enemy calls for an answer and who
don't have one yet; compare those who bought one in the next 5 minutes with those who didn't, both
against their win chance at that moment. 40,000 Phantom+ matches, wins per 100:

| Situation | Buy vs skip |
|---|---|
| Anti-heal vs an enemy healing more per minute than 80% of players | +5.3 ±1.0 (+5.9 at 10 min, +2.4 at 20, -5.1 at 30) |
| Spirit shred vs 2+ enemies with 25%+ spirit resist from items | +4.6 ±1.9 |
| Bullet shred vs 2+ enemies with 25%+ bullet resist | +3.7 ±1.2 |
| Bullet resist vs a team getting 60%+ of its kills with bullets/melee | +3.3 ±0.6 |
| Spirit resist vs a team getting 60%+ of its kills with abilities | +2.4 ±0.5 |

The situational-buys cards show this number for the minute the need became clear. It is the closest
thing here to "should I buy it": still observational (who buys also differs), but both sides start
from the same moment and state.

## How it works

1. `api.py` fetches metadata, hero/item assets and benchmark stats, and runs replay SQL jobs (submit, poll, download the zstd NDJSON result).
2. `match.py` lines everything up in game time:
   - replay ticks are converted to game seconds by fitting kill ticks against the metadata death times, taking out pauses (the game clock stops during a pause while ticks keep running),
   - hero pawns are matched to players through their controller's hero ID,
   - positions use `cell * 512 - 32768 + vec` in game units (39.37 units ≈ 1 m),
   - ability casts come from `ImportantAbilityUsedEvent`.
3. `analysis.py` runs the rules and produces findings.
4. `report.py` writes the Markdown report.

## Limitations

- Ultimate cooldown includes upgrades and cooldown items, but not on-proc effects (e.g. Indomitable's refund). Items bought while the ultimate is on cooldown are applied from the next cast. Item reductions are stacked multiplicatively.
- Fight damage counts damage only. Healing, barriers and crowd control aren't credited yet, so supports can look low in close fights.
- Only abilities in `ImportantAbilityUsedEvent` are visible. Most ultimates and key abilities are there, but not every cast.
- Positions are sampled once per second.
- Abilities that move a hero (e.g. Doorman's Hotel Guest) make positions misleading; deaths during an enemy ultimate are labelled as such instead of "isolated".
- Impact scores are heuristics, not measured win probability.

## Roadmap

- **v2 – top-tier baselines:** per hero, collect Phantom+ matches and measure normal ranges (distance to teammates, enemies caught per ultimate, farm per minute, item and ability timings). Flag deviations instead of fixed thresholds.
- **v3 – win probability (done: `winprob.py` + `wpa.py`):** train a win-probability model on match states (time, soul difference, objectives, players alive, ultimates ready) from many matches, then score every event by how much it changed the team's chance of winning (Win Probability Added). This is the approach behind xPetu's Coachless for League of Legends. It replaces the hand-made impact score and gives an objective ranking of mistakes for each player and for the team.
