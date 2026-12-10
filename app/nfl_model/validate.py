"""Checks run on the staged predictions before they are published.

Every check runs (no early exit) so a failure report shows everything wrong at once.
"""

from dataclasses import asdict, dataclass

REQUIRED_FIELDS = (
    "game_id",
    "gameday",
    "home_team",
    "away_team",
    "home_win_prob",
    "away_win_prob",
    "proj_home_score",
    "proj_away_score",
    "proj_margin",
    "proj_total",
    "regulation_tie_rate",
    "n_sims",
)
MAX_SCORE = 70.0
MAX_TIE_RATE = 0.10
PROB_TOLERANCE = 1e-9


@dataclass
class Check:
    name: str
    passed: bool
    detail: str


def validate(payload: dict, expected_game_ids: list[str], expected_sims: int) -> list[Check]:
    games = payload.get("games") or []
    season, week = payload.get("season"), payload.get("week")
    ids = [g.get("game_id") for g in games]
    checks: list[Check] = []

    def add(name: str, failures: list, ok_detail: str) -> None:
        checks.append(Check(name, not failures, ok_detail if not failures else f"{len(failures)} failed: {failures[:5]}"))

    checks.append(
        Check(
            "game_count",
            len(games) == len(expected_game_ids) > 0,
            f"{len(games)} games published, {len(expected_game_ids)} scheduled",
        )
    )

    missing = sorted(set(expected_game_ids) - set(ids))
    extra = sorted(set(ids) - set(expected_game_ids))
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    add("game_ids_match_schedule", missing + extra + dupes, "every scheduled game present exactly once")

    prefix = f"{season}_{week:02d}_" if isinstance(season, int) and isinstance(week, int) else None
    add(
        "games_in_target_week",
        [i for i in ids if prefix is None or not str(i).startswith(prefix)],
        f"all games belong to {season} week {week}",
    )

    add(
        "no_missing_values",
        [f"{g.get('game_id')}.{f}" for g in games for f in REQUIRED_FIELDS if g.get(f) is None],
        "all required fields populated",
    )

    probs = [(g.get("game_id"), g.get("home_win_prob"), g.get("away_win_prob")) for g in games]
    numeric = [(i, h, a) for i, h, a in probs if isinstance(h, (int, float)) and isinstance(a, (int, float))]

    add(
        "probabilities_in_range",
        [i for i, h, a in numeric if not (0.0 <= h <= 1.0 and 0.0 <= a <= 1.0)],
        "all win probabilities between 0 and 1",
    )

    add(
        "probabilities_sum_to_one",
        [f"{i} ({h + a:.6f})" for i, h, a in numeric if abs(h + a - 1.0) > PROB_TOLERANCE],
        "home + away win probability = 1 for every game",
    )

    add(
        "scores_in_range",
        [
            g.get("game_id")
            for g in games
            for f in ("proj_home_score", "proj_away_score")
            if isinstance(g.get(f), (int, float)) and not 0.0 <= g[f] <= MAX_SCORE
        ],
        f"projected scores between 0 and {MAX_SCORE:.0f}",
    )

    add(
        "simulation_count",
        [g.get("game_id") for g in games if g.get("n_sims") != expected_sims],
        f"{expected_sims} simulations per game",
    )

    add(
        "tie_rate_plausible",
        [
            g.get("game_id")
            for g in games
            if isinstance(g.get("regulation_tie_rate"), (int, float)) and g["regulation_tie_rate"] > MAX_TIE_RATE
        ],
        f"regulation tie rate below {MAX_TIE_RATE:.0%}",
    )

    return checks


def summarize(checks: list[Check]) -> dict:
    return {"passed": all(c.passed for c in checks), "checks": [asdict(c) for c in checks]}
