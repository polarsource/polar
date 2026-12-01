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
# Entries can still show up later than that, so every run rewrites this many
# of the newest settled hours from the API.
REWRITE = timedelta(hours=6)
PAGE_SIZE = 100
# The first run backfills from here. Each run walks the log one window at a
# time and stops starting new windows once less than MIN_REMAINING_MS is left.
EARLIEST = datetime(2023, 1, 1, tzinfo=UTC)
WINDOW = timedelta(days=7)
MIN_REMAINING_MS = 120_000

s3 = boto3.client("s3")
secretsmanager = boto3.client("secretsmanager")


@cache
def render_api_key() -> str:
    secret = secretsmanager.get_secret_value(
        SecretId=os.environ["RENDER_API_KEY_SECRET_ARN"]
    )
    return secret["SecretString"]


# urllib forwards the Authorization header to wherever a redirect points.
class RejectRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


opener = urllib.request.build_opener(RejectRedirects)


def timestamp(moment: datetime) -> str:
    return f"{moment:%Y-%m-%dT%H:%M:%SZ}"


def fetch_page(
    cursor: str | None, start: datetime, end: datetime
) -> list[dict[str, Any]]:
    query = {
        "limit": PAGE_SIZE,
        "startTime": timestamp(start),
        "endTime": timestamp(end),
    }
    if cursor:
        query["cursor"] = cursor
    request = urllib.request.Request(
        f"https://api.render.com/v1/owners/{os.environ['RENDER_WORKSPACE_ID']}/audit-logs?{urllib.parse.urlencode(query)}",
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {render_api_key()}",
        },
    )
    with opener.open(request, timeout=30) as response:
        return json.load(response)


def audit_log(start: datetime, end: datetime) -> Iterator[dict[str, Any]]:
    cursor = None
    while True:
        page = fetch_page(cursor, start, end)
        for item in page:
            yield item["auditLog"]
        if len(page) < PAGE_SIZE:
            return
        cursor = page[-1]["cursor"]


def start_of_hour(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def object_key(hour: datetime) -> str:
    return f"{hour:%Y/%m/%d/%H}.jsonl"


# Keys sort chronologically, so the newest one is the max at each level.
def newest_exported_hour() -> datetime | None:
    prefix = ""
    for _ in range(3):
        listing = s3.list_objects_v2(
            Bucket=os.environ["BUCKET"], Prefix=prefix, Delimiter="/"
        )
        prefixes = [p["Prefix"] for p in listing.get("CommonPrefixes", [])]
        if not prefixes:
            return None
        prefix = max(prefixes)
    listing = s3.list_objects_v2(Bucket=os.environ["BUCKET"], Prefix=prefix)
    key = max(o["Key"] for o in listing["Contents"])
    return datetime.strptime(key, "%Y/%m/%d/%H.jsonl").replace(tzinfo=UTC)


def hours_between(
    start: datetime, end: datetime
) -> dict[datetime, list[dict[str, Any]]]:
    hours: dict[datetime, dict[str, dict[str, Any]]] = {}
    for entry in audit_log(start, end):
        hour = start_of_hour(datetime.fromisoformat(entry["timestamp"]).astimezone(UTC))
        if hour >= end:
            continue
        if hour < start:
            break
        hours.setdefault(hour, {}).setdefault(entry["id"], entry)
    return {hour: list(entries.values()) for hour, entries in hours.items()}


# Start after the newest hour already in the bucket, or at the last REWRITE
# hours if that is earlier, and write the hours from there oldest first, one
# object each, a window at a time: a run that fails or runs out of time part
# way leaves no gap for the next one to skip over.
def handler(event: Any, context: Any) -> dict[str, int]:
    end = start_of_hour(datetime.now(UTC) - SETTLE)
    newest = newest_exported_hour()
    start = min(newest + timedelta(hours=1), end - REWRITE) if newest else EARLIEST

    written = {"hours": 0, "entries": 0}
    while start < end and context.get_remaining_time_in_millis() > MIN_REMAINING_MS:
        until = min(start + WINDOW, end)
        hours = hours_between(start, until)
        for hour in sorted(hours):
            # Entries come newest first.
            s3.put_object(
                Bucket=os.environ["BUCKET"],
                Key=object_key(hour),
                Body="".join(json.dumps(e) + "\n" for e in reversed(hours[hour])),
                ContentType="application/x-ndjson",
            )
            written["hours"] += 1
            written["entries"] += len(hours[hour])
        start = until
    return written
