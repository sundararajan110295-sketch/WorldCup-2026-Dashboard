"""
Phase 2, part A: team strength data.

football-data.org gives us standings and fixtures, but NOT FIFA rankings.
So this is a manually-maintained snapshot, sourced from FIFA's official
ranking published 11 June 2026 (next official update: 20 July 2026 —
rankings don't move fast, so a static snapshot is a reasonable
approximation, not a live dependency).

Lower number = stronger team (rank 1 = Argentina = best).

If you want to refresh this later: search "FIFA World Ranking" for the
latest list and update the numbers below.
"""

TEAM_FIFA_RANK = {
    "Argentina": 1, "Spain": 2, "France": 3, "England": 4, "Portugal": 5,
    "Brazil": 6, "Morocco": 7, "Netherlands": 8, "Belgium": 9, "Germany": 10,
    "Croatia": 11, "Italy": 12, "Colombia": 13, "Mexico": 14, "Senegal": 15,
    "Uruguay": 16, "United States": 17, "USA": 17, "Japan": 18,
    "Switzerland": 19, "Iran": 20, "Denmark": 21, "Turkey": 22, "Türkiye": 22,
    "Ecuador": 23, "Austria": 24, "South Korea": 25, "Korea Republic": 25,
    "Nigeria": 26, "Australia": 27, "Algeria": 28, "Egypt": 29, "Canada": 30,
    "Norway": 31, "Ukraine": 32, "Ivory Coast": 33, "Côte d'Ivoire": 33,
    "Panama": 34, "Russia": 35, "Poland": 36, "Wales": 37, "Sweden": 38,
    "Hungary": 39, "Czechia": 40, "Czech Republic": 40, "Paraguay": 41,
    "Scotland": 42, "Serbia": 43, "Cameroon": 44, "Tunisia": 45,
    "DR Congo": 46, "Congo DR": 46, "Slovakia": 47, "Greece": 48,
    "Venezuela": 49, "Uzbekistan": 50,
    # Qualified teams ranked outside the top 50 (FIFA "honorable mentions"
    # for WC26 qualifiers):
    "Qatar": 56, "Iraq": 57, "South Africa": 60, "Saudi Arabia": 61,
    "Jordan": 63, "Bosnia-Herzegovina": 64, "Bosnia and Herzegovina": 64,
    "Cape Verde": 67, "Cape Verde Islands": 67, "Ghana": 73, "Curaçao": 82, "Curacao": 82,
    "Haiti": 83, "New Zealand": 85,
}

# Used when a team from the live API isn't found in the table above
# (name mismatch, or a team I missed). Mid-table-ish, not a disaster default.
DEFAULT_RANK_FALLBACK = 90

# Collected at runtime so you can see exactly which teams fell back —
# fix these by adding the API's exact spelling to TEAM_FIFA_RANK above.
_unmatched_teams: set[str] = set()


def get_rank(team_name: str) -> int:
    rank = TEAM_FIFA_RANK.get(team_name)
    if rank is None:
        _unmatched_teams.add(team_name)
        return DEFAULT_RANK_FALLBACK
    return rank


def get_unmatched_teams() -> set[str]:
    """Call this after a simulation run to see which team names didn't match."""
    return _unmatched_teams
