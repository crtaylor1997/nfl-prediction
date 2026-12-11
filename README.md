# NFL Game Predictions

## Overview

A small end-to-end prediction service on Azure. A Python Azure Function downloads NFL schedule and score data,
rates every team, simulates the upcoming week's games 5,000 times each with a Monte Carlo simulation, **validates the
output**, and publishes it to a static website. Simulations run on demand from a **Run simulation** button on the site.

The project is a proof of concept that is cheap to run (pay-per-use hosting, no always-on compute) and built with the
same Infrastructure as Code and CI/CD patterns as the [Databricks-Infra](https://github.com/crtaylor1997/Databricks-Infra) repo.

| Environment | Website                                                      | API endpoint                                                          |
| ----------- | ------------------------------------------------------------ | --------------------------------------------------------------------- |
| dev         | https://stwebnflpredchristiandev.z13.web.core.windows.net    | `POST https://func-nflpred-christian-dev.azurewebsites.net/api/simulate` |
| prd         | `terraform output website_url` in `infra/prd`                | `terraform output simulate_endpoint` in `infra/prd`                   |

## Goals

* Produce honest, calibrated win probabilities for every game in the next NFL week
* Check that published numbers are correct before anyone sees them
* Keep Azure costs close to zero
* Deploy everything through Terraform and GitHub Actions, with separate dev and prd environments
* Keep model code runnable locally and in the cloud without changes

## Architecture

```mermaid
flowchart LR
    USER[Visitor's browser]
    NFLV[nflverse data<br/>GitHub releases]

    subgraph RG["rg-nfl-prediction-&lt;env&gt;"]
        subgraph SITE["Website storage account (stweb…)"]
            WEB["$web container<br/>index.html, app.js<br/>data/latest.json<br/>data/history/*.json"]
            STAGING["staging container<br/>(private)"]
        end

        FUNC["Function App (Flex Consumption)<br/>POST /api/simulate"]
        HOST["Host storage account<br/>deployment package"]
        ID["User-assigned<br/>managed identity"]
        AI["Application Insights<br/>+ Log Analytics"]
    end

    USER -- "load page + latest.json" --> WEB
    USER -- "Run simulation (CORS)" --> FUNC
    FUNC -- "download schedules" --> NFLV
    FUNC -- "1. write run" --> STAGING
    STAGING -- "2. read back + validate" --> FUNC
    FUNC -- "3. publish if all checks pass" --> WEB
    FUNC --- ID
    FUNC --- HOST
    FUNC --> AI
```

### Request flow

1. The page loads `data/latest.json` straight from the `$web` container, so viewing never calls the function.
2. Clicking **Run simulation** sends `POST /api/simulate`.
3. If a run finished within the last `COOLDOWN_MINUTES` (10), that run is returned with `cached: true` instead of
   re-simulating. This bounds cost even if the link is shared widely.
4. Otherwise the function runs the model (see below) for the next week with unplayed games.
5. The output is written to the private `staging` container, **read back**, and validated.
6. Only if every check passes is it written to `$web/data/latest.json` and `$web/data/history/<season>_wk<NN>.json`.
   A failed run returns HTTP 422 with the failed checks, stays in staging for inspection, and the site keeps showing
   the last good predictions.

| Status | Meaning                                                    |
| ------ | ---------------------------------------------------------- |
| 200    | New or cached (`cached: true`) predictions                 |
| 404    | No unplayed games (offseason)                              |
| 422    | Output failed validation; nothing was published            |
| 500    | Unexpected error; details in Application Insights          |

## The Model

All model code is in `app/nfl_model/` and has no Azure dependencies.

### 1. Data (`data.py`)

[nflreadpy](https://github.com/nflverse/nflreadpy) downloads schedules and final scores for the current and previous
season as Polars DataFrames. No authentication is needed; nflverse publishes public files on GitHub. Each completed game
is split into two rows, one per team: *points this team scored against this opponent*. Neutral-site games get no
home-field advantage.

### 2. Team ratings (`ratings.py`)

Each team's score is modeled as:

```
points = base + offense[team] + defense[opponent] + home_field × is_home + noise
```

* **offense**: points scored above or below an average team. Positive is good.
* **defense**: points allowed above or below an average defense. Negative is good.
* **net = offense − defense**: overall strength; roughly the margin against an average team on a neutral field.

All 64 ratings plus `base` and `home_field` are fit at once by weighted least squares (`scipy.linalg.lstsq`), so the
ratings are adjusted for strength of schedule. Recent games weigh more: a game's weight halves every 120 days. A ridge
penalty pulls team ratings toward 0 so a few early-season games can't produce extreme ratings.

The fit also measures `sigma` (how far actual scores land from predicted) and `rho` (how much the two teams' surprises
move together in the same game).

### 3. Calibration (`backtest.py`)

`sigma` is measured on the games the model was fit to, so it understates real error. A walk-forward backtest
re-predicts each week of the season using only games played before it, then widens `sigma` so the simulated margins
match that out-of-sample error. Without this the probabilities are about 8% too confident.

The backtest also scores the betting market on the same games as a benchmark. In December 2026, over 145 games:

| Predictor      | Margin RMSE (points) |
| -------------- | -------------------- |
| This model     | 11.95                |
| Betting market | 11.39                |

### 4. Simulation (`simulate.py`)

For each game, 5,000 home/away score pairs are drawn from a bivariate normal distribution
(`scipy.stats.multivariate_normal`) centered on the ratings' expected scores, using the calibrated `sigma` and `rho`.
Scores are rounded and floored at zero. Tied simulations go to an overtime coin flip (`scipy.stats.bernoulli`), so a
game's two win probabilities always add up to exactly 1.

### 5. Output (`pipeline.py`)

`data/latest.json`:

| Field          | Description                                                                          |
| -------------- | ------------------------------------------------------------------------------------ |
| `generated_at` | UTC timestamp of the run                                                             |
| `run_id`       | Unique run ID, matching the blob in `staging/`                                       |
| `season`, `week`, `n_sims` | What was simulated                                                       |
| `model`        | Fitted parameters and backtest results (`base`, `home_field`, `sigma`, `rho`, `backtest`) |
| `ratings`      | Every team's offense, defense and net rating                                         |
| `validation`   | `passed` plus every check's name, result and detail                                  |
| `games`        | One entry per game (below)                                                           |

Per game:

| Field                                  | Description                                                     |
| -------------------------------------- | --------------------------------------------------------------- |
| `game_id`                              | nflverse ID, `season_week_AWAY_HOME`                            |
| `gameday`, `home_team`, `away_team`    | Game date and team abbreviations                                |
| `home_win_prob`, `away_win_prob`       | Share of simulations won, overtime included; always sum to 1    |
| `proj_home_score`, `proj_away_score`   | Average simulated score                                         |
| `proj_margin`                          | Average home − away; positive = home favored                    |
| `proj_total`                           | Average combined points                                         |
| `market_spread`                        | Betting line, same convention as `proj_margin`                  |
| `regulation_tie_rate`                  | Share of simulations tied before overtime (sanity check, ~3%)   |
| `n_sims`                               | Simulations run                                                 |

### Limitations

* Uses final scores only: no injuries, quarterback changes, weather or rest.
* One rating per offense/defense per team; changes to the roster only show up as new scores come in.
* The 120-day half-life and ridge strength were chosen by hand, not tuned on a held-out season.
* The backtest checks the size of errors, not whether a 70% prediction wins 70% of the time.

## Validation

`app/nfl_model/validate.py` runs every check (no early exit) on the staged output after it has been written and read back:

| Check                        | Rule                                                            |
| ---------------------------- | --------------------------------------------------------------- |
| `game_count`                 | Games published = games scheduled, and more than zero           |
| `game_ids_match_schedule`    | Every scheduled game present exactly once, no extras            |
| `games_in_target_week`       | Every game ID belongs to the simulated season and week          |
| `no_missing_values`          | All required fields populated                                   |
| `probabilities_in_range`     | Every win probability between 0 and 1                           |
| `probabilities_sum_to_one`   | Home + away = 1 for every game (±1e-9)                          |
| `scores_in_range`            | Projected scores between 0 and 70                               |
| `simulation_count`           | 5,000 simulations per game                                      |
| `tie_rate_plausible`         | Regulation tie rate below 10%                                   |

The same checks run in `local/main.py`, in the unit tests, and in the deploy pipeline's smoke test.

## Repository Structure

```text
nfl-prediction/
├── .github/workflows/
│   ├── deploy-infra.yml         # Terraform: development → dev, main → prd
│   ├── reusable-terraform.yml
│   ├── deploy-app.yml           # Function + website: development → dev, main → prd
│   ├── reusable-app.yml
│   └── terraform_check.yml      # PR checks: fmt, validate, Python tests
│
├── app/                         # Azure Function root
│   ├── function_app.py          # POST /api/simulate
│   ├── publish.py               # stage → validate → publish, cooldown
│   ├── host.json
│   ├── requirements.txt
│   ├── nfl_model/               # model code shared with local/
│   │   ├── data.py
│   │   ├── ratings.py
│   │   ├── backtest.py
│   │   ├── simulate.py
│   │   ├── pipeline.py
│   │   └── validate.py
│   └── tests/
│       ├── test_validate.py
│       └── test_publish.py
│
├── web/                         # static website (uploaded to $web)
│   ├── index.html
│   ├── app.js
│   ├── styles.css
│   └── 404.html
│
├── local/                       # run the model on your machine
│   ├── run.ps1
│   ├── main.py
│   ├── requirements.txt
│   └── README.md
│
└── infra/
    ├── modules/
    │   ├── tags/
    │   ├── function_app/
    │   └── static_website/
    ├── dev/                     # backend.hcl, main.tf, outputs.tf, providers.tf
    ├── prd/
    └── scripts/
        ├── bootstrap.ps1
        └── github-nfl-prediction-{dev,prd}-federation.json
```

## Infrastructure

### Terraform modules

**`function_app`**
* Flex Consumption plan (`FC1`, Linux, Python 3.11)
* Function App with HTTPS only, TLS 1.2, CORS limited to the website's origin. Created with the `azapi` provider
  rather than `azurerm_function_app_flex_consumption`, which injects an `AzureWebJobsStorage` connection string with an
  empty key when storage uses a managed identity and makes the host fail with 403s
  ([azurerm #29149](https://github.com/hashicorp/terraform-provider-azurerm/issues/29149))
* Host storage account with shared keys disabled and an `app-package` deployment container
* User-assigned managed identity with Blob, Queue and Table data roles on the host storage
* Log Analytics workspace and Application Insights

**`static_website`**
* Storage account with static website hosting (`index.html`, `404.html`) and shared keys disabled
* Private `staging` container for unvalidated runs

**`tags`**
* Standard `environment`, `owner`, `project` and `managed_by` tags (copied from Databricks-Infra)

Each environment root (`infra/dev`, `infra/prd`) also grants:

| Principal                   | Role                          | Scope                    | Why                          |
| --------------------------- | ----------------------------- | ------------------------ | ---------------------------- |
| Function managed identity   | Storage Blob Data Contributor | Website storage account  | Write staging, publish `$web` |
| GitHub Actions runner       | Storage Blob Data Contributor | Website storage account  | Upload website files          |

### Environments

| Environment | Resource group            | State file                   | Max instances |
| ----------- | ------------------------- | ---------------------------- | ------------- |
| dev         | `rg-nfl-prediction-dev`   | `nfl-prediction-dev.tfstate` | 40            |
| prd         | `rg-nfl-prediction-prd`   | `nfl-prediction-prd.tfstate` | 100           |

State is stored in the shared `sttfstatechristian001` account (`rg-tfstate`, container `tfstate`) used by Databricks-Infra.

### Bootstrap (one time)

Resource groups and permissions are created outside Terraform so the GitHub runner never needs subscription-wide
access to this project. Run as a subscription Owner after `az login`:

```powershell
.\infra\scripts\bootstrap.ps1
```

It:

* Creates `rg-nfl-prediction-dev` and `rg-nfl-prediction-prd`
* Registers the resource providers Terraform needs (`resource_provider_registrations = "none"` in the provider)
* Reuses the Databricks-Infra app registration (`github-databricks-infra`) and adds federated credentials for this repo's
  `dev` and `prd` GitHub Environments
* Grants that identity **Contributor** on each resource group
* Grants **Role Based Access Control Administrator** on each resource group, restricted by a condition to the four
  storage data roles Terraform assigns
* Grants **Storage Blob Data Contributor** on the Terraform state account

The script is safe to re-run.

> GitHub sends this repo's OIDC subject with immutable IDs
> (`repo:crtaylor1997@77458425/nfl-prediction@1490426884:environment:dev`), so the federated credentials use that form.

## CI/CD

| Workflow              | Trigger                                     | What it does                                               |
| --------------------- | ------------------------------------------- | ---------------------------------------------------------- |
| `terraform_check.yml` | PRs to `development`/`main` touching `infra/` or `app/` | `terraform fmt -check`, `validate` for dev and prd, Python tests |
| `deploy-infra.yml`    | Push to `development` (dev) or `main` (prd) touching `infra/` | Terraform init → validate → plan → apply           |
| `deploy-app.yml`      | Push to `development` (dev) or `main` (prd) touching `app/` or `web/` | Test → build → deploy → verify → publish site → smoke test |

App deploy steps (`reusable-app.yml`):

1. Run the Python tests.
2. Install dependencies on the Ubuntu runner into `app/.python_packages`, so the function ships Linux builds of
   NumPy, SciPy and Polars (packages built on Windows stop the function from being indexed).
3. Deploy the package with `Azure/functions-action` (`sku: flexconsumption`).
4. Fail unless Azure lists the `simulate` function within about two minutes.
5. Write `web/config.json` with the function URL and upload `web/` to `$web`. Published predictions in `data/` are not
   overwritten.
6. Call `POST /api/simulate` and fail unless it returns 200 with `validation.passed`.

Both deploy workflows authenticate with OIDC and need the repository variables `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`
and `AZURE_SUBSCRIPTION_ID`. Add required reviewers to the `prd` GitHub Environment for a production approval gate.

**Deploy order:** infrastructure changes that the app depends on (CORS, storage roles) must be applied before the app
deploy. If both deploy from the same push and the app deploy fails, re-run it after the infra deploy finishes.

## Running Locally

```powershell
cd local
.\run.ps1                       # next unplayed week, 5000 sims
.\run.ps1 -Week 15 -Seed 42     # specific week, reproducible
```

`run.ps1` creates a Python 3.11 virtual environment on first run, installs packages, runs the same model code and
validation checks as the function, and writes `local/output/predictions_<season>_wk<week>.json`. See
[`local/README.md`](local/README.md).

Run the tests:

```powershell
local\.venv\Scripts\python -m pip install pytest azure-functions azure-identity azure-storage-blob
local\.venv\Scripts\python -m pytest app\tests -q
```

Preview the website with local output:

```powershell
mkdir web\data -Force
copy local\output\predictions_2026_wk14.json web\data\latest.json
local\.venv\Scripts\python -m http.server 8765 --directory web
# open http://127.0.0.1:8765 (the button needs the deployed function)
```

## Cost

| Resource                   | Cost driver                                                         |
| -------------------------- | ------------------------------------------------------------------- |
| Flex Consumption function  | Per execution and GB-second; a monthly free grant covers POC usage  |
| Storage accounts (×2)      | A few MB of files                                                   |
| Log Analytics / App Insights | Ingestion volume; 30-day retention                                |

The 10-minute cooldown limits simulations to roughly six per hour however many people click the button (clicks that
arrive at the same moment, before the first run finishes, can each start a run).

## Next Steps

* Add injuries, quarterback changes and rest days to the ratings
* Calibration chart / Brier score on the website (do 70% predictions win 70% of the time?)
* Tune the half-life and ridge strength on a held-out season
* Show season history from `data/history/` on the site
* Add per-IP rate limiting or Azure Front Door if the endpoint ever needs more protection
