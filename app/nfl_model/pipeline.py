"""End-to-end run: load data -> fit ratings -> calibrate -> simulate -> payload dict.

No Azure dependencies here, so the same code runs locally and in the function app.
"""

from datetime import date, datetime, timezone

import nflreadpy as nfl
import polars as pl

from .backtest import calibrate, walk_forward
from .data import completed_games, load_games, upcoming_games
from .ratings import fit_ratings
from .simulate import simulate_games

DEFAULT_SIMS = 5000


class NoUpcomingGames(Exception):
    pass


def run_pipeline(
    season: int | None = None,
    week: int | None = None,
    sims: int = DEFAULT_SIMS,
    seed: int | None = None,
) -> dict:
    season = season or nfl.get_current_season()
    games = load_games(season)
    completed = completed_games(games)
    upcoming = upcoming_games(games, season, week)
    if upcoming.is_empty():
        raise NoUpcomingGames(f"No unplayed games for season {season}" + (f" week {week}" if week else ""))
    week = int(upcoming["week"][0])

    ratings = fit_ratings(completed, as_of=date.today())
    in_sample_sigma = ratings.sigma
    backtest = walk_forward(completed, season)
    ratings = calibrate(ratings, backtest)

    predictions = simulate_games(upcoming, ratings, n_sims=sims, seed=seed)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "season": season,
        "week": week,
        "n_sims": sims,
        "expected_game_ids": upcoming["game_id"].to_list(),
        "model": {
            "games_fitted": completed.height,
            "base": round(ratings.base, 3),
            "home_field": round(ratings.home_field, 3),
            "sigma_in_sample": round(in_sample_sigma, 3),
            "sigma": round(ratings.sigma, 3),
            "rho": round(ratings.rho, 3),
            "backtest": {
                "n_games": backtest.n_games,
                "model_rmse": round(backtest.model_rmse, 3),
                "market_rmse": round(backtest.market_rmse, 3),
            },
        },
        "ratings": ratings.to_frame().with_columns(pl.selectors.float().round(2)).to_dicts(),
        "games": predictions.with_columns(
            pl.col("gameday").dt.to_string("%Y-%m-%d"),
            pl.selectors.float().exclude("market_spread").round(4),
        ).to_dicts(),
    }
