"""
Phase 3: Round of 32 bracket structure.

This is the hard part of the whole project. Source: FIFA's own published
schedule (fifa.com/.../knockout-stage-match-schedule-bracket) plus
corroborating reporting (Sky Sports, BBC). Two facts make this codeable
instead of needing all 495 scenarios hardcoded:

1. The 16 Round of 32 matches are COMPLETELY FIXED by group letter and
   position (winner/runner-up/third) — only the team NAMES are unknown
   until the group stage finishes, the STRUCTURE never changes.

2. FIFA's allocation rule for third-placed teams is a simple, statable
   algorithm: "the highest-ranked available third-placed team is
   allocated to each match needing one, processed in increasing match
   number order." That's it — no need to hardcode the 495 scenario table,
   just implement that one rule correctly.

Match slot notation:
  ("W", "A")              -> Group A's winner
  ("RU", "A")              -> Group A's runner-up
  ("THIRD", ["A","B","C"]) -> the best still-available qualified
                              third-placed team from groups A, B, or C
"""
from itertools import groupby

from team_strength import get_rank

# The 16 Round of 32 matches, in FIFA's official match-number order.
# This structure does NOT change — only which actual team fills each
# slot changes, once the group stage finishes.
R32_MATCHES = [
    {"match_no": 73, "home": ("RU", "A"), "away": ("RU", "B")},
    {"match_no": 74, "home": ("W", "E"), "away": ("THIRD", ["A", "B", "C", "D", "F"])},
    {"match_no": 75, "home": ("W", "F"), "away": ("RU", "C")},
    {"match_no": 76, "home": ("W", "C"), "away": ("RU", "F")},
    {"match_no": 77, "home": ("W", "I"), "away": ("THIRD", ["C", "D", "F", "G", "H"])},
    {"match_no": 78, "home": ("RU", "E"), "away": ("RU", "I")},
    {"match_no": 79, "home": ("W", "A"), "away": ("THIRD", ["C", "E", "F", "H", "I"])},
    {"match_no": 80, "home": ("W", "L"), "away": ("THIRD", ["E", "H", "I", "J", "K"])},
    {"match_no": 81, "home": ("W", "D"), "away": ("THIRD", ["B", "E", "F", "I", "J"])},
    {"match_no": 82, "home": ("W", "G"), "away": ("THIRD", ["A", "E", "H", "I", "J"])},
    {"match_no": 83, "home": ("RU", "K"), "away": ("RU", "L")},
    {"match_no": 84, "home": ("W", "H"), "away": ("RU", "J")},
    {"match_no": 85, "home": ("W", "B"), "away": ("THIRD", ["E", "F", "G", "I", "J"])},
    {"match_no": 86, "home": ("W", "J"), "away": ("RU", "H")},
    {"match_no": 87, "home": ("W", "K"), "away": ("THIRD", ["D", "E", "I", "J", "L"])},
    {"match_no": 88, "home": ("RU", "D"), "away": ("RU", "G")},
]


def get_group_positions(table: dict) -> list[str]:
    """
    Same tie-break sort used in simulator.py: pts -> GD -> GF, best first.
    Returns team names ordered [1st, 2nd, 3rd, 4th].
    Re-implemented here (not imported) so this file has zero dependency
    on simulator.py — bracket logic should work given ANY finished group
    table, whether it came from a live API snapshot or a single Monte
    Carlo pass.
    """
    ranked = sorted(
        table.items(),
        key=lambda item: (item[1]["pts"], item[1]["gd"], item[1]["gf"]),
        reverse=True,
    )
    return [team for team, _ in ranked]


def rank_third_place_teams(groups: dict) -> list[dict]:
    """
    groups: { group_letter: {"table": {team: {"pts","gd","gf"}}, ...} }

    Ranks all 12 third-placed teams against each other and returns them
    best-first. Real FIFA criteria are points -> GD -> GS -> fair play
    score -> FIFA ranking. We don't have fair play (yellow/red card) data
    from football-data.org's free tier, so we skip straight from goals
    scored to FIFA ranking as the tiebreak. This is a known, documented
    simplification — flagged here rather than silently guessed.
    """
    thirds = []
    for letter, data in groups.items():
        positions = get_group_positions(data["table"])
        if len(positions) < 3:
            continue  # incomplete group data, skip defensively
        third_team = positions[2]
        stats = data["table"][third_team]
        thirds.append({
            "group": letter,
            "team": third_team,
            "pts": stats["pts"],
            "gd": stats["gd"],
            "gf": stats["gf"],
            "fifa_rank": get_rank(third_team),  # lower is better
        })

    thirds.sort(key=lambda t: (-t["pts"], -t["gd"], -t["gf"], t["fifa_rank"]))
    return thirds


def assign_third_place_slots(ranked_thirds: list[dict]) -> dict[int, str]:
    """
    Assigns the top 8 ranked third-placed teams to the 8 matches that need
    one, respecting each match's eligible-groups constraint.

    IMPORTANT: this is NOT simple greedy-by-match-number, even though
    that's how the rule is often described in plain English. Pure greedy
    can paint itself into a corner — picking the best available team for
    an early match can use up the only team eligible for a LATER match,
    even when a fully valid assignment exists overall. (Confirmed this
    happens for real combinations, not just edge cases — see README log.)

    This is a classic bipartite matching problem: 8 teams, 8 matches, each
    match only accepts teams from a specific set of groups. The correct
    way to solve it is backtracking search — try the best-ranked eligible
    team for each match in turn, but if a later match turns out to have
    NO valid option, undo the most recent choice and try the next-best
    alternative instead, rather than committing irreversibly.

    We don't have FIFA's actual proprietary 495-row table, so this is our
    best-effort reconstruction of their intent: prioritize giving
    higher-ranked teams to earlier (more prestigious) matches, while
    guaranteeing every match still gets a valid team.
    """
    qualified = ranked_thirds[:8]
    team_by_group = {t["group"]: t["team"] for t in qualified}

    third_place_matches = sorted(
        (m for m in R32_MATCHES if m["away"][0] == "THIRD"),
        key=lambda m: m["match_no"],
    )
    match_numbers = [m["match_no"] for m in third_place_matches]
    eligible_groups_by_match = {
        m["match_no"]: set(m["away"][1]) for m in third_place_matches
    }

    assignment: dict[int, str] = {}  # match_no -> group letter

    def backtrack(match_index: int, remaining_groups: set) -> bool:
        if match_index == len(match_numbers):
            return True  # every match successfully assigned

        match_no = match_numbers[match_index]
        eligible_here = eligible_groups_by_match[match_no] & remaining_groups

        # Try candidates best-rank-first (qualified is already sorted that way)
        for candidate in qualified:
            group = candidate["group"]
            if group not in eligible_here:
                continue
            assignment[match_no] = group
            if backtrack(match_index + 1, remaining_groups - {group}):
                return True
            del assignment[match_no]  # that choice led to a dead end — undo, try next

        return False  # no candidate works for this match given prior choices

    all_groups = set(team_by_group.keys())
    success = backtrack(0, all_groups)

    if not success:
        raise RuntimeError(
            "No valid third-place assignment exists for this combination of "
            "qualifying groups. This would mean either a genuine data error "
            "in R32_MATCHES' eligible-groups lists, or (less likely) a real "
            "edge case FIFA's actual table resolves differently than ours."
        )

    return {match_no: team_by_group[group] for match_no, group in assignment.items()}


def build_r32_bracket(groups: dict) -> list[dict]:
    """
    groups: { group_letter: {"table": {...}} } — same shape Phase 2's
    get_group_data() produces (minus the remaining_matches key, which
    bracket logic doesn't need).

    Returns a list of { match_no, home_team, away_team } for all 16
    Round of 32 matches, fully resolved to actual team names.
    """
    winners, runners_up = {}, {}
    for letter, data in groups.items():
        positions = get_group_positions(data["table"])
        winners[letter] = positions[0]
        runners_up[letter] = positions[1]

    ranked_thirds = rank_third_place_teams(groups)
    third_place_assignments = assign_third_place_slots(ranked_thirds)

    def resolve(slot):
        kind, value = slot
        if kind == "W":
            return winners[value]
        if kind == "RU":
            return runners_up[value]
        if kind == "THIRD":
            # value is the eligible-groups list; the actual assigned team
            # is looked up by match number elsewhere, so this branch is
            # only reachable via the dedicated lookup below.
            raise ValueError("THIRD slots must be resolved via match_no, not directly")

    bracket = []
    for match in R32_MATCHES:
        home = resolve(match["home"]) if match["home"][0] != "THIRD" else \
            third_place_assignments[match["match_no"]]
        away = resolve(match["away"]) if match["away"][0] != "THIRD" else \
            third_place_assignments[match["match_no"]]
        bracket.append({
            "match_no": match["match_no"],
            "home_team": home,
            "away_team": away,
        })

    return bracket


if __name__ == "__main__":
    from data_fetch import FootballDataClient
    from simulator import get_group_data

    print("Building Round of 32 bracket from CURRENT (in-progress) standings.")
    print("NOTE: the group stage isn't finished yet, so this is a PREVIEW —")
    print("it shows what the bracket would look like if today's standings")
    print("were final. Treat it as a structure/logic test, not a real result.\n")

    client = FootballDataClient()
    groups = get_group_data(client)
    # build_r32_bracket only needs "table", strip remaining_matches for clarity
    groups_table_only = {k: {"table": v["table"]} for k, v in groups.items()}

    print("=== Third-place team ranking (best to worst) ===")
    ranked_thirds = rank_third_place_teams(groups_table_only)
    for i, t in enumerate(ranked_thirds, start=1):
        qualifies = "ADVANCES" if i <= 8 else "eliminated"
        print(f"  {i:2d}. {t['team']:20s} (Group {t['group']}) "
              f"Pts{t['pts']} GD{t['gd']:+d} GF{t['gf']} FIFA#{t['fifa_rank']} "
              f"-> {qualifies}")

    print("\n=== Round of 32 bracket ===")
    bracket = build_r32_bracket(groups_table_only)
    for match in bracket:
        print(f"  Match {match['match_no']}: {match['home_team']} vs {match['away_team']}")
