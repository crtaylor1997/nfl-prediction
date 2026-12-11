# Local prediction runner

Runs the full pipeline on your machine: download games with nflreadpy, fit team
ratings, calibrate, and Monte Carlo simulate the next week's games.

```powershell
.\run.ps1                       # next unplayed week, 5000 sims
.\run.ps1 -Week 15 -Seed 42     # specific week, reproducible
.\run.ps1 -Season 2026 -Sims 10000
```

`run.ps1` creates a Python 3.11 venv on first run and reinstalls packages
whenever `requirements.txt` changes.

Output is written to `output/predictions_<season>_wk<week>.json`.

The model code lives in `../app/nfl_model/` and is shared with the Azure Function, so
what runs here is exactly what runs in the cloud. `main.py` also runs the same
validation checks the function runs before publishing.

| File                            | What it does                                                                   |
| ------------------------------- | ------------------------------------------------------------------------------ |
| `app/nfl_model/data.py`         | Loads schedules/scores (current + previous season) as polars DataFrames        |
| `app/nfl_model/ratings.py`      | Offense/defense/home-field ratings via weighted ridge least squares (scipy)    |
| `app/nfl_model/backtest.py`     | Walk-forward backtest; scales the simulation spread to out-of-sample error     |
| `app/nfl_model/simulate.py`     | 5000 bivariate-normal score draws per game (scipy.stats), OT coin flip on ties |
| `app/nfl_model/pipeline.py`     | Runs the steps above and builds the JSON payload                               |
| `app/nfl_model/validate.py`     | Checks run on output before publishing                                         |
| `local/main.py`                 | Local CLI: runs the pipeline, prints tables and validation results             |
