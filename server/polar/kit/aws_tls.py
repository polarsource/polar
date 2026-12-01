import ssl

from botocore.httpsession import URLLib3Session

_get_ssl_context = URLLib3Session._get_ssl_context  # type: ignore[attr-defined]


def _get_tls13_ssl_context(self: URLLib3Session) -> ssl.SSLContext:
    context: ssl.SSLContext = _get_ssl_context(self)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    return context


# botocore has no TLS version option: every boto3 client builds its SSL context here.
URLLib3Session._get_ssl_context = _get_tls13_ssl_context  # type: ignore[attr-defined]
