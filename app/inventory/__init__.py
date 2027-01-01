"""One local stock ledger. Only reviewed desk actions and fresh voice confirmations can post."""
import json
import re
import secrets
import time

from .. import authority, memory
from ..delegation.spec import clean, dump, fields
from ..partner import twin
from ..personal import integer

SCHEMA = """
CREATE TABLE IF NOT EXISTS inventory_items(
 id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL, rev INTEGER NOT NULL,
 code TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL, unit TEXT NOT NULL,
 minimum INTEGER NOT NULL, bins TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
 UNIQUE(project,code));
CREATE TABLE IF NOT EXISTS inventory_grants(
 item INTEGER NOT NULL, project TEXT NOT NULL, mode TEXT NOT NULL, PRIMARY KEY(item,project));
CREATE INDEX IF NOT EXISTS inventory_target ON inventory_grants(project);
CREATE TABLE IF NOT EXISTS inventory_links(
 project TEXT NOT NULL, node TEXT NOT NULL, item INTEGER NOT NULL,
 PRIMARY KEY(project,node), UNIQUE(project,item));
CREATE TABLE IF NOT EXISTS inventory_events(
 item INTEGER NOT NULL, rev INTEGER NOT NULL, stamp INTEGER NOT NULL, source TEXT NOT NULL,
 detail TEXT NOT NULL, stock INTEGER NOT NULL, PRIMARY KEY(item,rev));
"""
UNITS = ("Stück", "g", "ml", "mm", "m", "Rollen", "Packungen")
MOVES = {"in": "Zugang", "out": "Entnahme", "move": "Umlagerung", "count": "Inventur"}
LIMIT = 1000000


class Problem(ValueError):
    """Fixed, safe operator messages."""


class CodeProblem(Problem):
    """Point to the article code, never to the login form."""


class Changed(Problem):
    """A stale selection or changed authority requires a fresh project projection."""


def key(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def label(value, n=60):
    value = " ".join(clean(value, n).split())
    if (not key(value) or not re.fullmatch(r"[\w .,+/()äöüÄÖÜß–-]+", value)
            or re.search(r"\b(?:hey jarvis|bestätig\w*|buche\w*|passwort|anmeldecode|sudo)\b", key(value))):
        raise Problem("Bitte eine eindeutige Bezeichnung ohne Anweisung verwenden.")
    return value


def place(value, bins):
    value = label(value, 48)
    return next((k for k in bins if key(k) == key(value)), value)


def code(value):
    if isinstance(value, str) and not value.strip():
        raise CodeProblem("Bitte einen eindeutigen Artikelcode eingeben.")
    try:
        value = label(value, 48).upper()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9._/-]{0,47}", value):
            raise ValueError()
    except ValueError:
        raise CodeProblem("Artikelcode prüfen. Mit A–Z oder einer Ziffer beginnen. Danach sind auch Punkt, Unterstrich, Bindestrich und Schrägstrich erlaubt.") from None
    return value


def stock(row):
    return sum(row["bins"].values())


def movement(row, op, args):
    fields(args, ("id", "rev", "amount", "place", "target") if op == "move" else ("id", "rev", "amount", "place"))
    bins = row["bins"].copy()
    old = stock(row)
    qty = integer(args["amount"], 0 if op == "count" else 1, LIMIT)
    src = place(args["place"], bins)
    current = bins.get(src, 0)
    detail = f"{MOVES[op]} · {qty} {row['unit']} · {src}"
    if op in ("out", "move"):
        if current < qty:
            raise Problem("An diesem Lagerort reicht der Bestand nicht aus.")
        bins[src] -= qty
    elif op == "in":
        bins[src] = current + qty
    else:
        if current == qty:
            raise Problem("Die gezählte Menge entspricht dem vorhandenen Bestand.")
        bins[src] = qty
        detail += f" · vorher {current}"
    if op == "move":
        dst = place(args["target"], bins)
        if dst == src:
            raise Problem("Bitte einen anderen Zielort wählen.")
        bins[dst] = bins.get(dst, 0) + qty
        detail += " nach " + dst
    bins = {k: v for k, v in bins.items() if v}
    total = sum(bins.values())
    if row["kind"] == "asset" and total > 1:
        raise Problem("Ein Einzelgegenstand darf höchstens einmal vorhanden sein.")
    if total > LIMIT or len(bins) > 64:
        raise Problem("Maximal eine Million Einheiten an 64 Lagerorten pro Artikel.")
    return bins, detail + f" · Gesamtbestand von {old} auf {total} {row['unit']}"


from . import catalog, planning, workshop


def erase_project(db, p):
    for table in ("inventory_grants", "inventory_events", "inventory_plans", "inventory_usage", "inventory_catalog", "inventory_public"):
        db.execute(f"DELETE FROM {table} WHERE item IN (SELECT id FROM inventory_items WHERE project=?)", (p,))
    db.execute("DELETE FROM inventory_public WHERE project=?", (p,))
    db.execute("DELETE FROM inventory_plans WHERE project=?", (p,))
    db.execute("DELETE FROM inventory_grants WHERE project=?", (p,))
    db.execute("DELETE FROM inventory_links WHERE project=?", (p,))
    # Foreign links to a removed AUTOINCREMENT id stay unavailable until deliberately reassigned.
    db.execute("DELETE FROM inventory_items WHERE project=?", (p,))


def wipe_scope(db, p):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventory_items'").fetchone():
        return []
    return list(db.execute("SELECT id,rev,code FROM inventory_items WHERE project=? ORDER BY id", (p,)))


class Inventory:
    def __init__(self, desk):
        self.d, self.db = desk, desk.db
        self.db.executescript(SCHEMA + catalog.SCHEMA + planning.SCHEMA)

    def level(self, p):
        if self.d.front.remote or self.d.initiative.private(p):
            return 0
        return min(self.d.policy.manual_limit(p, tool) for tool in ("inventory", "memory"))

    def ensure(self, p, n, s=None):
        if self.level(p) < n or s is not None and (
            s.get("private") or p != s.get("project") or s.get("expiry", float("inf")) <= time.monotonic()
        ):
            raise Changed("Inventar und Gedächtnis im lokalen Projekt freigeben. Privatmodus und Notstopp prüfen.")

    def links(self, p):
        return dict(self.db.execute("SELECT node,item FROM inventory_links WHERE project=?", (p,)))

    def items(self, p, ident=None, *, archived=False, docs=None, own_only=False):
        self.ensure(p, 1)
        query = """SELECT i.*,g.mode,c.data,length(c.photo)>0 AS has_photo FROM inventory_items i
                   LEFT JOIN inventory_catalog c ON c.item=i.id LEFT JOIN inventory_grants g
                   ON i.id=g.item AND g.project=? WHERE (i.project=? OR g.mode IS NOT NULL)"""
        args = [p, p]
        if own_only:
            query += " AND i.project=?"
            args.append(p)
        if ident is not None:
            query += " AND i.id=?"
            args.append(integer(ident, 1))
        if not archived:
            query += " AND i.archived=0"
        level = self.level(p)
        levels = {p: level}
        projects = {}
        for record in self.db.execute(query + " ORDER BY i.name COLLATE NOCASE,i.id", args):
            row = dict(record)
            owner = row.pop("project")
            if owner not in levels:
                levels[owner] = self.level(owner)
            if not levels[owner]:
                continue
            row["own"] = owner == p
            row["mode"] = "owner" if row["own"] else row["mode"]
            row["level"] = min(level, levels[owner],
                               1 if row["mode"] == "read" else 4)
            row["bins"] = json.loads(row["bins"])
            row["stock"] = stock(row)
            row["missing"] = max(0, row["minimum"] - row["stock"])
            catalog.decorate(row,row.pop("data"),docs or {},row.pop("has_photo"))
            planning.project(self,p,owner,row,projects)
            yield row

    def get(self, p, ident, archived=False, *, docs=None):
        row = next(self.items(p, integer(ident, 1), archived=archived, docs=docs), None)
        if not row:
            raise Changed("Artikel nicht verfügbar. Freigabe und Datenstand prüfen.")
        return row

    def project_rows(self, p, rows, *, own_only=False):
        """Overlay live balances only for consumers. Historical versions retain their original values."""
        links = self.links(p)
        if not links:
            return rows
        available = {r["id"]: r for r in self.items(p, own_only=own_only)} if self.level(p) else {}
        result = dict(rows)
        for node, ident in links.items():
            if node in rows:
                item = available.get(ident)
                result[node] = dict(rows[node], central=True, stock=item["planned"] if item else None)
        return result

    def view(self, p):
        level = self.level(p)
        if not level:
            return dict(level=0)
        docs = {v["id"]:v for v in catalog.documents(self,p)}
        items = list(self.items(p, archived=True,docs=docs))
        grants = {}
        for ident, dest, mode in self.db.execute("""SELECT g.item,g.project,g.mode FROM inventory_grants g
              JOIN inventory_items i ON i.id=g.item WHERE i.project=?""", (p,)):
            grants.setdefault(ident, {})[dest] = mode
        public = {}
        for ident,dest in self.db.execute("""SELECT a.item,a.project FROM inventory_public a
                JOIN inventory_items i ON a.item=i.id WHERE i.project=?""",(p,)):
            public.setdefault(ident,[]).append(dest)
        for row in items:
            row["grants"] = grants.get(row["id"], {})
            row["publicGrants"] = public.get(row["id"],[])
        nodes, rev = [], 0
        if self.d.partner.enabled and self.d.policy.manual_limit(p, "partner") >= 2 and level >= 2:
            rev, rows = twin.read(self.db, p)
            links = self.links(p)
            active = {r["id"] for r in items if not r["archived"]}
            nodes = [dict(name=k, stock=v["stock"], need=v["need"], linked=k in links,
                          item=links[k] if links.get(k) in active else 0) for k, v in rows.items()]
        bill=workshop.parts(self,p,items)[1] if rev else []
        vision = catalog.vision_access(self,p)
        issues = [r["code"] for r in items if r["own"] and (
            r["reserved"]>r["stock"] or not self.db.execute("""SELECT 1 FROM inventory_events
            WHERE item=? AND rev=? AND stock=?""",(r["id"],r["rev"],r["stock"])).fetchone())]
        return dict(level=level, items=items, nodes=nodes, model=rev, units=UNITS, bill=bill,
                    shopping=planning.shopping(items), documents=list(docs.values()),
                    vision=vision, camera=vision and self.d.ops.vision.state(p)["camera"], issues=issues)

    def check_code(self, p, value, skip=None):
        if any(r["code"] == value and r["id"] != skip for r in self.items(p, archived=True)):
            raise CodeProblem("Dieser Code ist bereits vergeben. Bestehenden Artikel öffnen oder verknüpfen.")

    def prepare(self, p, op, a, *, voice=False, photo=None):
        """Return a canonical proposal. Rebuild under the same gates immediately before applying it."""
        self.ensure(p, 4 if voice else 2)
        if not isinstance(a, dict) or voice and op not in ("in", "out", "move", "reserve", "shop","batch"):
            raise ValueError()
        if op=="batch":
            fields(a,())
            return workshop.proposal(self,p,voice)
        model = None
        if op in ("import", "link", "unlink"):
            self.d.partner.ensure(p, 2)
            rev, rows = twin.read(self.db, p)
            node = clean(a["node"], 72)
            links = self.links(p)
            if rev != integer(a["model"], 1) or node not in rows:
                raise Problem("Der Projektzwilling hat sich geändert. Bitte neu laden.")
            model = (rev, node, links.get(node))
            if op == "unlink":
                fields(a, ("model", "node"))
                if not model[2]:
                    raise ValueError()
                return model, f"Verknüpfung lösen · {node} · bisheriger Projektbestand {rows[node]['stock']} gilt wieder."
            if op == "import" and node in links:
                raise Problem("Dieser Eintrag ist bereits verknüpft.")
        if op in ("create", "import"):
            if op == "create":
                fields(a, ("name", "unit", "amount", "kind", "place", "code", "minimum"))
                name, unit, amount = label(a["name"], 72), a["unit"], integer(a["amount"], 0, LIMIT)
            else:
                fields(a, ("model", "node", "place", "code", "minimum", "kind"))
                name, unit, amount = label(node, 72), "Stück", rows[node]["stock"]
            kind = a["kind"]
            minimum = integer(a["minimum"], 0, LIMIT)
            if kind not in ("asset", "supply") or unit not in UNITS:
                raise ValueError()
            if kind == "asset" and (unit != "Stück" or max(amount, minimum) > 1):
                raise Problem("Einzelgegenstände mit eigenem Code und 0 oder 1 Stück anlegen.")
            value = code(a["code"])
            self.check_code(p, value)
            location = place(a["place"], {}) if amount else ""
            bins = {location: amount} if amount else {}
            title = "Einzelgegenstand" if kind == "asset" else "Verbrauchsmaterial"
            detail = f"{title} · {name} · {value} · Anfangsbestand {amount} {unit} {location} · Minimum {minimum}"
            if op == "import":
                detail += " · einmalig übernehmen und mit dem Projektzwilling verknüpfen"
            return (model, name, value, kind, unit, minimum, bins), detail
        row = self.get(p, a["id"], op == "restore")
        if row["rev"] != integer(a["rev"], 1):
            raise Changed("Der Bestand hat sich geändert. Bitte erneut prüfen.")
        if not row["own"] and op not in (*MOVES, "link", "reserve", "shop"):
            raise ValueError()
        title = row["name"] + " · " + row["code"] + " · "
        if op == "link":
            fields(a, ("id", "rev", "model", "node"))
            if row["unit"] != "Stück" or row["id"] in links.values():
                raise Problem("Bitte einen noch freien Artikel in Stück wählen.")
            return model, title + f"mit {node} verknüpfen · {stock(row)} Stück · Bedarf fließt in die gemeinsame Planung ein. Projektmenge wird nicht addiert."
        if row["level"] < (4 if voice else 2):
            raise Changed("Für diesen Artikel fehlt die Buchungsfreigabe.")
        if op in ("reserve","shop"):
            fields(a, ("id","rev","amount"))
            amount = integer(a["amount"], 1 if voice else 0, 1 if row["kind"]=="asset" else LIMIT)
            if op=="reserve" and amount > row["available"]:
                raise Problem("Zu wenig frei verfügbar. Reservierungen anderer Projekte bleiben geschützt.")
            what = "Reservierung" if op=="reserve" else "Manueller Einkaufsbedarf"
            old = row["mine"] if op=="reserve" else row["manual"]
            owner, = self.db.execute("SELECT project FROM inventory_items WHERE id=?", (row["id"],)).fetchone()
            return (amount, self.d.policy.view(owner)["epoch"]), title+f"{what} von {old} auf {amount} {row['unit']}"
        if op=="catalog":
            value, detail = catalog.prepare(self,p,row,a)
            if (json.loads(value)["publicTerm"]!=row.get("publicTerm","") and
                    self.db.execute("SELECT 1 FROM inventory_public WHERE item=?", (row["id"],)).fetchone()):
                detail += " · Suchbegriff geändert. Bisherige Freigaben zur Preissuche entfallen."
            return value, title+detail
        if op=="picture":
            value, detail = catalog.picture(self,p,a,photo)
            return value, title+detail
        if op in MOVES:
            bins, detail = movement(row, op, a)
            owner, = self.db.execute("SELECT project FROM inventory_items WHERE id=?", (row["id"],)).fetchone()
            if (op=="out" and a["amount"]>row["available"]) or (op=="count" and sum(bins.values())<row["reserved"]):
                raise Problem("Bitte zuerst die betroffenen Reservierungen freigeben.")
            return (bins, self.d.policy.view(owner)["epoch"]), title + detail
        if op == "edit":
            fields(a, ("id", "rev", "name", "minimum", "code"))
            name, value = label(a["name"], 72), code(a["code"])
            minimum = integer(a["minimum"], 0, 1 if row["kind"] == "asset" else LIMIT)
            self.check_code(p, value, row["id"])
            if value != row["code"]:
                for dest, in self.db.execute("SELECT project FROM inventory_grants WHERE item=?", (row["id"],)):
                    self.check_code(dest, value, row["id"])
            return (name, value, minimum), title + f"ändern auf {name} · {value} · Minimum {minimum}"
        if op == "grant":
            fields(a, ("id", "rev", "project", "mode", "price"))
            dest, mode = memory.project(a["project"]), a["mode"]
            if dest == p or mode not in ("read", "book", "revoke"):
                raise ValueError()
            if mode != "revoke":
                self.ensure(dest, 1)
                self.check_code(dest, row["code"], row["id"])
            scope = {"read": "nur lesen", "book": "lesen und buchen", "revoke": "Zugriff entziehen"}[mode]
            effect = ("Offene Reservierungen und manuelle Einkaufswünsche des Ziels werden freigegeben."
                      if mode!="book" else "Zugriff auf Reservierung und Buchung.")
            term = ""
            if type(a.get("price",False)) is not bool:
                raise ValueError()
            if a.get("price"):
                term=row.get("publicTerm","")
                if not term or mode=="revoke" or self.level(p)<3 or self.d.policy.limit(p,"research")<3:
                    raise Problem("Öffentlichen Suchbegriff eintragen und Inventar, Gedächtnis und Recherche auf Stufe 3 prüfen.")
                effect += " Öffentlichen Suchbegriff für bestätigte Abfragen teilen · "+term
            return (dest, mode, term), title + f"Projekt {dest} · {scope} · inklusive Lagerorte und Gesamtbedarf, ohne Journal und private Artikeldaten. "+effect
        if op in ("archive", "restore"):
            fields(a, ("id", "rev"))
            if stock(row) or bool(row["archived"]) != (op == "restore"):
                raise Problem("Nur leere Artikel können archiviert werden.")
            return int(op == "archive"), title + ("archivieren und Freigaben entfernen" if op == "archive" else "wiederherstellen")
        raise ValueError()

    def request(self, p, s, data, *, photo=None):
        op, a = data["verb"], data.get("value", {})
        if op == "view" and not self.level(p):
            return dict(level=0)
        self.ensure(p, 1, s)
        if op == "view":
            return self.view(p)
        if op == "history":
            row = self.get(p, a["id"], True)
            if not row["own"]:
                raise ValueError()
            before = integer(a.get("before", row["rev"] + 1), 1)
            return dict(rows=[dict(r) for r in self.db.execute("""SELECT rev,stamp,detail,source,stock
                FROM inventory_events WHERE item=? AND rev<? ORDER BY rev DESC LIMIT 50""", (row["id"], before))])
        if op in ("readPicture","document"):
            docs = {v["id"]:v for v in catalog.documents(self,p)} if op=="document" else {}
            row = self.get(p,a["id"],docs=docs)
            if not row["own"]:
                raise ValueError()
            if op=="readPicture" and row["photo"] and catalog.vision_access(self,p):
                return dict(image=self.db.execute("SELECT photo FROM inventory_catalog WHERE item=?", (row["id"],)).fetchone()[0])
            if op=="document" and any(v["id"]==integer(a["document"],1) for v in row["documents"]):
                from ..speakers.dialog import safe
                lines = [safe(r[0],320) for r in self.db.execute(
                    "SELECT body FROM parts WHERE doc=? ORDER BY id LIMIT 4", (a["document"],))]
                return dict(excerpt=" ".join(lines) or "Kein freigegebener Auszug.")
            raise ValueError()
        if op=="removePicture":
            op,photo = "picture",""
        value = self.prepare(p, op, a, photo=photo)
        token = secrets.token_hex(20)
        payload = (op, json.loads(dump(a)), self.d.policy.view(p)["epoch"], value)
        s["deskPending"] = (p, token, time.monotonic() + 90, "inventory", payload, self.d.revision.get(p, 0))
        return dict(token=token, preview=p + " · Inventar\n" + value[1], sensitive=True, image=photo or "")

    def commit(self, p, s, payload, data):
        self.ensure(p, 2, s)
        authority.credentials(self.d.front, data.get("code", ""))
        op, a, epoch, proof = payload
        if epoch != self.d.policy.view(p)["epoch"]:
            raise Changed("Freigaben geändert. Bitte erneut prüfen.")
        return self.post(p, op, a, proof)

    def post(self, p, op, a, proof, *, voice=False):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            value, detail = self.prepare(p, op, a, voice=voice, photo=proof[0] if op=="picture" else None)
            if proof != (value, detail):
                raise Changed("Datenstand geändert. Bitte neu beginnen.")
            if op=="batch":
                model,ident=None,None
                workshop.post(self.db,p,value,voice)
            elif op in ("create", "import"):
                model, name, item_code, kind, unit, minimum, bins = value
                ident = self.db.execute("""INSERT INTO inventory_items(project,rev,code,name,kind,unit,minimum,bins)
                    VALUES(?,1,?,?,?,?,?,?)""", (p, item_code, name, kind, unit, minimum, dump(bins))).lastrowid
            elif op in ("link", "unlink"):
                model, ident = value, a.get("id")
            else:
                model, ident = None, a["id"]
                if op in MOVES or op in ("reserve","shop"):
                    planning.write(self.db,p,ident,op,a["amount"],a["rev"]+1)
                    if op in MOVES:
                        bins, _ = value
                        self.db.execute("UPDATE inventory_items SET bins=? WHERE id=?", (dump(bins), ident))
                elif op in ("catalog","picture"):
                    field = "data" if op=="catalog" else "photo"
                    self.db.execute(f"""INSERT INTO inventory_catalog(item,{field}) VALUES(?,?)
                        ON CONFLICT(item) DO UPDATE SET {field}=excluded.{field}""",(ident,value))
                    if op=="catalog":
                        self.db.execute("DELETE FROM inventory_public WHERE item=? AND term<>?",
                                        (ident,json.loads(value)["publicTerm"]))
                        detail = "Artikeldaten aktualisiert"
                elif op == "edit":
                    self.db.execute("UPDATE inventory_items SET name=?,code=?,minimum=? WHERE id=?", (*value, ident))
                elif op == "grant":
                    dest, mode, term = value
                    self.db.execute("DELETE FROM inventory_public WHERE item=? AND project=?", (ident,dest))
                    if term:
                        self.db.execute("INSERT INTO inventory_public VALUES(?,?,?)",(ident,dest,term))
                    self.db.execute("DELETE FROM inventory_grants WHERE item=? AND project=?", (ident, dest))
                    if mode != "book":
                        self.db.execute("DELETE FROM inventory_plans WHERE item=? AND project=?", (ident,dest))
                    if mode != "revoke":
                        self.db.execute("INSERT INTO inventory_grants VALUES(?,?,?)", (ident, dest, mode))
                else:
                    self.db.execute("UPDATE inventory_items SET archived=? WHERE id=?", (value, ident))
                    self.db.execute("DELETE FROM inventory_grants WHERE item=?", (ident,))
                    self.db.execute("DELETE FROM inventory_plans WHERE item=?", (ident,))
                    self.db.execute("DELETE FROM inventory_public WHERE item=?", (ident,))
                self.db.execute("UPDATE inventory_items SET rev=rev+1 WHERE id=?", (ident,))
            if model:
                node = model[1]
                self.db.execute("DELETE FROM inventory_links WHERE project=? AND node=?", (p, node))
                if ident:
                    self.db.execute("INSERT INTO inventory_links VALUES(?,?,?)", (p, node, ident))
            if op not in ("link", "unlink","batch"):
                current = self.get(p, ident, True)
                self.db.execute("INSERT INTO inventory_events VALUES(?,?,?,?,?,?)",
                                (ident, current["rev"], int(time.time()), "Sprache" if voice else "Oberfläche",
                                 detail, current["stock"]))
        self.d.revision[p] = self.d.revision.get(p, 0) + 1
        result = dict(id=ident, text="Inventar aktualisiert.")
        if op=="batch":
            result.update(positions=len(value[2]))
        elif op not in ("link", "unlink"):
            result.update(stock=current["stock"], unit=current["unit"], name=current["name"])
        return result
