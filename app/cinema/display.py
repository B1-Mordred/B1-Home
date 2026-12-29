"""Public receiver labels. Only the directory and the owner supply free text."""

import re

from ..nodes import catalog as c

TYPES = {
    "samsung": "Samsung TV", "cast": "Chromecast", "dlna": "DLNA-Gerät",
    "plex": "Plex Companion", "terminal": "Raumterminal", "browser": "Dieser Browser",
}
BRANDS = {
    name.casefold(): name
    for name in ("Samsung", "LG", "Sony", "Philips", "Panasonic", "Google", "Denon", "Yamaha", "Bose")
}
# Never project friendlyName, HTTP headers, arbitrary model text or serial numbers.
MODEL = re.compile(r"(?:[A-Z]{1,5}\d{1,4}[A-Z0-9-]{0,8}|Chromecast(?: Ultra)?|Google TV)", re.I | re.ASCII)


def candidates(d, project, session, rows):
    state = d.discovery.state(project, media_setup=session)
    labels = {row["id"]: row for row in state["devices"] if row["online"]}
    for row in rows:
        saved = labels.get(row["ref"], {})
        brand = BRANDS.get(str(row.get("manufacturer") or "").casefold(), "")
        model = c.device_text(row.get("model"), 20)
        if not MODEL.fullmatch(model):
            model = ""
        row.update(
            manufacturer=brand,
            model=model,
            name=saved.get("name") or TYPES[row["type"]],
            room=saved.get("room", ""),
            note=saved.get("note", ""),
        )
    c.device_titles(rows)


def configured(rows):
    for row in rows:
        if row.pop("mac", ""):  # Older gateways returned the full address.
            row["hasMac"] = True
        row.update(
            name=c.device_text(row.get("name"), 64) or TYPES[row["type"]],
            room=c.device_text(row.get("room"), 48),
            note=c.device_text(row.get("note")),
        )
    c.device_titles(rows)
