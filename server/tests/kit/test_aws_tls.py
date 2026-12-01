import ssl
from typing import Any

import boto3


def test_boto3_clients_require_tls13() -> None:
    client: Any = boto3.client(
        "s3",
        region_name="us-east-2",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )

    pool_manager = client._endpoint.http_session._manager
    ssl_context = pool_manager.connection_pool_kw["ssl_context"]

    assert ssl_context.minimum_version == ssl.TLSVersion.TLSv1_3
    assert ssl_context.verify_mode == ssl.CERT_REQUIRED
