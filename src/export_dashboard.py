"""
Phase 5: dashboard exporter.

Runs the full Monte Carlo pipeline (Phases 2-4), reshapes the results into
per-team JSON, and injects it into dashboard/template.html to produce a
single self-contained dashboard.html you can open directly in a browser
(no server needed — the data is embedded inline, not fetched separately).

Run this any time standings change and you want a fresh dashboard:
    python src/export_dashboard.py
"""
import json
from datetime import datetime
from pathlib import Path

from data_fetch import FootballDataClient
from simulator import get_group_data
from bracket import get_group_positions
from knockout import run_full_simulation, N_SIMULATIONS_DEFAULT, ROUND_NAMES

ROUND_ORDER = ["R32", "R16", "QF", "SF", "F"]
TOP_OPPONENTS_SHOWN = 5

TEMPLATE_PATH = Path(__file__).parent.parent / "dashboard" / "template.html"
OUTPUT_PATH = Path(__file__).parent.parent / "dashboard" / "index.html"


def _ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def build_team_data(groups: dict, sim_results: dict) -> list[dict]:
    n = sim_results["n_simulations"]
    reached = sim_results["reached_round_counts"]
    opponents = sim_results["opponent_counts"]
    champions = sim_results["champion_counts"]

    teams_data = []
    for letter, data in groups.items():
        table = data["table"]
        positions = get_group_positions(table)
        for position_index, team in enumerate(positions):
            stats = table[team]
            group_status = (
                f"Group {letter} · currently {_ordinal(position_index + 1)}, "
                f"{stats['pts']} pts, GD {stats['gd']:+d}"
            )

            rounds = []
            for code in ROUND_ORDER:
                reach_count = reached.get(team, {}).get(code, 0)
                reach_pct = (reach_count / n) * 100

                opp_list = []
                if reach_count > 0:
                    opp_counter = opponents.get(team, {}).get(code)
                    if opp_counter:
                        top = opp_counter.most_common(TOP_OPPONENTS_SHOWN)
                        for opp_name, opp_count in top:
                            opp_list.append({
                                "name": opp_name,
                                "pct": (opp_count / reach_count) * 100,
                            })
                        shown_total = sum(c for _, c in top)
                        remainder = reach_count - shown_total
                        if remainder > 0:
                            n_others = len(opp_counter) - len(top)
                            opp_list.append({
                                "name": f"+{n_others} other team{'s' if n_others != 1 else ''}",
                                "pct": (remainder / reach_count) * 100,
                            })

                rounds.append({
                    "code": code,
                    "label": ROUND_NAMES[code],
                    "reach_pct": reach_pct,
                    "opponents": opp_list,
                })

            champion_pct = (champions.get(team, 0) / n) * 100

            teams_data.append({
                "name": team,
                "group_status": group_status,
                "rounds": rounds,
                "champion_pct": champion_pct,
            })

    teams_data.sort(key=lambda t: (-t["champion_pct"], -t["rounds"][0]["reach_pct"]))
    return teams_data


def export_dashboard(n_simulations: int = N_SIMULATIONS_DEFAULT, refresh_seconds: int = 900) -> Path:
    print(f"Fetching live standings...")
    client = FootballDataClient()
    groups = get_group_data(client)

    print(f"Running {n_simulations:,} full tournament simulations "
          f"(this is the slow part — groups + 16 knockout rounds, repeated)...")
    sim_results = run_full_simulation(groups=groups, n_simulations=n_simulations)

    print("Shaping results into dashboard data...")
    teams_data = build_team_data(groups, sim_results)

    dashboard_json = json.dumps({"teams": teams_data})

    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    html = (
        template
        .replace("__DASHBOARD_DATA_JSON__", dashboard_json)
        .replace("__N_SIMULATIONS__", f"{n_simulations:,}")
        .replace("__GENERATED_AT__", datetime.now().strftime("%Y-%m-%d %H:%M"))
        .replace("__REFRESH_SECONDS__", str(refresh_seconds))
        .replace("__REFRESH_MINUTES__", str(round(refresh_seconds / 60)))
    )

    OUTPUT_PATH.parent.mkdir(exist_ok=True)
    OUTPUT_PATH.write_text(html, encoding="utf-8")
    print(f"\nDone. Open this file in your browser:\n  {OUTPUT_PATH.resolve()}")
    return OUTPUT_PATH


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Generate the WC26 dashboard")
    parser.add_argument("--simulations", type=int, default=N_SIMULATIONS_DEFAULT,
                         help="Number of Monte Carlo runs (default 10,000). "
                              "Use a smaller number (e.g. 3000) for faster "
                              "scheduled background refreshes.")
    parser.add_argument("--refresh-seconds", type=int, default=900,
                         help="How often the open dashboard page auto-reloads "
                              "itself, in seconds (default 900 = 15 min). "
                              "Should roughly match how often you schedule "
                              "this script to actually re-run.")
    args = parser.parse_args()
    export_dashboard(n_simulations=args.simulations, refresh_seconds=args.refresh_seconds)
