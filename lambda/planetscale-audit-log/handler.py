import json
import os
import urllib.request
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import Any

import boto3

# An entry can reach the API a little after it happened, so an hour is only
# exported once it has been over for this long.
SETTLE = timedelta(minutes=15)
# Entries can still show up later than that, so every run rewrites this many
# of the newest settled hours from the API.
WINDOW = timedelta(hours=6)

s3 = boto3.client("s3")
secretsmanager = boto3.client("secretsmanager")


@cache
def planetscale_token() -> str:
    secret = secretsmanager.get_secret_value(
        SecretId=os.environ["PLANETSCALE_TOKEN_SECRET_ARN"]
    )
    return secret["SecretString"]


def fetch_page(starting_after: str | None) -> dict[str, Any]:
    url = f"https://api.planetscale.com/v1/organizations/{os.environ['PLANETSCALE_ORGANIZATION']}/audit-log?limit=100"
    if starting_after:
        url += f"&starting_after={starting_after}"
    request = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {planetscale_token()}"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def audit_log() -> Iterator[list[dict[str, Any]]]:
    cursor = None
    while True:
        page = fetch_page(cursor)
        yield page["data"]
        if not page["has_next"]:
            return
        cursor = page["cursor_end"]


def start_of_hour(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def object_key(hour: datetime) -> str:
    return f"{hour:%Y/%m/%d/%H}.jsonl"


def exported(hour: datetime) -> bool:
    listing = s3.list_objects_v2(
        Bucket=os.environ["BUCKET"], Prefix=object_key(hour), MaxKeys=1
    )
    return listing["KeyCount"] > 0


def created_at(entry: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(entry["created_at"]).astimezone(UTC)


# The API gives no ordering guarantee and entries can show up after their hour
# was exported. Rewrite the last WINDOW settled hours from the API every run,
# and backfill the hours before the window that are newer than the newest one
# already in the bucket. Hours are written oldest first: a run that fails part
# way leaves no gap for the next one to skip over.
def handler(event: Any, context: Any) -> dict[str, int]:
    end = start_of_hour(datetime.now(UTC) - SETTLE)
    window_start = end - WINDOW

    hours: dict[datetime, dict[str, dict[str, Any]]] = {}
    newest_exported: datetime | None = None
    for page in audit_log():
        for entry in page:
            hour = start_of_hour(created_at(entry))
            if hour >= end:
                continue
            if hour < window_start:
                if newest_exported is not None and hour <= newest_exported:
                    continue
                if hour not in hours and exported(hour):
                    newest_exported = hour
                    for older in [h for h in hours if h < hour]:
                        del hours[older]
                    continue
            hours.setdefault(hour, {}).setdefault(entry["id"], entry)
        if newest_exported is not None and all(
            start_of_hour(created_at(entry)) <= newest_exported for entry in page
        ):
            break

    for hour in sorted(hours):
        entries = sorted(hours[hour].values(), key=lambda e: (created_at(e), e["id"]))
        s3.put_object(
            Bucket=os.environ["BUCKET"],
            Key=object_key(hour),
            Body="".join(json.dumps(entry) + "\n" for entry in entries),
            ContentType="application/x-ndjson",
        )

    return {"hours": len(hours), "entries": sum(map(len, hours.values()))}
