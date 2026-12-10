import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nfl_model import validate  # noqa: E402

SIMS = 5000


def _game(game_id: str, home_prob: float = 0.6) -> dict:
    return {
        "game_id": game_id,
        "gameday": "2026-12-13",
        "home_team": game_id.split("_")[-1],
        "away_team": game_id.split("_")[-2],
        "home_win_prob": home_prob,
        "away_win_prob": 1.0 - home_prob,
        "proj_home_score": 24.0,
        "proj_away_score": 21.0,
        "proj_margin": 3.0,
        "proj_total": 45.0,
        "market_spread": 2.5,
        "regulation_tie_rate": 0.03,
        "n_sims": SIMS,
    }


EXPECTED = ["2026_14_TEN_DET", "2026_14_LA_SF", "2026_14_PIT_JAX"]


@pytest.fixture
def payload() -> dict:
    return {"season": 2026, "week": 14, "games": [_game(g) for g in EXPECTED]}


def failed(payload: dict) -> set[str]:
    return {c.name for c in validate(payload, EXPECTED, SIMS) if not c.passed}


def test_good_payload_passes(payload):
    assert failed(payload) == set()


def test_probabilities_not_summing_to_one(payload):
    payload["games"][0]["away_win_prob"] += 0.02
    assert failed(payload) == {"probabilities_sum_to_one"}


def test_probability_out_of_range(payload):
    payload["games"][1]["home_win_prob"] = 1.2
    payload["games"][1]["away_win_prob"] = -0.2
    assert failed(payload) == {"probabilities_in_range"}


def test_missing_game(payload):
    payload["games"].pop()
    assert failed(payload) == {"game_count", "game_ids_match_schedule"}


def test_duplicate_game(payload):
    payload["games"][2] = copy.deepcopy(payload["games"][0])
    assert failed(payload) == {"game_ids_match_schedule"}


def test_null_value(payload):
    payload["games"][0]["proj_home_score"] = None
    assert failed(payload) == {"no_missing_values"}


def test_wrong_week(payload):
    payload["week"] = 15
    assert failed(payload) == {"games_in_target_week"}


def test_implausible_scores_sims_and_ties(payload):
    payload["games"][0]["proj_home_score"] = 95.0
    payload["games"][1]["n_sims"] = 100
    payload["games"][2]["regulation_tie_rate"] = 0.4
    assert failed(payload) == {"scores_in_range", "simulation_count", "tie_rate_plausible"}


def test_empty_output_fails(payload):
    payload["games"] = []
    assert "game_count" in failed(payload)
