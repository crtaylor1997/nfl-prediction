"""Stage -> validate -> publish predictions to the static website storage account.

1. Write the payload to the private `staging` container.
2. Read it back and validate what was actually written.
3. Only if every check passes, write it to `$web/data/latest.json` (and a per-week
   history copy). A failed run never touches `$web`, so the site keeps showing
   the last good predictions.
"""

import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone

from azure.core.exceptions import ResourceNotFoundError
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobServiceClient, ContentSettings

from nfl_model import summarize, validate

LATEST_BLOB = "data/latest.json"
JSON_NO_CACHE = ContentSettings(content_type="application/json", cache_control="no-cache, max-age=0")


class ValidationFailed(Exception):
    def __init__(self, validation: dict, staging_blob: str):
        super().__init__(f"Validation failed; staged output left at {staging_blob}")
        self.validation = validation
        self.staging_blob = staging_blob


def _service() -> BlobServiceClient:
    credential = DefaultAzureCredential(managed_identity_client_id=os.environ.get("AzureWebJobsStorage__clientId"))
    return BlobServiceClient(account_url=os.environ["SITE_BLOB_ENDPOINT"], credential=credential)


def _containers(service: BlobServiceClient):
    return (
        service.get_container_client(os.environ.get("SITE_STAGING_CONTAINER", "staging")),
        service.get_container_client(os.environ.get("SITE_WEB_CONTAINER", "$web")),
    )


def get_recent(cooldown_minutes: int) -> dict | None:
    """The currently published payload if it was generated within the cooldown window."""
    if cooldown_minutes <= 0:
        return None
    _, web = _containers(_service())
    try:
        latest = json.loads(web.download_blob(LATEST_BLOB).readall())
    except ResourceNotFoundError:
        return None
    generated_at = datetime.fromisoformat(latest["generated_at"])
    if datetime.now(timezone.utc) - generated_at < timedelta(minutes=cooldown_minutes):
        return latest
    return None


def stage_validate_publish(payload: dict, expected_game_ids: list[str], expected_sims: int) -> dict:
    staging, web = _containers(_service())
    run_id = f"{payload['generated_at'].replace(':', '')}_{uuid.uuid4().hex[:8]}"
    staging_blob = f"runs/{payload['season']}_wk{payload['week']:02d}/{run_id}.json"

    staging.upload_blob(staging_blob, json.dumps(payload), content_settings=JSON_NO_CACHE)
    staged = json.loads(staging.download_blob(staging_blob).readall())

    checks = validate(staged, expected_game_ids, expected_sims)
    staged["validation"] = summarize(checks)
    staged["run_id"] = run_id

    if not staged["validation"]["passed"]:
        staging.upload_blob(staging_blob, json.dumps(staged), overwrite=True, content_settings=JSON_NO_CACHE)
        logging.error("Validation failed for %s: %s", staging_blob, staged["validation"])
        raise ValidationFailed(staged["validation"], staging_blob)

    body = json.dumps(staged)
    web.upload_blob(
        f"data/history/{staged['season']}_wk{staged['week']:02d}.json",
        body,
        overwrite=True,
        content_settings=JSON_NO_CACHE,
    )
    web.upload_blob(LATEST_BLOB, body, overwrite=True, content_settings=JSON_NO_CACHE)
    logging.info("Published %s (%d games)", run_id, len(staged["games"]))
    return staged
