"""Require an explicit brand to avoid addressing a different plug with the same name."""

import re

from ..shelly.voice import parse as channel


def parse(text):
    phrase = " ".join(text.casefold().split())
    match = re.fullmatch(
        r"(.*?)(?:\btuya|\bsmart ?life)[ -]+(?:steckdose |lampe |licht |schalter )?(.+)", phrase
    )
    if not match:
        return
    prefix, name = match.groups()
    if "shelly" in phrase or re.search(r"\b(?:tuya|smart ?life)\b", name):
        return
    prefix = re.sub(r"(?:die |den |das )?(?:steckdose |lampe |licht |schalter )?$", "", prefix)
    return channel(prefix + "shelly " + name)
