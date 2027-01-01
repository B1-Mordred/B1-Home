"""Current commitments against one physical stock. Never allocate stock during a read."""
import math
import time
from datetime import date, datetime

from .. import personal
from ..partner import twin

SCHEMA = """
CREATE TABLE IF NOT EXISTS inventory_plans(
 item INTEGER NOT NULL, project TEXT NOT NULL, reserved INTEGER NOT NULL DEFAULT 0,
 shopping INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(item,project));
CREATE INDEX IF NOT EXISTS inventory_plan_project ON inventory_plans(project);
CREATE INDEX IF NOT EXISTS inventory_link_item ON inventory_links(item);
CREATE TABLE IF NOT EXISTS inventory_usage(
 item INTEGER NOT NULL, rev INTEGER NOT NULL, stamp INTEGER NOT NULL, amount INTEGER NOT NULL,
 PRIMARY KEY(item,rev));
CREATE INDEX IF NOT EXISTS inventory_usage_stamp ON inventory_usage(item,stamp);
"""


def models(inv, projects, project):
    if project not in projects:
        projects[project] = (twin.read(inv.db, project)[1] if inv.d.partner.enabled
                             and inv.level(project) and inv.d.policy.manual_limit(project, "partner") else {})
    return projects[project]


def project(inv, p, owner, row, projects):
    ident = row["id"]
    held, manual = {}, 0
    for dest, qty, shopping in inv.db.execute(
            "SELECT project,reserved,shopping FROM inventory_plans WHERE item=?", (ident,)):
        # A privacy pause must never make reserved units bookable by another project.
        held[dest] = qty
        if p == dest:
            manual = shopping
    needs = {}
    if not row["archived"] and inv.d.partner.enabled and inv.d.policy.manual_limit(p, "partner"):
        for dest, node in inv.db.execute("""SELECT l.project,l.node FROM inventory_links l
                LEFT JOIN inventory_grants g ON l.item=g.item AND g.project=l.project
                WHERE l.item=? AND (l.project=? OR g.mode IN ('read','book'))""", (ident,owner)):
            model = models(inv, projects, dest)
            if node in model:
                needs[dest] = model[node]["need"]
    mine = held.get(p, 0)
    reserved = sum(held.values())
    demand = sum(max(held.get(k, 0), needs.get(k, 0)) for k in held.keys() | needs.keys())
    other = demand - max(mine, needs.get(p, 0))
    row.update(mine=mine, reserved=reserved, available=row["stock"] - reserved + mine,
               demand=demand, need=needs.get(p, 0), planned=max(mine, row["stock"] - other),
               gap=max(0, demand - row["stock"]), manual=manual)
    row["buy"] = max(row["gap"], row["missing"], manual)
    row["advice"] = []
    if not row["own"] or row["archived"]:
        return
    now = int(time.time())
    if row["kind"] == "supply":
        first, last, total = inv.db.execute("""SELECT MIN(stamp),MAX(stamp),SUM(amount)
               FROM inventory_usage WHERE item=? AND stamp BETWEEN ? AND ?""",
                                     (ident, now-30*86400, now)).fetchone()
        if (first is not None and datetime.fromtimestamp(first,personal.ZONE).date()
                != datetime.fromtimestamp(last,personal.ZONE).date()):
            remaining = math.floor(max(0, row["stock"] - reserved)*30/total)
            row.update(usage=total, days=remaining)
            if remaining <= 14:
                row["advice"].append(f"Freier Vorrat reicht voraussichtlich noch {remaining} Tage "
                                     f"bei {total} {row['unit']} Verbrauch in 30 Tagen.")
    due = row.get("due")
    if due:
        left = (date.fromisoformat(due) - datetime.fromtimestamp(now, personal.ZONE).date()).days
        if left <= 14:
            row["advice"].append("Wartung " + ("überfällig" if left < 0 else "fällig") + " am " + due + ".")


def shopping(rows):
    return [dict(id=r["id"], name=r["name"], amount=r["buy"], unit=r["unit"],
                 minimum=r["missing"], gap=r["gap"], manual=r["manual"])
            for r in rows if not r["archived"] and r["buy"]]


def write(db, p, ident, op, amount, rev):
    if op in ("reserve", "shop"):
        field = "reserved" if op=="reserve" else "shopping"
        db.execute(f"""INSERT INTO inventory_plans(item,project,{field}) VALUES(?,?,?)
                    ON CONFLICT(item,project) DO UPDATE SET {field}=excluded.{field}""", (ident,p,amount))
    if op=="out":
        db.execute("UPDATE inventory_plans SET reserved=MAX(0,reserved-?) WHERE item=? AND project=?",
                   (amount,ident,p))
        db.execute("INSERT INTO inventory_usage VALUES(?,?,?,?)", (ident,rev,int(time.time()),amount))
    if op=="in":
        db.execute("UPDATE inventory_plans SET shopping=MAX(0,shopping-?) WHERE item=? AND project=?",
                   (amount,ident,p))
    db.execute("DELETE FROM inventory_plans WHERE item=? AND reserved=0 AND shopping=0", (ident,))
