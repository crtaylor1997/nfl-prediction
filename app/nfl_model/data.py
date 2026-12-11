"""Download NFL schedule/score data with nflreadpy and shape it with polars."""

import nflreadpy as nfl
import polars as pl


def load_games(season: int, history_seasons: int = 1) -> pl.DataFrame:
    """All games for `season` plus the previous `history_seasons` seasons."""
    seasons = list(range(season - history_seasons, season + 1))
    return nfl.load_schedules(seasons).select(
        "game_id",
        "season",
        "game_type",
        "week",
        pl.col("gameday").str.to_date(),
        "home_team",
        "away_team",
        "home_score",
        "away_score",
        "spread_line",
        (pl.col("location") == "Neutral").alias("neutral_site"),
    )


def completed_games(games: pl.DataFrame) -> pl.DataFrame:
    return games.filter(pl.col("home_score").is_not_null() & pl.col("away_score").is_not_null())


def upcoming_games(games: pl.DataFrame, season: int, week: int | None = None) -> pl.DataFrame:
    """Unplayed games in `week`, or in the earliest week that still has unplayed games."""
    unplayed = games.filter((pl.col("season") == season) & pl.col("home_score").is_null())
    if unplayed.is_empty():
        return unplayed
    if week is None:
        week = unplayed["week"].min()
    return unplayed.filter(pl.col("week") == week).sort("gameday", "game_id")


def to_team_rows(games: pl.DataFrame) -> pl.DataFrame:
    """One row per team per game: the points that team scored against that opponent."""
    home = games.select(
        "game_id",
        "gameday",
        pl.col("home_team").alias("team"),
        pl.col("away_team").alias("opponent"),
        pl.col("home_score").cast(pl.Float64).alias("points"),
        (~pl.col("neutral_site")).cast(pl.Float64).alias("is_home"),
    )
    away = games.select(
        "game_id",
        "gameday",
        pl.col("away_team").alias("team"),
        pl.col("home_team").alias("opponent"),
        pl.col("away_score").cast(pl.Float64).alias("points"),
        pl.lit(0.0).alias("is_home"),
    )
    return pl.concat([home, away])
