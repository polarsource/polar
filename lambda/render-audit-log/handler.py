import json
import os
import urllib.parse
import urllib.request
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import Any

import boto3

# An entry can reach the API a little after it happened, so an hour is only
# exported once it has been over for this long.
SETTLE = timedelta(minutes=15)
PAGE_SIZE = 100

s3 = boto3.client("s3")
secretsmanager = boto3.client("secretsmanager")


@cache
def render_api_key() -> str:
    secret = secretsmanager.get_secret_value(
        SecretId=os.environ["RENDER_API_KEY_SECRET_ARN"]
    )
    return secret["SecretString"]


def fetch_page(cursor: str | None) -> list[dict[str, Any]]:
    url = f"https://api.render.com/v1/owners/{os.environ['RENDER_WORKSPACE_ID']}/audit-logs?limit={PAGE_SIZE}"
    if cursor:
        url += f"&cursor={urllib.parse.quote(cursor)}"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {render_api_key()}",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def audit_log() -> Iterator[dict[str, Any]]:
    cursor = None
    while True:
        page = fetch_page(cursor)
        for item in page:
            yield item["auditLog"]
        if len(page) < PAGE_SIZE:
            return
        cursor = page[-1]["cursor"]


def start_of_hour(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def object_key(hour: datetime) -> str:
    return f"{hour:%Y/%m/%d/%H}.jsonl"


def exported(hour: datetime) -> bool:
    listing = s3.list_objects_v2(
        Bucket=os.environ["BUCKET"], Prefix=object_key(hour), MaxKeys=1
    )
    return listing["KeyCount"] > 0


# Entries come newest first. Walk back to the newest hour that is already in
# the bucket, then write the hours after it oldest first, one object each:
# a run that fails part way leaves no gap for the next one to skip over.
def handler(event: Any, context: Any) -> dict[str, int]:
    end = start_of_hour(datetime.now(UTC) - SETTLE)

    hours: dict[datetime, list[dict[str, Any]]] = {}
    for entry in audit_log():
        hour = start_of_hour(datetime.fromisoformat(entry["timestamp"]).astimezone(UTC))
        if hour >= end:
            continue
        if hour not in hours:
            if exported(hour):
                break
            hours[hour] = []
        hours[hour].append(entry)

    for hour, entries in reversed(hours.items()):
        s3.put_object(
            Bucket=os.environ["BUCKET"],
            Key=object_key(hour),
            Body="".join(json.dumps(entry) + "\n" for entry in reversed(entries)),
            ContentType="application/x-ndjson",
        )

    return {"hours": len(hours), "entries": sum(map(len, hours.values()))}
