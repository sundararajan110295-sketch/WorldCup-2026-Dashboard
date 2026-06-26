"""
Phase 2, part C: the Monte Carlo group simulator.

The idea: we can't know the outcome of remaining group matches, but we CAN
simulate them thousands of times using our probability model, and count how
often each team finishes 1st / 2nd / 3rd / 4th in their group. That
frequency, across thousands of simulated "parallel universes", IS the
probability.

Example: if Portugal finishes 1st in 7,300 out of 10,000 simulated group
stages, our estimate is "Portugal has a 73% chance of finishing 1st."

This file does NOT touch the network. It takes data already fetched by
data_fetch.py and runs pure computation on it.
"""
import random
from collections import defaultdict

from data_fetch import FootballDataClient
from probability_model import match_probabilities
from team_strength import get_rank, get_unmatched_teams

N_SIMULATIONS_DEFAULT = 10_000


def _normalize_group_key(raw_group_value: str) -> str | None:
    """
    The standings endpoint labels groups as "Group A". The matches endpoint
    labels the SAME group as "GROUP_A". Different strings, same group —
    without normalizing both to a common key, every match silently fails
    to match its group and gets dropped (which is exactly what happened:
    remaining_matches ended up empty for every group, so the "simulation"
    was just re-sorting the already-locked-in table every time — hence the
    suspicious 100%/0% results).
    """
    if not raw_group_value:
        return None
    return raw_group_value.upper().replace("GROUP", "").replace("_", "").strip()


def get_group_data(client: FootballDataClient) -> dict:
    """
    Returns: { normalized_key: {
        "display_name": str,   # e.g. "Group A", for printing
        "table": {team_name: {"pts": int, "gd": int, "gf": int}},
        "remaining_matches": [(home_name, away_name), ...]
    }}
    """
    standings = client.get_standings()
    groups = {}
    for group_entry in standings:
        raw_name = group_entry.get("group")
        key = _normalize_group_key(raw_name)
        if not key:
            continue
        table = {}
        for row in group_entry.get("table", []):
            table[row["team"]["name"]] = {
                "pts": row["points"],
                "gd": row["goalDifference"],
                "gf": row["goalsFor"],
            }
        groups[key] = {"display_name": raw_name, "table": table, "remaining_matches": []}

    all_matches = client.get_matches()
    for m in all_matches:
        key = _normalize_group_key(m.get("group"))
        if key not in groups:
            continue
        if m.get("status") in ("FINISHED",):
            continue  # already played, already reflected in current table
        home = m["homeTeam"]["name"]
        away = m["awayTeam"]["name"]
        groups[key]["remaining_matches"].append((home, away))

    return groups


def _simulate_one_group_pass(table: dict, remaining_matches: list) -> tuple[list[str], dict]:
    """
    Runs ONE simulated version of the remaining fixtures, applies the
    results on top of the current table, and returns:
      - teams ordered 1st -> last by the standard pts -> GD -> GF tie-break
      - the full simulated stats table (needed by Phase 4 to feed Phase 3's
        bracket builder, which ranks third-place teams using these stats)

    Goal counts for simulated matches are a simplification (not modeled
    from real scoring rates) — just enough to make goal difference
    tie-breaks behave sensibly. This is a known simplification, not a
    claim of scoring accuracy.
    """
    sim_table = {team: dict(stats) for team, stats in table.items()}

    for home, away in remaining_matches:
        rank_home = get_rank(home)
        rank_away = get_rank(away)
        p_home, p_draw, p_away = match_probabilities(rank_home, rank_away)

        outcome = random.choices(
            ["home", "draw", "away"], weights=[p_home, p_draw, p_away]
        )[0]

        if outcome == "draw":
            goals = random.choice([0, 1, 2])
            home_goals = away_goals = goals
            sim_table[home]["pts"] += 1
            sim_table[away]["pts"] += 1
        else:
            winner, loser = (home, away) if outcome == "home" else (away, home)
            margin = random.choice([1, 1, 1, 2, 2, 3])  # mostly 1-goal wins
            loser_goals = random.choice([0, 0, 1])
            winner_goals = loser_goals + margin
            sim_table[winner]["pts"] += 3
            if outcome == "home":
                home_goals, away_goals = winner_goals, loser_goals
            else:
                home_goals, away_goals = loser_goals, winner_goals

        sim_table[home]["gf"] += home_goals
        sim_table[away]["gf"] += away_goals
        sim_table[home]["gd"] += home_goals - away_goals
        sim_table[away]["gd"] += away_goals - home_goals

    ranked = sorted(
        sim_table.items(),
        key=lambda item: (item[1]["pts"], item[1]["gd"], item[1]["gf"]),
        reverse=True,
    )
    order = [team for team, _ in ranked]
    return order, sim_table


def simulate_group(
    table: dict, remaining_matches: list, n_simulations: int = N_SIMULATIONS_DEFAULT
) -> dict:
    """
    Returns { team_name: [p_finish_1st, p_finish_2nd, p_finish_3rd, p_finish_4th] }
    """
    teams = list(table.keys())
    finish_counts = {team: [0, 0, 0, 0] for team in teams}

    for _ in range(n_simulations):
        order, _ = _simulate_one_group_pass(table, remaining_matches)
        for position, team in enumerate(order):
            finish_counts[team][position] += 1

    return {
        team: [count / n_simulations for count in counts]
        for team, counts in finish_counts.items()
    }


def simulate_all_groups(n_simulations: int = N_SIMULATIONS_DEFAULT) -> dict:
    """Returns { display_name: { team_name: [p1, p2, p3, p4] } }"""
    client = FootballDataClient()
    groups = get_group_data(client)

    results = {}
    for key, data in groups.items():
        results[data["display_name"]] = simulate_group(
            data["table"], data["remaining_matches"], n_simulations
        )
    return results


if __name__ == "__main__":
    print(f"Running Monte Carlo group simulation ({N_SIMULATIONS_DEFAULT:,} passes per group)...\n")
    all_results = simulate_all_groups()

    for group_name, team_probs in sorted(all_results.items()):
        print(f"=== {group_name} ===")
        # Sort teams by their chance of finishing 1st, descending
        for team, probs in sorted(team_probs.items(), key=lambda x: -x[1][0]):
            p1, p2, p3, p4 = probs
            print(
                f"  {team:20s} 1st:{p1:5.1%}  2nd:{p2:5.1%}  "
                f"3rd:{p3:5.1%}  4th:{p4:5.1%}"
            )
        print()

    unmatched = get_unmatched_teams()
    if unmatched:
        print("⚠️  These teams used the fallback rank (not found in team_strength.py):")
        for team in sorted(unmatched):
            print(f"   - {team}")
        print("   Fix: add their exact API name to TEAM_FIFA_RANK in team_strength.py")
