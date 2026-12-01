import http.server
import io
import json
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
import pytest
from moto import mock_aws
from mypy_boto3_s3 import S3Client

import handler as handler_module
from handler import handler

BUCKET = "audit-log"
NOW = datetime(2026, 11, 27, 15, 20, tzinfo=UTC)


class FrozenDatetime(datetime):
    moment = NOW

    @classmethod
    def now(cls, tz: Any = None) -> "FrozenDatetime":
        return cls.fromtimestamp(cls.moment.timestamp(), tz)


class Context:
    def __init__(self, *remaining_ms: int) -> None:
        self.remaining = iter(remaining_ms)

    def get_remaining_time_in_millis(self) -> int:
        return next(self.remaining, 300_000)


def entry(id: str, minutes_ago: int) -> dict[str, Any]:
    timestamp = NOW - timedelta(minutes=minutes_ago)
    return {
        "cursor": f"cursor-{id}",
        "auditLog": {"id": id, "timestamp": f"{timestamp:%Y-%m-%dT%H:%M:%SZ}"},
    }


Request = tuple[str | None, datetime, datetime]


def serve(monkeypatch: pytest.MonkeyPatch, *log: dict[str, Any]) -> list[Request]:
    """Serve `log` (newest first) like the API: filtered to [start, end], two per page."""
    requests: list[Request] = []

    def fetch_page(
        cursor: str | None, start: datetime, end: datetime
    ) -> list[dict[str, Any]]:
        requests.append((cursor, start, end))
        matching = [
            item
            for item in log
            if start <= datetime.fromisoformat(item["auditLog"]["timestamp"]) <= end
        ]
        offset = 0
        if cursor:
            offset = [item["cursor"] for item in matching].index(cursor) + 1
        return matching[offset : offset + 2]

    monkeypatch.setattr(handler_module, "fetch_page", fetch_page)
    monkeypatch.setattr(handler_module, "PAGE_SIZE", 2)
    return requests


@pytest.fixture
def s3(monkeypatch: pytest.MonkeyPatch) -> Iterator[S3Client]:
    monkeypatch.setenv("BUCKET", BUCKET)
    monkeypatch.setenv("RENDER_WORKSPACE_ID", "tea-123")
    monkeypatch.setattr(handler_module, "datetime", FrozenDatetime)
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        monkeypatch.setattr(handler_module, "s3", client)
        yield client


def objects(s3: S3Client) -> dict[str, list[str]]:
    keys = [o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])]
    return {
        key: [
            json.loads(line)["id"]
            for line in s3.get_object(Bucket=BUCKET, Key=key)["Body"]
            .read()
            .splitlines()
        ]
        for key in keys
    }


def test_backfills_every_settled_hour_oldest_first(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(
        monkeypatch,
        entry("unsettled", 5),
        entry("b", 25),
        entry("a", 40),
        entry("d", 145),
        entry("c", 3000),
        entry("old", 60 * 24 * 30),
    )
    written = []
    put_object = s3.put_object

    def spy(**kwargs: Any) -> Any:
        written.append(kwargs["Key"])
        return put_object(**kwargs)

    monkeypatch.setattr(s3, "put_object", spy)

    assert handler({}, Context()) == {"hours": 4, "entries": 5}
    assert written == [
        "2026/10/28/15.jsonl",
        "2026/11/25/13.jsonl",
        "2026/11/27/12.jsonl",
        "2026/11/27/14.jsonl",
    ]
    assert objects(s3) == {
        "2026/10/28/15.jsonl": ["old"],
        "2026/11/25/13.jsonl": ["c"],
        "2026/11/27/12.jsonl": ["d"],
        "2026/11/27/14.jsonl": ["a", "b"],
    }


# NOW is 15:20, so the newest settled hour is 14:00 and the hours from 09:00
# are rewritten every run.
def test_rewrites_the_last_settled_hours(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in ["2025/12/31/23.jsonl", "2026/11/27/12.jsonl", "2026/11/27/09.jsonl"]:
        s3.put_object(Bucket=BUCKET, Key=key, Body=b"")
    requests = serve(monkeypatch, entry("b", 25), entry("a", 145), entry("c", 3000))

    assert handler({}, Context()) == {"hours": 2, "entries": 2}
    assert objects(s3)["2026/11/27/14.jsonl"] == ["b"]
    assert objects(s3)["2026/11/27/12.jsonl"] == ["a"]
    assert objects(s3)["2026/11/27/09.jsonl"] == []
    assert requests[0] == (
        None,
        datetime(2026, 11, 27, 9, tzinfo=UTC),
        datetime(2026, 11, 27, 15, tzinfo=UTC),
    )


def test_backfills_after_the_newest_exported_hour_before_the_rewrite(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    s3.put_object(Bucket=BUCKET, Key="2026/11/27/05.jsonl", Body=b"")
    requests = serve(
        monkeypatch, entry("b", 25), entry("gap", 480), entry("exported", 600)
    )

    assert handler({}, Context()) == {"hours": 2, "entries": 2}
    assert objects(s3) == {
        "2026/11/27/05.jsonl": [],
        "2026/11/27/07.jsonl": ["gap"],
        "2026/11/27/14.jsonl": ["b"],
    }
    assert requests[0][1:] == (
        datetime(2026, 11, 27, 6, tzinfo=UTC),
        datetime(2026, 11, 27, 15, tzinfo=UTC),
    )


def test_picks_up_a_late_entry_until_its_hour_leaves_the_rewrite(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(monkeypatch, entry("b", 25))
    handler({}, Context())

    monkeypatch.setattr(FrozenDatetime, "moment", NOW + timedelta(hours=5))
    serve(monkeypatch, entry("b", 25), entry("late", 30))
    handler({}, Context())
    assert objects(s3)["2026/11/27/14.jsonl"] == ["late", "b"]

    # Documented loss: at 21:20 the hours from 15:00 are rewritten, not 14:00.
    monkeypatch.setattr(FrozenDatetime, "moment", NOW + timedelta(hours=6))
    serve(monkeypatch, entry("b", 25), entry("late", 30), entry("too-late", 35))
    assert handler({}, Context()) == {"hours": 0, "entries": 0}
    assert objects(s3)["2026/11/27/14.jsonl"] == ["late", "b"]


def test_deduplicates_entries_within_an_hour(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    repeated = entry("a", 40)
    serve(monkeypatch, entry("b", 25), repeated, {**repeated, "cursor": "again"})

    assert handler({}, Context()) == {"hours": 1, "entries": 2}
    assert objects(s3) == {"2026/11/27/14.jsonl": ["a", "b"]}


def test_waits_for_the_last_hour_to_settle(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FrozenDatetime, "moment", NOW - timedelta(minutes=11))
    serve(monkeypatch, entry("b", 25), entry("a", 145))

    assert handler({}, Context()) == {"hours": 1, "entries": 1}
    assert objects(s3) == {"2026/11/27/12.jsonl": ["a"]}


def test_stops_between_windows_when_time_runs_low_and_resumes(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(monkeypatch, entry("new", 145), entry("old", 60 * 24 * 30))
    monkeypatch.setattr(handler_module, "EARLIEST", datetime(2026, 10, 25, tzinfo=UTC))

    assert handler({}, Context(300_000, 100_000)) == {"hours": 1, "entries": 1}
    assert objects(s3) == {"2026/10/28/15.jsonl": ["old"]}

    assert handler({}, Context()) == {"hours": 1, "entries": 1}
    assert objects(s3) == {
        "2026/10/28/15.jsonl": ["old"],
        "2026/11/27/12.jsonl": ["new"],
    }


def test_window_boundaries_do_not_duplicate_entries(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    on_boundary = datetime(2026, 11, 1, tzinfo=UTC)
    minutes_ago = int((NOW - on_boundary).total_seconds() // 60)
    serve(monkeypatch, entry("edge", minutes_ago))
    monkeypatch.setattr(handler_module, "EARLIEST", on_boundary - handler_module.WINDOW)

    assert handler({}, Context()) == {"hours": 1, "entries": 1}
    assert objects(s3) == {"2026/11/01/00.jsonl": ["edge"]}


@pytest.fixture
def api_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("RENDER_WORKSPACE_ID", "tea-123")
    with mock_aws():
        secretsmanager = boto3.client("secretsmanager", region_name="us-east-1")
        secret = secretsmanager.create_secret(Name="key", SecretString="rnd_secret")
        monkeypatch.setenv("RENDER_API_KEY_SECRET_ARN", secret["ARN"])
        monkeypatch.setattr(handler_module, "secretsmanager", secretsmanager)
        handler_module.render_api_key.cache_clear()
        yield


@pytest.mark.usefixtures("api_key")
def test_fetch_page_sends_key_cursor_and_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = []

    def open(request: Any, timeout: int) -> io.BytesIO:
        requests.append(request)
        return io.BytesIO(b"[]")

    monkeypatch.setattr(handler_module.opener, "open", open)
    handler_module.fetch_page(
        "abc=", datetime(2026, 11, 20, tzinfo=UTC), datetime(2026, 11, 27, tzinfo=UTC)
    )

    assert requests[0].full_url == (
        "https://api.render.com/v1/owners/tea-123/audit-logs?limit=100"
        "&startTime=2026-11-20T00%3A00%3A00Z&endTime=2026-11-27T00%3A00%3A00Z"
        "&cursor=abc%3D"
    )
    assert requests[0].get_header("Authorization") == "Bearer rnd_secret"


@pytest.mark.usefixtures("api_key")
def test_does_not_follow_redirects() -> None:
    hits: list[str] = []

    class Redirect(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            hits.append(self.path)
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.end_headers()

    server = http.server.HTTPServer(("127.0.0.1", 0), Redirect)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}/audit-logs",
            headers={"Authorization": "Bearer rnd_secret"},
        )
        with pytest.raises(urllib.error.HTTPError) as error:
            handler_module.opener.open(request, timeout=5)
    finally:
        server.shutdown()

    assert error.value.code == 302
    assert hits == ["/audit-logs"]
