# World Cup 2026 Path Simulator — Project Deep-Dive Notes

Personal reference document compiling how and why every part of this project
works. Written across multiple sessions while building it; compiled here as
one piece for future reference.

---

## Phase 1: Data Layer (`data_fetch.py`)

**What it does:** connects to football-data.org's free API to pull live
World Cup standings, teams, and fixtures.

**Why a class (`FootballDataClient`) instead of standalone functions:** a
class bundles *data* (your API key, an open connection) with *actions*
(the methods). Create it once, and every method call after that
automatically reuses your key — you're not passing it into every function
manually.

**The caching layer — why it exists and how it works:**
```python
def _get(self, endpoint, force_refresh=False):
    cache_path = self._cache_path(endpoint)
    if not force_refresh and cache_path.exists():
        age = time.time() - cache_path.stat().st_mtime
        if age < CACHE_TTL_SECONDS:
            return json.loads(cache_path.read_text())
```
The free tier allows only 10 requests/minute. Re-running the script
repeatedly during development would burn through that fast for data that
barely changes minute to minute. So: first call saves the response to a
local `.json` file; later calls within 10 minutes read from disk instead of
hitting the network.

**The real bug this phase taught:** Windows forbids certain characters in
filenames (`? : * " < > |`). The cache filename was built from the API
endpoint path, which sometimes included a query string like
`?status=SCHEDULED`. That `?` crashed on Windows (fine on Mac/Linux) with
`OSError: Invalid argument`. Classic "works on one machine, breaks on
another" bug — the fix just strips those reserved characters before naming
the cache file.

**Lesson:** code that works on the developer's machine can break on someone
else's for reasons that have nothing to do with logic — environment
differences (here, filesystem rules) are a real category of bug, not a sign
anything is fundamentally wrong with the approach.

---

## Phase 2: Group Stage Monte Carlo Simulator

Three files work together here.

### `team_strength.py` — the data table
A static dictionary mapping team name → FIFA rank (lower number = stronger).
**Why static, not live:** football-data.org doesn't provide FIFA rankings —
only fixtures/standings. Had to source rankings separately. FIFA only
updates rankings every couple of months, so a snapshot is a reasonable
trade — it just goes stale eventually and needs manual refreshing.

The lookup is deliberately defensive:
```python
def get_rank(team_name):
    rank = TEAM_FIFA_RANK.get(team_name)
    if rank is None:
        _unmatched_teams.add(team_name)
        return DEFAULT_RANK_FALLBACK
    return rank
```
`.get()` returns `None` instead of crashing on a missing key (unlike
`dict[key]`, which throws `KeyError`). If a team name doesn't match exactly
(e.g. API says "Cape Verde Islands", table only had "Cape Verde"), the whole
simulation shouldn't die — it assumes a default rank and *remembers* it had
to guess, so you can fix the table later instead of being blindsided.

### `probability_model.py` — the actual math
The core formula is a **logistic function** — the same family used in
logistic regression and Elo-style rating systems:
```python
win_share_a = 1 / (1 + 10 ** (-rank_gap / scale))
```
This guarantees: equal teams → exactly 50/50; a stronger team's win
probability climbs toward 1 but never quite reaches it (real football
always has upset potential, however small).

**`scale` is a tuning dial, not a derived constant.** The first version used
`scale=8`, which made any rank gap bigger than ~25 collapse to near-100%
certainty — checked against test output, `Loss 0.0%` for a top team vs a
weak one. That's unrealistic. Raised to `scale=25` to soften the curve.
**There's no "correct" value from first principles here** — it's calibrated
by checking whether the output probabilities feel sane, the same way a lot
of real-world modeling works: pick a reasonable constant, check the
output, adjust.

A second refinement: draw probability shrinks in lopsided matches (a huge
favorite rarely draws a weak side), with a floor so it never disappears
entirely:
```python
draw_prob = draw_base * max(0.3, 1 - mismatch / 150)
```

### `simulator.py` — the engine
`_simulate_one_group_pass` runs ONE simulated version of a group's
remaining fixtures using `random.choices(..., weights=[...])` — which picks
outcomes *proportionally* to the given probabilities, not uniformly. Run
this 10,000 times, count how often each team finishes in each position,
divide by 10,000 → that's your probability.

**Two real bugs here, both worth remembering:**

1. **Copying state correctly matters.** `sim_table = {team: dict(stats) for
   team, stats in table.items()}` makes independent copies, not references.
   Without this, all 10,000 simulated passes would share and corrupt the
   same underlying data — pass #2 would start from wherever pass #1 left
   off instead of from the real current standings.

2. **The group-name mismatch bug.** The standings API calls a group
   `"Group A"`; the matches API calls the same group `"GROUP_A"`. Code
   comparing these directly always sees them as different things, so every
   remaining match silently failed to match its group and got dropped.
   Result: the "simulation" was just re-sorting the already-locked current
   table 10,000 times with zero randomness — which produced suspicious
   100%/0% results across every group. Confirmed by the fact that testing
   `probability_model.py` alone showed correct variance, but the simulator's
   output didn't change at all after recalibrating it — proof the simulator
   wasn't using match probabilities at all. Fixed by normalizing both
   naming styles to a common key (strip "GROUP" and underscores, keep just
   the letter).

**Lesson:** when combining data from two different sources, check whether
they actually agree on string representations of the same concept — they
often don't, and it won't crash, it'll just silently produce wrong numbers.

---

## Phase 3: Round of 32 Bracket Mapping (`bracket.py`)

The genuinely hard part of the whole project. FIFA's real rule: the top 2
from each of 12 groups (24 teams) qualify automatically; the best 8 of the
remaining 12 third-placed teams fill the rest. Which third-place team lands
in which specific match depends on which *groups* those 8 teams came from —
495 possible combinations, each mapped by FIFA to a specific bracket layout.

**Found FIFA's actual published schedule** (16 fixed matches, by match
number and group-letter slot, e.g. "Match 74: Group E's winner vs. the best
available third-place team from Groups A/B/C/D/F") instead of guessing or
trying to hardcode all 495 combinations. The structure is permanently fixed;
only the team *names* filling each slot are unknown until the group stage
ends.

**The real bug — and the actual lesson of this phase:** the plain-English
description of FIFA's rule ("allocate the highest-ranked available
third-place team, processed in match-number order") is a simplification
that doesn't always work. Traced a real example by hand: greedily assigning
matches 74, 77, 79, 80 in order left Match 81 (needing a team from groups
B/E/F/I/J) with no eligible team remaining — even though a fully valid
8-team assignment existed overall (verified by hand: A→74, G→77, C→79,
K→80, J→81, H→82, F→85, D→87).

This is a classic **bipartite matching problem**: 8 teams, 8 match slots,
each slot only accepts teams from certain groups. Greedily committing to
"the best choice right now" can block a globally valid solution that a more
careful search would find. The fix: **backtracking search** — try the
best-ranked eligible team for a match, and if a *later* match turns out to
have no valid option, undo the most recent choice and try the next
alternative, instead of committing irreversibly.

```python
def backtrack(match_index, remaining_groups):
    if match_index == len(match_numbers):
        return True
    for candidate in qualified:
        if candidate["group"] in eligible_here:
            assignment[match_no] = candidate["group"]
            if backtrack(match_index + 1, remaining_groups - {candidate["group"]}):
                return True
            del assignment[match_no]  # dead end — undo and try the next option
    return False
```

**Lesson:** a rule that sounds simple in plain English ("just pick the best
option each time") can hide a real constraint-satisfaction problem
underneath. When greedy logic occasionally fails for reasons that aren't
obvious from the description, that's usually the signature of needing
actual search/backtracking, not a sign your data is wrong.

---

## Phase 4: Knockout Chained Simulation (`knockout.py`)

This phase is mostly **wiring**, not new conceptual ground — it chains
Phases 2 and 3 together, then repeats the same "simulate one match" idea
through every subsequent knockout round.

**One full simulated tournament**, in order:
1. Simulate every group's remaining matches once (Phase 2's machinery)
2. Feed the resulting final group standings into Phase 3's bracket builder
   → get this universe's actual 16 Round of 32 matchups
3. Simulate each R32 match to get a winner
4. Feed those 16 winners into 8 fixed Round of 16 matches — defined purely
   by *match references* (e.g. "Match 89 = winner of Match 74 vs winner of
   Match 77"), sourced from FIFA's official schedule, so this structure
   never needs to change
5. Repeat through Quarterfinals, Semifinals, and the Final

**Why knockout matches need a different probability function than group
matches:** group matches can end in a draw; knockout matches always
produce a winner (extra time, then penalties). The fix folds the draw
probability 50/50 into both teams' win chances:
```python
p_a_final = p_a + p_draw / 2
p_b_final = p_b + p_draw / 2
```
This is a flagged simplification — penalty shootouts have their own real
dynamics — but a defensible approximation for a learning project rather
than something requiring a separate penalty-shootout model.

**A change that rippled backward into Phase 2:** `_simulate_one_group_pass`
originally only returned the *finishing order* of a group. Phase 3's
bracket builder needs the underlying *stats* (points/GD/goals) to rank
third-place teams against each other. So the function was changed to return
`(order, sim_table)` instead of just `order` — a good example of an earlier
phase needing to expose more of its internal state once a later phase
actually needed it. This is normal; you don't always know everything a
future phase will need when you write the earlier one.

**The "Iran wins the whole tournament" result, and why it wasn't a bug:** a
single test pass showed Iran (FIFA rank ~20) beating the USA, Colombia,
Germany, and Argentina in sequence to become champion. Individually, each
upset was plausible-but-unlikely; chaining four of them is rare but not
impossible. **The actual validation wasn't that one pass — it was the
10,000-run aggregate**, which showed Argentina, Spain, France, England,
Portugal at the top of the championship odds, roughly matching FIFA rank
order. This is the central lesson of Monte Carlo simulation: any single
sample can look bizarre — that's expected, not broken. The signal only
emerges in aggregate, across thousands of samples. Looking at *both*
together (one weird single pass + one sane aggregate) is what actually
confirms the model is sound — looking at only one or the other would have
been misleading either way.

---

## Phase 5: The Dashboard (`export_dashboard.py` + `dashboard/template.html`)

**The data shape, and why opponent percentages are conditional:**
`reached_round_counts[team][round_code]` counts how many of the 10,000
simulations a team appeared in a match at that round — which only happens
if they actually survived every prior round in that simulation. This means
the stat is *automatically* conditional, with no extra logic needed:
"Portugal's chance of facing Spain in the Round of 16" is computed as
`(times faced Spain in R16) / (times reached R16 at all)` — exactly the
"if they win, here's who's next" framing the project set out to answer.

**Why the dashboard is a single self-contained HTML file, not a live
web app:** the data is baked directly into the page as an embedded JSON
blob inside a `<script>` tag:
```python
html = template.replace("__DASHBOARD_DATA_JSON__", json.dumps(data))
```
This means double-clicking the file just works — no server, no `fetch()`
call that could be blocked by browser security rules around local files,
no dependency on the API key being present at viewing time (only at
*generation* time). The tradeoff: it's a frozen snapshot of whatever moment
you ran the export script — see the "real-time updates" discussion for what
it would take to change that.

**Design reasoning (not just code):** color was deliberately restrained to
three accents, each carrying one specific meaning rather than being
decorative — muted pitch-green for "this team is advancing," muted gold
reserved *only* for championship odds (the one number that matters most),
blue only for "this is the currently selected team." Typography used
`Space Grotesk` for team names/headers (distinctive, not a generic system
font) and `JetBrains Mono` for every number, which gives percentages
properly aligned, tabular figures — a small detail, but it's what makes a
data-dense page feel like a real dashboard instead of a webpage with
numbers in it.

---

## Overall lessons that showed up more than once

1. **Environment differences cause real bugs that have nothing to do with
   logic** — Windows filename rules (Phase 1) is the clearest example.
2. **Combining two data sources requires checking they agree on string
   representations of the same concept** — the group-naming mismatch
   (Phase 2) is the clearest example.
3. **A plain-English rule can hide a harder underlying problem** — FIFA's
   "highest-ranked, in match-number order" description sounds like simple
   greedy logic, but the real problem is bipartite matching, which
   sometimes needs backtracking (Phase 3).
4. **Earlier code may need to expose more than it originally did**, once a
   later phase actually needs that information — `_simulate_one_group_pass`
   returning more data once Phase 3 needed it (Phase 4).
5. **Any single Monte Carlo sample can look wrong even when the model is
   correct** — the aggregate across thousands of runs is the real signal,
   not any individual run (Phase 4).
