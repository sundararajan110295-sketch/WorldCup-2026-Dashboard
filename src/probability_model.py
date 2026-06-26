"""
Phase 2, part B: probability model.

Converts a FIFA rank difference between two teams into a (win, draw, loss)
probability split. This is a simplified Elo-style logistic model — not
FIFA's actual ranking math, just a reasonable, explainable approximation
for learning purposes.

How it works:
1. International football has a fairly stable historical draw rate
   (~24-26% of matches). We fix that as a baseline.
2. The remaining probability mass is split between the two teams using a
   logistic curve on their rank GAP — the bigger the gap, the more
   lopsided the split. A 1-rank gap (e.g. #1 vs #2) barely matters.
   A 40-rank gap (e.g. #5 vs #45) matters a lot.
3. `scale` controls how fast that curve steepens. Smaller scale = rank
   gaps matter more aggressively. Tune this once you see results that
   feel too flat or too extreme.
"""

DRAW_BASE_PROBABILITY = 0.25
RANK_GAP_SCALE = 25.0


def match_probabilities(
    rank_a: int,
    rank_b: int,
    draw_base: float = DRAW_BASE_PROBABILITY,
    scale: float = RANK_GAP_SCALE,
) -> tuple[float, float, float]:
    """
    Returns (p_team_a_win, p_draw, p_team_b_win). Always sums to 1.0.
    Lower rank number = stronger team (rank 1 is the best team).
    """
    rank_gap = rank_b - rank_a  # positive => team A is stronger

    # Logistic function: maps the rank gap to a 0-1 "win share" for A,
    # ignoring draws for a moment. At rank_gap=0 (equal teams) this is
    # exactly 0.5.
    win_share_a = 1 / (1 + 10 ** (-rank_gap / scale))

    # Draws are less likely in lopsided matches — a huge favorite rarely
    # settles for a draw against a weak side. Shrink the draw probability
    # as the mismatch grows, with a floor so it never vanishes entirely.
    mismatch = abs(rank_gap)
    draw_prob = draw_base * max(0.3, 1 - mismatch / 150)

    remaining = 1 - draw_prob
    p_a = win_share_a * remaining
    p_b = (1 - win_share_a) * remaining

    return p_a, draw_prob, p_b


if __name__ == "__main__":
    # Quick sanity check — run this file directly to eyeball some examples.
    examples = [
        ("Equal teams", 10, 10),
        ("Small gap (neighbours in ranking)", 5, 7),
        ("Big gap (favourite vs underdog)", 3, 45),
        ("Huge gap (top team vs weak team)", 1, 85),
    ]
    for label, ra, rb in examples:
        pa, pd, pb = match_probabilities(ra, rb)
        print(f"{label}: rank {ra} vs rank {rb} -> "
              f"Win {pa:.1%} / Draw {pd:.1%} / Loss {pb:.1%}")
