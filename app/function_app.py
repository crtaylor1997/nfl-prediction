"""HTTP-triggered NFL prediction run.

POST /api/simulate
  200  predictions payload (freshly simulated, or `cached: true` if a run
       finished within COOLDOWN_MINUTES)
  422  staged output failed validation; nothing was published
  404  no unplayed games (offseason)
  500  unexpected error (details in Application Insights)
"""

import json
import logging
import os

import azure.functions as func

from nfl_model import DEFAULT_SIMS, NoUpcomingGames, run_pipeline
from publish import ValidationFailed, get_recent, stage_validate_publish

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


def _json(body: dict, status: int = 200) -> func.HttpResponse:
    return func.HttpResponse(json.dumps(body), status_code=status, mimetype="application/json")


@app.route(route="simulate", methods=["POST"])
def simulate(req: func.HttpRequest) -> func.HttpResponse:
    cooldown = int(os.environ.get("COOLDOWN_MINUTES", "10"))

    try:
        recent = get_recent(cooldown)
        if recent is not None:
            logging.info("Cooldown hit; returning run %s", recent.get("run_id"))
            return _json({**recent, "cached": True})

        payload = run_pipeline(sims=DEFAULT_SIMS)
        expected_ids = payload.pop("expected_game_ids")
        published = stage_validate_publish(payload, expected_ids, DEFAULT_SIMS)
        return _json({**published, "cached": False})

    except NoUpcomingGames as exc:
        return _json({"error": str(exc)}, 404)
    except ValidationFailed as exc:
        return _json({"error": str(exc), "validation": exc.validation}, 422)
    except Exception:
        logging.exception("Simulation run failed")
        return _json({"error": "Simulation failed. See Application Insights for details."}, 500)
