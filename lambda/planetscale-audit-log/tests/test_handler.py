import io
import json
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


def entry(id: str, minutes_ago: int) -> dict[str, Any]:
    created_at = NOW - timedelta(minutes=minutes_ago)
    return {"id": id, "created_at": created_at.strftime("%Y-%m-%dT%H:%M:%S.000Z")}


def serve(monkeypatch: pytest.MonkeyPatch, *pages: list[dict[str, Any]]) -> list[int]:
    fetched: list[int] = []
    responses = {
        None if index == 0 else str(index): {
            "data": data,
            "has_next": index < len(pages) - 1,
            "cursor_end": str(index + 1),
        }
        for index, data in enumerate(pages)
    }

    def fetch_page(cursor: str | None) -> dict[str, Any]:
        fetched.append(int(cursor or 0))
        return responses[cursor]

    monkeypatch.setattr(handler_module, "fetch_page", fetch_page)
    return fetched


def at(hours_later: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(FrozenDatetime, "moment", NOW + timedelta(hours=hours_later))


def export(s3: S3Client, key: str) -> None:
    s3.put_object(Bucket=BUCKET, Key=key, Body=b"")


def spy_writes(s3: S3Client, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    written: list[str] = []
    put_object = s3.put_object

    def spy(**kwargs: Any) -> Any:
        written.append(kwargs["Key"])
        return put_object(**kwargs)

    monkeypatch.setattr(s3, "put_object", spy)
    return written


@pytest.fixture
def s3(monkeypatch: pytest.MonkeyPatch) -> Iterator[S3Client]:
    monkeypatch.setenv("BUCKET", BUCKET)
    monkeypatch.setenv("PLANETSCALE_ORGANIZATION", "polar")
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


# NOW is 15:20, so the newest settled hour is 14:00 and the window is 09-14.
# Minutes ago -> hour: 21-80 -> 14, 81-140 -> 13, 141-200 -> 12, 420 -> 08,
# 480 -> 07, 540 -> 06, 600 -> 05.


def test_backfills_every_settled_hour_oldest_first(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(
        monkeypatch,
        [entry("unsettled", 5), entry("b", 25), entry("a", 40)],
        [entry("d", 145), entry("c", 3000)],
    )
    written = spy_writes(s3, monkeypatch)

    assert handler({}, None) == {"hours": 3, "entries": 4}
    assert written == [
        "2026/11/25/13.jsonl",
        "2026/11/27/12.jsonl",
        "2026/11/27/14.jsonl",
    ]
    assert objects(s3) == {
        "2026/11/25/13.jsonl": ["c"],
        "2026/11/27/12.jsonl": ["d"],
        "2026/11/27/14.jsonl": ["a", "b"],
    }


def test_stops_paging_after_the_newest_exported_hour_before_the_window(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    export(s3, "2026/11/27/07.jsonl")
    fetched = serve(
        monkeypatch,
        [entry("b", 25), entry("a", 480)],
        [entry("older", 500), entry("oldest", 3000)],
        [entry("never-fetched", 4000)],
    )

    assert handler({}, None) == {"hours": 1, "entries": 1}
    assert fetched == [0, 1]
    assert objects(s3) == {"2026/11/27/07.jsonl": [], "2026/11/27/14.jsonl": ["b"]}


def test_waits_for_the_last_hour_to_settle(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FrozenDatetime, "moment", NOW - timedelta(minutes=11))
    serve(monkeypatch, [entry("b", 25), entry("a", 145)])

    assert handler({}, None) == {"hours": 1, "entries": 1}
    assert objects(s3) == {"2026/11/27/12.jsonl": ["a"]}


def test_an_out_of_order_entry_does_not_stall(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    export(s3, "2026/11/27/12.jsonl")
    serve(monkeypatch, [entry("late", 145), entry("b", 25)])

    assert handler({}, None) == {"hours": 2, "entries": 2}
    assert objects(s3)["2026/11/27/12.jsonl"] == ["late"]
    assert objects(s3)["2026/11/27/14.jsonl"] == ["b"]


def test_picks_up_a_late_entry_until_its_hour_leaves_the_window(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(monkeypatch, [entry("b", 25)])
    handler({}, None)

    at(5, monkeypatch)
    serve(monkeypatch, [entry("late", 30), entry("b", 25)])
    handler({}, None)
    assert objects(s3)["2026/11/27/14.jsonl"] == ["late", "b"]

    # Documented loss: at 21:20 the window is 15-20, and hour 14 is exported.
    at(6, monkeypatch)
    serve(monkeypatch, [entry("too-late", 35), entry("late", 30), entry("b", 25)])
    assert handler({}, None) == {"hours": 0, "entries": 0}
    assert objects(s3)["2026/11/27/14.jsonl"] == ["late", "b"]


def test_out_of_order_pages(s3: S3Client, monkeypatch: pytest.MonkeyPatch) -> None:
    export(s3, "2026/11/27/05.jsonl")
    fetched = serve(
        monkeypatch,
        [entry("12a", 190), entry("07", 480), entry("14b", 25)],
        [entry("05", 600), entry("14a", 70), entry("12b", 150)],
        [entry("08", 420), entry("old", 3000)],
        [entry("05-again", 610)],
        [entry("never-fetched", 4000)],
    )
    written = spy_writes(s3, monkeypatch)

    assert handler({}, None) == {"hours": 4, "entries": 6}
    assert fetched == [0, 1, 2, 3]
    assert written == [
        "2026/11/27/07.jsonl",
        "2026/11/27/08.jsonl",
        "2026/11/27/12.jsonl",
        "2026/11/27/14.jsonl",
    ]
    assert objects(s3)["2026/11/27/12.jsonl"] == ["12a", "12b"]
    assert objects(s3)["2026/11/27/14.jsonl"] == ["14a", "14b"]


def test_backfills_a_gap_older_than_the_window(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    export(s3, "2026/11/27/05.jsonl")
    export(s3, "2026/11/27/14.jsonl")
    serve(
        monkeypatch,
        [entry("b", 25), entry("gap-b", 540), entry("gap-a", 480)],
        [entry("old", 600)],
    )

    handler({}, None)

    assert objects(s3) == {
        "2026/11/27/05.jsonl": [],
        "2026/11/27/06.jsonl": ["gap-b"],
        "2026/11/27/07.jsonl": ["gap-a"],
        "2026/11/27/14.jsonl": ["b"],
    }


def test_a_failed_run_leaves_no_gap(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    export(s3, "2026/11/27/05.jsonl")
    pages = [
        [entry("b", 25), entry("gap-b", 480), entry("gap-a", 540)],
        [entry("old", 600)],
    ]
    serve(monkeypatch, *pages)
    put_object = s3.put_object

    def fail_on_07(**kwargs: Any) -> Any:
        if kwargs["Key"] == "2026/11/27/07.jsonl":
            raise RuntimeError("boom")
        return put_object(**kwargs)

    monkeypatch.setattr(s3, "put_object", fail_on_07)
    with pytest.raises(RuntimeError):
        handler({}, None)
    assert list(objects(s3)) == ["2026/11/27/05.jsonl", "2026/11/27/06.jsonl"]

    monkeypatch.setattr(s3, "put_object", put_object)
    serve(monkeypatch, *pages)
    handler({}, None)
    assert objects(s3) == {
        "2026/11/27/05.jsonl": [],
        "2026/11/27/06.jsonl": ["gap-a"],
        "2026/11/27/07.jsonl": ["gap-b"],
        "2026/11/27/14.jsonl": ["b"],
    }


def test_deduplicates_entries_within_an_hour(
    s3: S3Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(monkeypatch, [entry("b", 25), entry("a", 40)], [entry("a", 40)])

    assert handler({}, None) == {"hours": 1, "entries": 2}
    assert objects(s3) == {"2026/11/27/14.jsonl": ["a", "b"]}


def test_fetch_page_sends_token_and_cursor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLANETSCALE_ORGANIZATION", "polar")
    requests = []

    def urlopen(request: Any, timeout: int) -> io.BytesIO:
        requests.append(request)
        return io.BytesIO(b'{"data": []}')

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    with mock_aws():
        secretsmanager = boto3.client("secretsmanager", region_name="us-east-1")
        secret = secretsmanager.create_secret(
            Name="token", SecretString="pscale_tkn_secret"
        )
        monkeypatch.setenv("PLANETSCALE_TOKEN_SECRET_ARN", secret["ARN"])
        monkeypatch.setattr(handler_module, "secretsmanager", secretsmanager)
        handler_module.planetscale_token.cache_clear()

        handler_module.fetch_page("abc")

    assert requests[0].full_url == (
        "https://api.planetscale.com/v1/organizations/polar/audit-log"
        "?limit=100&starting_after=abc"
    )
    assert requests[0].get_header("Authorization") == "Bearer pscale_tkn_secret"
