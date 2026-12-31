"""Measured increments only. Do not invent a starting value or split a gap."""
from datetime import timedelta


def record(history, value, clock):
    if "wh" not in value or value["fault"]:
        return
    today = clock.date()
    day = today.isoformat()
    stamp = clock.timestamp()
    total = value["wh"]
    old = history.get("last")
    if old and stamp <= old[0]:
        return
    history["last"] = [stamp, day, total]
    days = history.setdefault("days", {})
    cutoff = (today-timedelta(days=61)).isoformat()
    for key in list(days):
        if key < cutoff:
            del days[key]
    # Per date: Wh within the date, Wh crossing midnight within the
    # same month, unassigned Wh crossing months, counts and discontinuities.
    row = days.setdefault(day, [0, 0, 0, 0, 0, 0])
    if not old:
        return
    diff = total-old[2]
    if diff < 0:
        row[4] += 1
        return
    if stamp-old[0] > 90:
        row[5] += 1
    bucket = 0 if day == old[1] else 1 if day[:7] == old[1][:7] else 2
    row[bucket] += diff
    if not bucket:
        row[3] += 1


def amount(wh, tariff):
    text = f"{wh/1000:.3f} kWh"
    if tariff is not None:
        text += f" · {wh * tariff / 1000000:.2f} €"
    return text.replace(".", ",")


def summary(history, clock, period=""):
    day = clock.date().isoformat()
    days = history.get("days", {})
    tariff = history.get("tariff")
    if period == "week":
        monday = (clock.date()-timedelta(days=clock.weekday())).isoformat()
        week = [v for k,v in days.items() if monday <= k <= day]
        if not any(v[3] for v in week):
            return "Für diese Woche fehlen Messpaare innerhalb eines Tages."
        result = "Diese Woche erfasst " + amount(sum(v[0] for v in week), tariff)
        if any(v[1] or v[2] for v in week):
            result += " · Differenzen über Mitternacht ausgeklammert"
        if any(v[4] or v[5] for v in week):
            result += " · Zählerwechsel oder Messpausen"
        return result
    month = [v for k, v in days.items() if k[:7] == day[:7] and k <= day]
    if not month:
        return "Für diesen Monat fehlen Zählerstände."
    row = days.get(day)
    result = []
    if period != "month":
        result.append("Heute erfasst " + (amount(row[0], tariff) if row and row[3] else "–"))
    if period != "today":
        known = any(v[3] or v[1] for v in month)
        result.append("Diesen Monat erfasst " +
                      (amount(sum(v[0]+v[1] for v in month), tariff) if known else "–"))
    if not any(v[3] or v[1] for v in month):
        result.append("Zweiter Messwert erforderlich")
    if sum(v[1] for v in month) and period != "month":
        result.append("Tagesgrenzen nur im Monatswert")
    if sum(v[2] for v in month):
        result.append("Verbrauch über Monatsgrenze ausgeklammert")
    if any(v[4] for v in month):
        result.append("Zähler gesunken · neuer Ausgangswert")
    if any(v[5] for v in month):
        result.append("Messpausen im Monat")
    return " · ".join(result)


def state(history, clock):
    if not history.get("last"):
        return None
    tariff = history.get("tariff")
    days = history["days"]
    return dict(summary=summary(history, clock), tariff=tariff,
                days=[dict(date=key, amount=amount(days[key][0], tariff) if days[key][3] else "–",
                           reset=bool(days[key][4]), gap=bool(days[key][5]))
                      for key in sorted(days, reverse=True)[:31]])
