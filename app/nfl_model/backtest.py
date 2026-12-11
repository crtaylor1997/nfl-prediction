"""Walk-forward backtest used to calibrate simulation spread.

The residual sigma from fit_ratings is in-sample, so it understates how far
real results land from predictions. Here each week of the season is predicted
using only games before it, giving an honest margin RMSE to scale sigma to.
"""

from dataclasses import dataclass, replace

import numpy as np
import polars as pl

from .ratings import Ratings, fit_ratings


@dataclass
class BacktestResult:
    n_games: int
    model_rmse: float  # home-minus-away margin error, model
    market_rmse: float  # same, using the closing spread


def walk_forward(completed: pl.DataFrame, season: int, start_week: int = 4) -> BacktestResult:
    model_err, market_err = [], []
    weeks = completed.filter((pl.col("season") == season) & (pl.col("week") >= start_week))["week"].unique()

    for week in weeks.sort():
        train = completed.filter((pl.col("season") < season) | (pl.col("week") < week))
        test = completed.filter((pl.col("season") == season) & (pl.col("week") == week))
        ratings = fit_ratings(train, as_of=test["gameday"].min())

        for g in test.iter_rows(named=True):
            home, away = g["home_team"], g["away_team"]
            predicted = ratings.expected_points(home, away, not g["neutral_site"]) - ratings.expected_points(
                away, home, False
            )
            actual = g["home_score"] - g["away_score"]
            model_err.append(actual - predicted)
            if g["spread_line"] is not None:
                market_err.append(actual - g["spread_line"])

    rmse = lambda e: float(np.sqrt(np.mean(np.square(e)))) if e else float("nan")  # noqa: E731
    return BacktestResult(len(model_err), rmse(model_err), rmse(market_err))


def calibrate(ratings: Ratings, backtest: BacktestResult) -> Ratings:
    """Scale sigma so the simulated margin sd matches the out-of-sample RMSE.

    Margin = home - away, so its sd is sigma * sqrt(2 * (1 - rho)).
    Never shrinks sigma below the in-sample value.
    """
    if backtest.n_games < 30:
        return ratings
    in_sample_margin_sd = ratings.sigma * np.sqrt(2 * (1 - ratings.rho))
    scale = max(1.0, backtest.model_rmse / in_sample_margin_sd)
    return replace(ratings, sigma=ratings.sigma * scale)
