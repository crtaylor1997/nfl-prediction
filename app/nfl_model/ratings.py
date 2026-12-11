"""Team offense/defense ratings from completed games.

Model, per team per game:

    points = base + offense[team] + defense[opponent] + home_field * is_home + noise

Fit by weighted least squares (scipy.linalg.lstsq). Recent games weigh more
(exponential decay by age), and a ridge penalty pulls team ratings toward 0 so
early-season results don't swing them too far.
"""

from dataclasses import dataclass
from datetime import date

import numpy as np
import polars as pl
from scipy import linalg

from .data import to_team_rows


@dataclass
class Ratings:
    teams: list[str]
    base: float
    home_field: float
    offense: dict[str, float]
    defense: dict[str, float]  # positive = allows more points
    sigma: float  # std dev of a team's points around the model
    rho: float  # correlation between the two teams' residuals in the same game

    def expected_points(self, team: str, opponent: str, is_home: bool) -> float:
        return self.base + self.offense[team] + self.defense[opponent] + self.home_field * is_home

    def to_frame(self) -> pl.DataFrame:
        return pl.DataFrame(
            {
                "team": self.teams,
                "offense": [self.offense[t] for t in self.teams],
                "defense": [self.defense[t] for t in self.teams],
            }
        ).with_columns(net=pl.col("offense") - pl.col("defense")).sort("net", descending=True)


def fit_ratings(
    completed: pl.DataFrame,
    as_of: date,
    half_life_days: float = 120.0,
    ridge: float = 2.0,
) -> Ratings:
    rows = to_team_rows(completed).with_columns(
        weight=0.5 ** ((pl.lit(as_of) - pl.col("gameday")).dt.total_days() / half_life_days)
    )

    teams = sorted(set(rows["team"]) | set(rows["opponent"]))
    idx = {t: i for i, t in enumerate(teams)}
    n_teams, n_rows = len(teams), rows.height

    # Columns: [base, home_field, offense x n_teams, defense x n_teams]
    X = np.zeros((n_rows, 2 + 2 * n_teams))
    X[:, 0] = 1.0
    X[:, 1] = rows["is_home"].to_numpy()
    r = np.arange(n_rows)
    X[r, 2 + rows["team"].replace_strict(idx).to_numpy()] = 1.0
    X[r, 2 + n_teams + rows["opponent"].replace_strict(idx).to_numpy()] = 1.0
    y = rows["points"].to_numpy()
    w = rows["weight"].to_numpy()

    # Weighted least squares with a ridge penalty on team columns only,
    # done by appending sqrt(ridge) * I rows for those columns.
    sw = np.sqrt(w)[:, None]
    penalty = np.zeros((2 * n_teams, X.shape[1]))
    penalty[:, 2:] = np.sqrt(ridge) * np.eye(2 * n_teams)
    A = np.vstack([X * sw, penalty])
    b = np.concatenate([y * sw[:, 0], np.zeros(2 * n_teams)])
    coef, *_ = linalg.lstsq(A, b)

    # Residual spread and same-game correlation (weighted)
    resid = y - X @ coef
    sigma = float(np.sqrt(np.average(resid**2, weights=w)))
    paired = (
        rows.with_columns(resid=pl.Series(resid))
        .group_by("game_id", maintain_order=True)
        .agg(pl.col("resid"), pl.col("weight").first())
        .filter(pl.col("resid").list.len() == 2)
    )
    pair = np.array(paired["resid"].to_list())
    pw = paired["weight"].to_numpy()
    cov = np.average(pair[:, 0] * pair[:, 1], weights=pw)
    rho = float(np.clip(cov / sigma**2, -0.9, 0.9))

    return Ratings(
        teams=teams,
        base=float(coef[0]),
        home_field=float(coef[1]),
        offense={t: float(coef[2 + i]) for t, i in idx.items()},
        defense={t: float(coef[2 + n_teams + i]) for t, i in idx.items()},
        sigma=sigma,
        rho=rho,
    )
