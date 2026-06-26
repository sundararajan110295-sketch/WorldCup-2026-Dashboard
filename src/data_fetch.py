"""
Phase 1: Data layer.

Thin client over football-data.org's v4 API, scoped to the World Cup
competition. Caches every response to disk so repeated runs during
development don't burn your 10-requests/minute free-tier budget.

Usage:
    python src/data_fetch.py
"""
import json
import os
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://api.football-data.org/v4"
COMPETITION_CODE = "WC"  # FIFA World Cup, per football-data.org's competition codes
CACHE_DIR = Path(__file__).parent.parent / ".cache"
CACHE_TTL_SECONDS = 60 * 10  # 10 min — group standings don't change faster than that

API_KEY = os.getenv("FOOTBALL_DATA_API_KEY")


class FootballDataClient:
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or API_KEY
        if not self.api_key or self.api_key == "paste_your_key_here":
            raise RuntimeError(
                "No API key found. Copy .env.example to .env and add your "
                "free key from https://www.football-data.org/client/register"
            )
        self.session = requests.Session()
        self.session.headers.update({"X-Auth-Token": self.api_key})
        CACHE_DIR.mkdir(exist_ok=True)

    def _cache_path(self, endpoint: str) -> Path:
        # Windows filenames can't contain ? : * " < > | — strip all of them,
        # not just "/", since query strings (e.g. "?status=SCHEDULED") break on Windows.
        safe_name = endpoint
        for bad_char in '?:*"<>|':
            safe_name = safe_name.replace(bad_char, "_")
        safe_name = safe_name.replace("/", "_").replace("=", "-").strip("_")
        return CACHE_DIR / f"{safe_name}.json"

    def _get(self, endpoint: str, force_refresh: bool = False) -> dict:
        cache_path = self._cache_path(endpoint)

        if not force_refresh and cache_path.exists():
            age = time.time() - cache_path.stat().st_mtime
            if age < CACHE_TTL_SECONDS:
                return json.loads(cache_path.read_text())

        url = f"{BASE_URL}/{endpoint}"
        resp = self.session.get(url)

        if resp.status_code == 429:
            raise RuntimeError(
                "Rate limited (10 req/min on free tier). Wait a minute, or "
                "read from cache by setting force_refresh=False."
            )
        resp.raise_for_status()

        data = resp.json()
        cache_path.write_text(json.dumps(data, indent=2))
        return data

    # --- Public methods -----------------------------------------------

    def get_competition(self) -> dict:
        return self._get(f"competitions/{COMPETITION_CODE}")

    def get_teams(self) -> list[dict]:
        data = self._get(f"competitions/{COMPETITION_CODE}/teams")
        return data.get("teams", [])

    def get_standings(self) -> list[dict]:
        """Returns one entry per group, each with a ranked team table."""
        data = self._get(f"competitions/{COMPETITION_CODE}/standings")
        return data.get("standings", [])

    def get_matches(self, status: str | None = None) -> list[dict]:
        """status: SCHEDULED | LIVE | FINISHED | ... or None for all."""
        endpoint = f"competitions/{COMPETITION_CODE}/matches"
        if status:
            endpoint += f"?status={status}"
        data = self._get(endpoint)
        return data.get("matches", [])


if __name__ == "__main__":
    client = FootballDataClient()

    print("=== Competition ===")
    comp = client.get_competition()
    print(f"{comp.get('name')} — current matchday: {comp.get('currentSeason', {}).get('currentMatchday')}")

    print("\n=== Standings (first 2 groups shown) ===")
    standings = client.get_standings()
    for group in standings[:2]:
        print(f"\nGroup: {group.get('group')}")
        for row in group.get("table", []):
            print(
                f"  {row['position']}. {row['team']['name']:20s} "
                f"P{row['playedGames']} W{row['won']} D{row['draw']} L{row['lost']} "
                f"GD{row['goalDifference']:+d} Pts{row['points']}"
            )

    print("\n=== Upcoming matches (next 5) ===")
    matches = client.get_matches(status="SCHEDULED")
    for m in matches[:5]:
        home = m["homeTeam"]["name"]
        away = m["awayTeam"]["name"]
        print(f"  {m['utcDate']}: {home} vs {away} (Group {m.get('group', '?')})")
