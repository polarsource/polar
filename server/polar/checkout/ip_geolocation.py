import argparse
import sys
from collections import defaultdict
from typing import Annotated, cast

import httpx2
import ipinfo_db
import ipinfo_db.reader
from fastapi import Depends, Request

from polar.config import settings
from polar.kit.http import TLS13_CONTEXT

DOWNLOAD_PATH = "https://ipinfo.io/data/free/country_asn.mmdb?token={token}"
DATABASE_PATH = (
    settings.IP_GEOLOCATION_DATABASE_DIRECTORY_PATH
    / settings.IP_GEOLOCATION_DATABASE_NAME
)


async def _get_client_dependency(request: Request) -> "IPGeolocationClient | None":
    """
    Retrieve the IPInfo database client from the FastAPI request state.
    """
    return request.state.ip_geolocation_client


IPGeolocationClient = Annotated[ipinfo_db.Client, Depends(_get_client_dependency)]


def _download_database(access_token: str) -> None:
    """
    Download the IP to Country ASN database.

    This should not be called when starting the server or during a request but
    at build time.

    Args:
        access_token: IPInfo access token.
    """
    with open(DATABASE_PATH, "wb") as db_file:
        with httpx2.Client(verify=TLS13_CONTEXT) as http_client:
            with http_client.stream(
                "GET", DOWNLOAD_PATH.format(token=access_token), follow_redirects=True
            ) as response:
                response.raise_for_status()
                db_file.writelines(response.iter_bytes())


def get_client() -> IPGeolocationClient:
    """
    Open the IP to Country ASN database.

    Returns:
        IPInfo database client.
    """
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            f"Database not found at {DATABASE_PATH}. "
            "Please run `python -m polar.checkout.ip_geolocation ACCESS_TOKEN`."
        )
    return ipinfo_db.Client(path=DATABASE_PATH)


def get_ip_country(client: IPGeolocationClient, ip: str) -> str | None:
    """
    Get the country alpha-2 code for the given IP address, if available.

    Args:
        client: IPInfo database client.
        ip: IP address.

    Returns:
        Country alpha-2 code.
    """
    try:
        ret = cast(str | None, client.getCountry(ip))
    except ValueError:
        return None
    # Convert empty str into None response to ease empty case checking
    if ret == "":
        return None
    return ret


# Territories and their parent countries. IP and payment method lookups can report
# either one, so each pair matches in both directions.
_IP_COUNTRY_ALIAS_PAIRS: list[tuple[str, str]] = [
    ("AX", "FI"),
    ("GP", "FR"),
    ("MQ", "FR"),
    ("RE", "FR"),
    ("GF", "FR"),
    ("YT", "FR"),
    ("MF", "FR"),
    ("BL", "FR"),
    ("PM", "FR"),
    ("NC", "FR"),
    ("PF", "FR"),
    ("WF", "FR"),
    ("TF", "FR"),
    ("MC", "FR"),
    ("AD", "FR"),
    ("AD", "ES"),
    ("SM", "IT"),
    ("VA", "IT"),
    ("FO", "DK"),
    ("GL", "DK"),
    ("BQ", "NL"),
    ("CW", "NL"),
    ("AW", "NL"),
    ("SX", "NL"),
    ("SJ", "NO"),
    ("LI", "CH"),
    ("IM", "GB"),
    ("JE", "GB"),
    ("GG", "GB"),
    ("GI", "GB"),
    ("GI", "ES"),
    ("PR", "US"),
    ("GU", "US"),
    ("VI", "US"),
    ("AS", "US"),
    ("MP", "US"),
    ("UM", "US"),
    ("CX", "AU"),
    ("CC", "AU"),
    ("HM", "AU"),
    ("NF", "AU"),
    ("CK", "NZ"),
    ("NU", "NZ"),
    ("TK", "NZ"),
    ("HK", "CN"),
    ("MO", "CN"),
    ("TW", "CN"),
    ("BM", "GB"),
    ("KY", "GB"),
    ("VG", "GB"),
    ("AI", "GB"),
    ("MS", "GB"),
    ("TC", "GB"),
    ("FK", "GB"),
    ("SH", "GB"),
    ("IO", "GB"),
    ("GS", "GB"),
    ("PN", "GB"),
]


def _build_symmetric(pairs: list[tuple[str, str]]) -> dict[str, frozenset[str]]:
    aliases: defaultdict[str, set[str]] = defaultdict(set)
    for a, b in pairs:
        aliases[a].add(b)
        aliases[b].add(a)
    return {k: frozenset(v) for k, v in aliases.items()}


IP_COUNTRY_ALIASES = _build_symmetric(_IP_COUNTRY_ALIAS_PAIRS)


def get_matching_countries(country: str) -> set[str]:
    return {country, *IP_COUNTRY_ALIASES.get(country, frozenset())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Download the IP to Country ASN database."
    )
    parser.add_argument("access_token", type=str, help="IPInfo access token")
    args = parser.parse_args()

    _download_database(args.access_token)
    sys.stdout.write(f"Database downloaded to {DATABASE_PATH}\n")

__all__ = [
    "IP_COUNTRY_ALIASES",
    "IPGeolocationClient",
    "get_client",
    "get_ip_country",
    "get_matching_countries",
]
