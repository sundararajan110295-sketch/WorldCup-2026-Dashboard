"""
Phase 4: knockout stage chained simulation.

This is where everything built so far gets wired together. One full
"simulated universe" of the tournament works like this:

1. Simulate every group's remaining matches once (Phase 2's machinery)
2. Feed the resulting final group tables into Phase 3's bracket builder
   to get the real 16 Round of 32 matchups for THIS simulated universe
3. Simulate each Round of 32 match to get a winner
4. Those 16 winners feed into 8 fixed Round of 16 matches (structure
   below, sourced from FIFA's official schedule — winner-of-match
   references, not team names, so it never needs updating)
5. Repeat the same idea through Quarterfinals, Semifinals, and the Final

Do this once -> one possible tournament outcome. Do it 10,000 times ->
a probability distribution over every team's path, which is the actual
point of this whole project.
"""
import random
from collections import Counter, defaultdict

from data_fetch import FootballDataClient
from probability_model import match_probabilities
from team_strength import get_rank
from simulator import get_group_data, _simulate_one_group_pass
from bracket import build_r32_bracket

# Each entry: (match_no, references_match_a, references_match_b)
# means "winner of match references_match_a vs winner of references_match_b".
# Sourced directly from FIFA's official published schedule — this structure
# is fixed and never needs to change, only the team names flowing through it.
ROUND_OF_16 = [
    (89, 74, 77), (90, 73, 75), (91, 76, 78), (92, 79, 80),
    (93, 83, 84), (94, 81, 82), (95, 86, 88), (96, 85, 87),
]
QUARTERFINALS = [
    (97, 89, 90), (98, 93, 94), (99, 91, 92), (100, 95, 96),
]
SEMIFINALS = [
    (101, 97, 98), (102, 99, 100),
]
FINAL = [
    (104, 101, 102),
]
# Third-place playoff uses the two SEMIFINAL LOSERS, not winners — handled
# as a special case, kept separate since it doesn't affect the title path.
THIRD_PLACE_PLAYOFF = (103, 101, 102)

ROUND_NAMES = {
    "R32": "Round of 32",
    "R16": "Round of 16",
    "QF": "Quarterfinal",
    "SF": "Semifinal",
    "F": "Final",
}

N_SIMULATIONS_DEFAULT = 10_000


def simulate_match_winner(team_a: str, team_b: str) -> str:
    """
    Knockout matches always produce a winner (extra time, then penalties
    if still level) — there's no draw outcome to carry forward. We reuse
    the same win/draw/loss model from the group stage, then fold the draw
    probability 50/50 into both teams' win chances. This is a real
    simplification: penalty shootouts have their own dynamics (some
    research suggests a slight nudge toward the higher-ranked team, e.g.
    composure under pressure), but a 50/50 split of the "this was close"
    probability mass is a defensible approximation for a learning project.
    """
    rank_a, rank_b = get_rank(team_a), get_rank(team_b)
    p_a, p_draw, p_b = match_probabilities(rank_a, rank_b)
    p_a_final = p_a + p_draw / 2
    p_b_final = p_b + p_draw / 2
    return random.choices([team_a, team_b], weights=[p_a_final, p_b_final])[0]


def simulate_one_full_tournament(groups: dict) -> dict:
    """
    groups: output of simulator.get_group_data() — { letter: {"table":...,
    "remaining_matches":...} }

    Returns { match_no: {"home": str, "away": str, "winner": str} } for
    every knockout match (R32 through Final), plus a "champion" key.
    """
    # Step 1: simulate every group once, capturing BOTH the finishing
    # order (not used directly here) and the underlying stats table
    # (which bracket.py needs to rank third-place teams).
    simulated_group_tables = {}
    for letter, data in groups.items():
        _, sim_table = _simulate_one_group_pass(data["table"], data["remaining_matches"])
        simulated_group_tables[letter] = {"table": sim_table}

    # Step 2: build this universe's real Round of 32 matchups
    r32_matches = build_r32_bracket(simulated_group_tables)

    match_results = {}
    for m in r32_matches:
        winner = simulate_match_winner(m["home_team"], m["away_team"])
        match_results[m["match_no"]] = {
            "home": m["home_team"], "away": m["away_team"], "winner": winner
        }

    # Step 3: chain forward through every subsequent round the same way —
    # look up the previous two matches' winners, simulate, store, repeat.
    for round_definition in (ROUND_OF_16, QUARTERFINALS, SEMIFINALS, FINAL):
        for match_no, ref_a, ref_b in round_definition:
            home = match_results[ref_a]["winner"]
            away = match_results[ref_b]["winner"]
            winner = simulate_match_winner(home, away)
            match_results[match_no] = {"home": home, "away": away, "winner": winner}

    match_results["champion"] = match_results[104]["winner"]
    return match_results


def _round_name_for_match(match_no: int) -> str:
    if match_no <= 88:
        return "R32"
    if match_no <= 96:
        return "R16"
    if match_no <= 100:
        return "QF"
    if match_no <= 102:
        return "SF"
    return "F"  # 104 (103 is the third-place playoff, excluded from path stats)


def run_full_simulation(groups: dict | None = None, n_simulations: int = N_SIMULATIONS_DEFAULT) -> dict:
    """
    Runs the entire tournament n_simulations times and aggregates,
    per team, per round:
      - how often they reached that round at all
      - who they faced in that round, and how often (conditional on
        having reached it)
      - how often they won the whole thing

    groups: optionally pass already-fetched data (from
    simulator.get_group_data()) to avoid hitting the API again — useful
    when a caller (like the dashboard exporter) already fetched it for
    its own purposes. If None, fetches fresh.

    Returns: {
        "champion_counts": Counter(team -> times won it all),
        "reached_round_counts": {team: {round_code: count}},
        "opponent_counts": {team: {round_code: Counter(opponent -> count)}},
        "n_simulations": int,
    }
    """
    if groups is None:
        client = FootballDataClient()
        groups = get_group_data(client)

    champion_counts = Counter()
    reached_round_counts = defaultdict(lambda: defaultdict(int))
    opponent_counts = defaultdict(lambda: defaultdict(Counter))

    for _ in range(n_simulations):
        results = simulate_one_full_tournament(groups)
        champion_counts[results["champion"]] += 1

        for match_no, info in results.items():
            if match_no in ("champion",):
                continue
            if match_no == 103:
                continue  # third-place playoff, not part of the title path
            round_code = _round_name_for_match(match_no)
            home, away = info["home"], info["away"]
            reached_round_counts[home][round_code] += 1
            reached_round_counts[away][round_code] += 1
            opponent_counts[home][round_code][away] += 1
            opponent_counts[away][round_code][home] += 1

    return {
        "champion_counts": champion_counts,
        "reached_round_counts": reached_round_counts,
        "opponent_counts": opponent_counts,
        "n_simulations": n_simulations,
    }


if __name__ == "__main__":
    print("=== Single-pass sanity test: simulating ONE full tournament ===\n")
    client = FootballDataClient()
    groups = get_group_data(client)
    one_pass = simulate_one_full_tournament(groups)

    for match_no in sorted(k for k in one_pass if isinstance(k, int)):
        info = one_pass[match_no]
        round_label = ROUND_NAMES.get(_round_name_for_match(match_no), "3rd place")
        print(f"  [{round_label:14s}] Match {match_no}: {info['home']} vs "
              f"{info['away']} -> {info['winner']}")
    print(f"\n  CHAMPION (this one simulated universe): {one_pass['champion']}\n")

    print(f"=== Full Monte Carlo run ({N_SIMULATIONS_DEFAULT:,} tournaments) ===")
    print("This takes a little while — simulating the entire bracket, not just groups.\n")
    full_results = run_full_simulation()
    n = full_results["n_simulations"]

    print("Top 10 teams by chance of winning the World Cup:")
    for team, count in full_results["champion_counts"].most_common(10):
        print(f"  {team:20s} {count/n:.2%}")

    print("\n(Sanity check: stronger teams — Argentina, Spain, France, etc. — "
          "should cluster near the top. If a weak team is winning most "
          "simulations, something is wrong.)")
