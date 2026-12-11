"""Run the NFL prediction pipeline locally (same model code the function app uses).

    python main.py                     # next unplayed week of the current season
    python main.py --season 2026 --week 15 --sims 5000 --seed 42
"""

import argparse
import json
import sys
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

from nfl_model import DEFAULT_SIMS, NoUpcomingGames, run_pipeline, summarize, validate  # noqa: E402

OUTPUT_DIR = Path(__file__).parent / "output"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--season", type=int, default=None, help="defaults to the current season")
    parser.add_argument("--week", type=int, default=None, help="defaults to the next week with unplayed games")
    parser.add_argument("--sims", type=int, default=DEFAULT_SIMS)
    parser.add_argument("--seed", type=int, default=None, help="set for reproducible results")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")  # polars tables use box-drawing chars
    pl.Config.set_tbl_rows(40)
    pl.Config.set_tbl_cols(20)
    pl.Config.set_tbl_width_chars(200)

    try:
        payload = run_pipeline(season=args.season, week=args.week, sims=args.sims, seed=args.seed)
    except NoUpcomingGames as exc:
        print(exc)
        return 0

    expected_ids = payload.pop("expected_game_ids")
    m, bt = payload["model"], payload["model"]["backtest"]
    print(
        f"Fitted on {m['games_fitted']} games | base {m['base']:.1f} pts, home field {m['home_field']:+.2f}, "
        f"sigma {m['sigma_in_sample']:.2f}, rho {m['rho']:+.2f}"
    )
    print(
        f"Walk-forward backtest on {bt['n_games']} games | margin RMSE model {bt['model_rmse']:.2f}, "
        f"market {bt['market_rmse']:.2f} | calibrated sigma {m['sigma']:.2f}\n"
    )
    print("Top 10 teams by net rating (offense - defense):")
    print(pl.DataFrame(payload["ratings"]).head(10), "\n")

    games = pl.DataFrame(payload["games"])
    print(f"Season {payload['season']} week {payload['week']}: {args.sims} simulations per game")
    print(
        games.select(
            "gameday",
            pl.format("{} @ {}", "away_team", "home_team").alias("matchup"),
            pl.col("home_win_prob").round(3),
            pl.col("away_win_prob").round(3),
            pl.col("proj_away_score").round(1),
            pl.col("proj_home_score").round(1),
            pl.col("proj_margin").round(1),
            "market_spread",
        )
    )

    # Same checks the function app runs on staged output (after a JSON round trip).
    checks = validate(json.loads(json.dumps(payload)), expected_ids, args.sims)
    payload["validation"] = summarize(checks)
    print("\nValidation:")
    for c in checks:
        print(f"  {'PASS' if c.passed else 'FAIL'}  {c.name}: {c.detail}")

    OUTPUT_DIR.mkdir(exist_ok=True)
    out = OUTPUT_DIR / f"predictions_{payload['season']}_wk{payload['week']:02d}.json"
    out.write_text(json.dumps(payload, indent=2))
    print(f"\nWrote {out}")
    return 0 if payload["validation"]["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
