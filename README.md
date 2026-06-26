# World Cup 2026 Path Simulator

Learning project: simulate every team's probabilistic path through the WC26
bracket (Round of 32 -> Final) based on live group results.

## Why this is structured in phases
The hard part isn't fetching data — it's the bracket logic. 12 groups x 4 teams,
top 2 advance automatically, plus the best 8 of 12 third-placed teams advance
into a Round of 32 whose exact matchups depend on *which* groups those eight
third-place teams come from. FIFA pre-defines this in a slot table. We build
that table ourselves in Phase 3.

## Setup

1. Register for a free API key: https://www.football-data.org/client/register
2. `pip install -r requirements.txt --break-system-packages`
3. Copy `.env.example` to `.env` and paste your key into `FOOTBALL_DATA_API_KEY`
4. Run `python src/data_fetch.py` to test the connection (prints groups + standings)

## Phases
- [x] Phase 1: Data layer (fetch live groups/standings/fixtures) — DONE, tested, working
- [x] Phase 2: Group stage Monte Carlo simulator — DONE, TESTED, WORKING CORRECTLY.
- [x] Phase 3: Round of 32 bracket slot mapping — DONE, TESTED, WORKING CORRECTLY.
- [x] Phase 4: Knockout chained simulation — DONE, TESTED, WORKING CORRECTLY.
      10,000-run aggregate: Argentina 15.2%, Spain 13.2%, France 11.4%, England
      10.7%, Portugal 8.6%, Brazil 7.3% — top 10 dominated by strong teams,
      roughly FIFA-rank-ordered. The single-pass test showed Iran winning the
      whole tournament via a long-shot upset chain — confirmed this is
      expected Monte Carlo variance (any single sample can look odd; the
      aggregate is the real signal), not a bug.
- [ ] Phase 5: Dashboard — CODE WRITTEN, NOT YET TESTED ON REAL DATA.
      New files: dashboard/template.html (the actual page — dark, restrained
      3-accent design: muted pitch-green for "advancing", muted gold for
      champion odds only, blue only for the active/selected state) and
      src/export_dashboard.py (runs the full pipeline, shapes results into
      JSON, injects into the template, writes dashboard/dashboard.html).
      Verified templating mechanics with mock data (valid JSON, no leftover
      placeholders) — but NOT yet run against real live data.
      ALL 5 PHASES NOW HAVE CODE WRITTEN. This is the final integration test.

## Status log (newest first)
- 2026-06-24 (Phase 5): Built the dashboard. dashboard/template.html (page
  shell + JS render logic) + src/export_dashboard.py (runs full pipeline,
  shapes per-team data, injects JSON into template, writes
  dashboard/dashboard.html). knockout.py's run_full_simulation() modified to
  accept pre-fetched groups data (avoids a redundant API call between the
  exporter and the simulation itself). Verified templating with mock data —
  JSON injects cleanly, no leftover placeholders. NOT YET TESTED against
  real data. Next action: move export_dashboard.py into src/ and the whole
  dashboard/ folder (with template.html inside it) into the project root,
  then run `python src/export_dashboard.py` — expect it to take noticeably
  longer than previous tests (full pipeline x 10,000), then open the
  resulting dashboard/dashboard.html directly in a browser.
- 2026-06-24: Phase 3 written — bracket.py. Found FIFA's actual published
  Round of 32 schedule (16 fixed matches by group letter/position) via
  fifa.com and corroborating sources, so we encode the REAL structure
  instead of guessing. NOT yet run on Sundar's machine.
- 2026-06-23 (later): Phase 2 written — team_strength.py (static FIFA rank
  snapshot, June 2026), probability_model.py (logistic win/draw/loss formula
  from rank gap, recalibrated scale 8->25 + draw-shrink for blowouts after
  first test run showed unrealistic certainty), simulator.py (Monte Carlo
  group simulator, 10k passes/group).
- 2026-06-23: Phase 1 confirmed working end-to-end on Windows. Fixed a bug where
  cache filenames containing "?" (from query strings like ?status=SCHEDULED) crashed
  on Windows (invalid filename chars). Live standings + fixtures confirmed pulling
  real data (Mexico/Canada group standings, Portugal vs Uzbekistan fixture, etc).


## Documentation
- [ ] TODO (now that all 5 phases have code): compile all phase deep-dive
      explanations into a single reference document for Sundar's learning
      notes. Phases explained in chat so far: 1 (data layer), 2 (Monte Carlo
      simulator), 3 (bracket structure + backtracking matching). Phase 4 and
      5 deep-dives haven't happened (Sundar chose to build straight through
      both times). Compile whenever requested.

## Environment notes
- Windows, PowerShell, Python 3.12.10
- Project lives at C:\Users\rashm\wc26-dashboard
- pip install does NOT need --break-system-packages on Windows (that's Linux-only)
- football-data.org free tier: 10 req/min, World Cup included, scores delayed (fine for us)

