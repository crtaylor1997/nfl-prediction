"""Monte Carlo simulation of upcoming games with scipy.stats."""

import numpy as np
import polars as pl
from scipy import stats

from .ratings import Ratings


def simulate_games(
    upcoming: pl.DataFrame,
    ratings: Ratings,
    n_sims: int = 5000,
    seed: int | None = None,
) -> pl.DataFrame:
    """Simulate each game `n_sims` times and summarise the outcomes.

    Home and away points are drawn jointly from a bivariate normal whose mean
    comes from the team ratings and whose covariance comes from the model
    residuals. Scores are rounded and floored at 0. Tied simulations go to an
    overtime coin flip, so home_win_prob + away_win_prob == 1.
    """
    rng = np.random.default_rng(seed)
    cov = ratings.sigma**2 * np.array([[1.0, ratings.rho], [ratings.rho, 1.0]])
    overtime = stats.bernoulli(0.5)

    results = []
    for game in upcoming.iter_rows(named=True):
        home, away = game["home_team"], game["away_team"]
        mu = [
            ratings.expected_points(home, away, is_home=not game["neutral_site"]),
            ratings.expected_points(away, home, is_home=False),
        ]
        draws = stats.multivariate_normal(mean=mu, cov=cov).rvs(size=n_sims, random_state=rng)
        scores = np.clip(np.rint(draws), 0, None)
        home_pts, away_pts = scores[:, 0], scores[:, 1]

        ties = home_pts == away_pts
        home_wins = home_pts > away_pts
        home_wins[ties] = overtime.rvs(size=int(ties.sum()), random_state=rng).astype(bool)

        margin = home_pts - away_pts
        results.append(
            {
                "game_id": game["game_id"],
                "gameday": game["gameday"],
                "home_team": home,
                "away_team": away,
                "home_win_prob": float(home_wins.mean()),
                "away_win_prob": float(1.0 - home_wins.mean()),
                "proj_home_score": float(home_pts.mean()),
                "proj_away_score": float(away_pts.mean()),
                "proj_margin": float(margin.mean()),  # positive = home favored
                "proj_total": float((home_pts + away_pts).mean()),
                "market_spread": game["spread_line"],  # nflverse: positive = home favored
                "regulation_tie_rate": float(ties.mean()),
                "n_sims": n_sims,
            }
        )

    return pl.DataFrame(results)
