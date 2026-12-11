import base64
from dataclasses import dataclass
from datetime import date
from string import capwords
from urllib.parse import quote

import httpx2

from polar.config import settings
from polar.kit.http import SSRFBlockedError, SSRFSafeTransport

BUFO_URL = "https://raw.githubusercontent.com/tfritzy/bufo.fun/60087f8de38d6a7049380b5337a91d50080a57ad/site/public"
IMAGE_TYPES = {
    "png": "image/png",
    "gif": "image/gif",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}
MAX_IMAGE_BYTES = 512 * 1024


@dataclass(frozen=True)
class Bufo:
    name: str
    image: str


_cache: dict[date, Bufo] = {}


async def get_daily_bufo(day: date) -> Bufo | None:
    if day in _cache:
        return _cache[day]
    try:
        async with httpx2.AsyncClient(
            base_url=BUFO_URL,
            transport=SSRFSafeTransport(),
            timeout=3,
            headers={"User-Agent": settings.POLAR_USER_AGENT},
        ) as client:
            listing = (await client.get("/bufo-data.json")).raise_for_status().json()
            candidates = [
                (item["id"], item["fileType"])
                for item in listing["bufos"]
                if item["fileType"] in IMAGE_TYPES
            ]
            name, file_type = candidates[day.toordinal() % len(candidates)]
            path = quote(f"{name}.{file_type}", safe="")
            image = (await client.get(f"/bufos/{path}")).raise_for_status().content
    except (
        httpx2.HTTPError,
        SSRFBlockedError,
        ValueError,
        LookupError,
        TypeError,
        ZeroDivisionError,
    ):
        return None
    if len(image) > MAX_IMAGE_BYTES:
        return None
    bufo = Bufo(
        name=capwords(str(name).replace("-", " ")),
        image=f"data:{IMAGE_TYPES[file_type]};base64,{base64.b64encode(image).decode()}",
    )
    _cache.clear()
    _cache[day] = bufo
    return bufo
