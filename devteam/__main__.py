"""python3 -B -m devteam --help"""
import argparse
import http.client
import json
from pathlib import Path
import subprocess
import sys

from . import benchmark, board, hub, measurement, models, p40, p40_access, verify
from .checkout import Checkout
from .resources import P40Capacity
from .store import transaction


class MemoryReading(argparse.Action):
    """Do not silently replace an earlier, possibly lower reading on the command line."""
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            raise argparse.ArgumentError(self, "Speicherwert nur einmal angeben")
        setattr(namespace, self.dest, values)


def parser():
    cli = argparse.ArgumentParser(description="B1-Home · lokale Entwicklungsaufträge und isolierte Tests")
    cmds = cli.add_subparsers(dest="action", required=True)
    view = cmds.add_parser("status", help="Git-Stand und gespeicherte Aufträge lesen")
    view.add_argument("id", nargs="?")
    inventory = cmds.add_parser("inventory", help="Modelle und Ressourcen anzeigen, standardmäßig offline")
    inventory.add_argument("--gpu", action="store_true", help="Freien VRAM und Auslastung über nvidia-smi lesen")
    inventory.add_argument("--confirmed-local", action="store_true",
                           help="Rein lokale Entwicklungsinstanz bestätigt, Modelllisten auf 127.0.0.1:11436 lesen")
    hub = cmds.add_parser("hub", help="B1 AI Hub · Fallkatalog, Status und einzelne lokale Prüfungen")
    actions = hub.add_subparsers(dest="operation", required=True)
    actions.add_parser("cases", help="Synthetische Aufgaben offline anzeigen")
    actions.add_parser("compare", help="Messungen eines Auftrags offline vergleichen").add_argument("id")
    actions.add_parser("p40-off", help="P40-Hilfe lokal widerrufen und gespeicherten Zugang entfernen")
    actions.add_parser("p40-status", help="Lokale P40-Freigabe ohne Netz prüfen")
    for action, description in (("p40-on", "Automatische Hinweise bei tests und review aktivieren"),
                                ("advise-p40", "Einmaliger Hinweis zu geprüftem stdin auf der privaten P40")):
        cmd = actions.add_parser(action, help=description, allow_abbrev=False)
        cmd.add_argument("--confirmed-p40", action="store_true", required=True,
                         help="Rein private, feste P40-Route über den lokalen Hub geprüft")
        cmd.add_argument("--allow-load", action="store_true", required=True,
                         help="Hub darf Nano auf freier P40 vorbereiten oder ein ungenutztes Modell wechseln")
        if action == "p40-on":
            cmd.add_argument("--save-access", action="store_true", required=True,
                             help="Entwicklungszugang für diesen Klon privat außerhalb von Git speichern")
        else:
            cmd.add_argument("id")
            cmd.add_argument("ticket")
            cmd.add_argument("--checked", action="store_true", required=True,
                             help="Bereinigtes Beispiel selbst geprüft")
    for action, help_text in (("status", "Lokale Modellrouten abfragen, ohne Inferenz"),
                              ("bench", "Eine Version mit den synthetischen Fällen messen"),
                              ("advise", "Einen Hinweis zu bereinigtem stdin anfordern")):
        cmd = actions.add_parser(action, help=help_text, allow_abbrev=False)
        cmd.add_argument("--confirmed-local", action="store_true", required=True,
                         help="Lokaler B1-Hub mit eigenem Entwicklungszugang bestätigt" if action == "status"
                         else "Eigener Entwicklungszugang und ausschließlich lokale, stabile B1-Routen geprüft")
        if action != "status":
            cmd.add_argument("id")
            cmd.add_argument("ticket")
            cmd.add_argument("--ready", action="append", required=True, metavar="ALIAS=ID@VERSION",
                             help="Exakt diese Version ist bereits auf B1 geladen und frei")
        if action == "advise":
            cmd.add_argument("--checked", action="store_true", required=True,
                             help="Eingabe selbst auf sensible Daten geprüft")
    measure = actions.add_parser("measure", allow_abbrev=False,
                                 help="Feste Fälle nach eigener Zuteilung durch den B1-Hub messen")
    measure.add_argument("id")
    measure.add_argument("ticket", help="Offenes Testticket dieses Auftrags")
    measure.add_argument("target", choices=("b1", "p40", "both"),
                         help="Qwen4 auf B1, Nano auf P40 oder nacheinander P40 und B1")
    measure.add_argument("--confirmed-local", action="store_true", required=True,
                         help="Lokaler B1-Hub und stabile Zuordnung der gewählten Modelle geprüft")
    measure.add_argument("--confirmed-p40", action="store_true",
                         help="Bei p40 und both zusätzlich die rein private P40-Route bestätigen")
    measure.add_argument("--allow-load", action="store_true", required=True,
                         help="Der Hub darf das Modell vorbereiten und ungenutzte Modelle wechseln")
    p40 = actions.add_parser("bench-p40", allow_abbrev=False,
                             help="Nur die festen synthetischen Fälle über den B1-Hub auf P40 messen")
    p40.add_argument("id")
    p40.add_argument("ticket", help="Offenes Testticket dieses Auftrags")
    p40.add_argument("--confirmed-p40", action="store_true", required=True,
                     help="Stabile private Route B1 zu P40 ohne Weiterleitung und beide Rechner frei")
    p40.add_argument("--ready", action="append", required=True, metavar="ALIAS=ID@VERSION",
                     help="Genau diese Nano-Version ist auf P40 bereits geladen und frei")
    p40.add_argument("--free-ram-mib", type=int, action=MemoryReading, required=True,
                     help="Aktuell auf P40 freier RAM in MiB")
    p40.add_argument("--free-vram-mib", type=int, action=MemoryReading, required=True,
                     help="Aktuell auf P40 freier VRAM in MiB")
    probe = actions.add_parser("probe-p40", allow_abbrev=False,
                               help="Einmaliger synthetischer Startversuch für Nano über den P40-Scheduler")
    probe.add_argument("id")
    probe.add_argument("ticket", help="Offenes Testticket dieses Auftrags")
    probe.add_argument("--confirmed-p40", action="store_true", required=True,
                       help="Stabile private Route B1 zu P40 ohne Weiterleitung bestätigt")
    probe.add_argument("--allow-load", action="store_true", required=True,
                       help="Hub darf Nano laden oder ein ungenutztes Modell auf P40 wechseln")
    plan = cmds.add_parser("plan", help="Dateien auf Rollen verteilen")
    plan.add_argument("title")
    plan.add_argument("paths", nargs="+")
    plan.add_argument("--level", type=int, default=2)
    for action, help_text in (("claim", "Nächste freie Rolle übernehmen"), ("release", "Zuweisung lösen"),
                              ("done", "Ergebnis übergeben"), ("approve", "Review bestätigen"),
                              ("revise", "Korrektur anfordern"), ("advise", "Lokalen Hinweis zu stdin anfordern")):
        cmd = cmds.add_parser(action, help=help_text, allow_abbrev=False)
        cmd.add_argument("id")
        cmd.add_argument("agent" if action == "claim" else "ticket")
        if action == "claim":
            cmd.add_argument("--role", choices=board.ROLES)
            mode = cmd.add_mutually_exclusive_group()
            mode.add_argument("--no-p40", action="store_true", help="Nur offline zuweisen")
            mode.add_argument("--checked-p40", action="store_true",
                              help="Geprüften stdin-Ausschnitt statt eines festen Beispiels verwenden")
        elif action == "advise":
            cmd.add_argument("--confirmed-local", action="store_true", required=True,
                             help="Lokale CPU-Inferenz und freie Instanz explizit bestätigt")
            cmd.add_argument("--checked", action="store_true", required=True,
                             help="Eingabe selbst auf sensible Daten geprüft")
        elif action != "release":
            cmd.add_argument("summary")
    cmds.add_parser("cancel", help="Auftrag dauerhaft widerrufen").add_argument("id")
    reopen = cmds.add_parser("reopen", help="Nach einer Prüfung eine Rolle zur Korrektur neu öffnen")
    reopen.add_argument("id")
    reopen.add_argument("role", choices=("code", "ui", "tests", "docs"))
    reopen.add_argument("summary")
    forget = cmds.add_parser("forget", help="Metadaten eines beendeten Auftrags aus der Ablage löschen")
    forget.add_argument("id")
    forget.add_argument("--confirm", action="store_true", required=True)
    build = cmds.add_parser("prepare", help="Nur nach Prüfung separate Testimages bauen")
    build.add_argument("suites", nargs="+", choices=verify.RECIPES)
    build.add_argument("--build", action="store_true", required=True, help="Build mit Paketbezug freigegeben")
    check = cmds.add_parser("check", help="Tests für die Übergaben ausführen und Ergebnis binden")
    check.add_argument("id")
    check.add_argument("--browser", action="store_true", help="Browser zusätzlich zur automatischen Auswahl")
    check.add_argument("--wait", type=int, default=0, metavar="SEKUNDEN",
                       help="Je Suite bis zu 3600 Sekunden vor dem Start auf freie Ressourcen warten")
    test = cmds.add_parser("test", help="Testläufe ohne Auftragsfreigabe, inklusive neuer Quellpfade")
    test.add_argument("suites", nargs="+", choices=verify.RECIPES)
    test.add_argument("--worktree", action="store_true", required=True, help="Arbeitsbaum und neue Dateien geprüft")
    for cmd in (test, check):
        cmd.add_argument("--compact", action="store_true",
                         help="Eine CPU und fest begrenzter RAM je Suite bei unveränderter Systemreserve")
    return cli


def dispatch(args):
    action = args.action
    # A slow checkout or a suspended laptop must not extend an operator's P40 confirmation.
    if action == "hub" and args.operation == "bench-p40":
        readings = P40Capacity(args.free_ram_mib, args.free_vram_mib)
    repo = Checkout(Path.cwd())
    if repo.behind:
        print(f"Veralteter Stand, {repo.behind} Commit(s) hinter {repo.ref}. Kein automatischer Abgleich.",
              file=sys.stderr)
    if action == "inventory":
        return models.inventory(repo, args.confirmed_local, args.gpu)
    if action == "hub":
        if args.operation == "cases":
            return benchmark.describe()
        if args.operation == "compare":
            with transaction(repo.root) as db:
                return models.compare(board.get(db, args.id), repo)
        if args.operation == "status":
            return models.hub_status(repo)
        if args.operation == "p40-on":
            return p40_access.enable(repo, confirmed=args.confirmed_p40, allow_load=args.allow_load,
                                     save_access=args.save_access)
        if args.operation == "p40-off":
            return p40_access.disable(repo)
        if args.operation == "p40-status":
            return p40_access.status(repo.root)
        if args.operation == "advise-p40":
            return p40.advise(repo, args.id, args.ticket, p40_input(), once=True)
        if args.operation == "measure":
            return measurement.run(repo, args.id, args.ticket, args.target, confirmed=args.confirmed_local,
                                   p40=args.confirmed_p40, allow_load=args.allow_load)
        if args.operation == "bench":
            return models.hub_run(repo, args.id, args.ticket, args.ready)
        if args.operation == "bench-p40":
            return models.hub_run(repo, args.id, args.ticket, args.ready, p40=readings)
        if args.operation == "probe-p40":
            return models.probe_p40(repo, args.id, args.ticket, confirmed=args.confirmed_p40,
                                    allow_load=args.allow_load)
        if sys.stdin.isatty():
            raise ValueError("Bereinigten Text über stdin übergeben")
        return models.hub_run(repo, args.id, args.ticket, args.ready, sys.stdin.buffer.read(8193))
    if action == "status":
        with transaction(repo.root) as db:
            if args.id:
                jobs = [board.status(board.get(db, args.id), repo)]
            else:
                jobs = [{k: v for k, v in board.status(j, repo).items()
                         if k in {"id", "branch", "title", "state", "ready", "round", "reason"}}
                        for j in db["jobs"].values()]
            return dict(git=repo.info(), jobs=jobs, images={k: v["tag"] for k, v in db["images"].items()})
    if action == "prepare":
        return verify.prepare(repo, args.suites)
    if action == "test":
        return verify.standalone(repo, args.suites, args.compact)
    if action == "check":
        return verify.verify(repo, args.id, args.browser, args.compact, args.wait)
    if action == "advise":
        if sys.stdin.isatty():
            raise ValueError("Bereinigten Text über stdin übergeben")
        return models.advise(repo, args.id, args.ticket, sys.stdin.buffer.read(8193))
    if action == "claim":
        if args.checked_p40 and args.role not in p40.INSTRUCTIONS:
            raise ValueError("Für geprüfte Eingaben --role tests oder --role review wählen")
        raw = p40_input() if args.checked_p40 else None
        with transaction(repo.root, write=True) as db:
            job = board.get(db, args.id)
            assignment = board.claim(job, repo, args.agent, args.role)
            assignment["hub_suggestion_only"] = models.handoff(job, repo, assignment["role"])
        # Commit the ticket before any network operation. Cancellation must remain possible.
        if not args.no_p40 and assignment["role"] in p40.INSTRUCTIONS:
            assignment["p40"] = p40.advise(repo, args.id, assignment["ticket"], raw)
        return assignment
    with transaction(repo.root, write=True) as db:
        if action == "plan":
            job = board.create(db, repo, args.title, args.paths, args.level)
        else:
            job = board.get(db, args.id)
            if action == "cancel":
                board.cancel(job, repo)
            elif action == "forget":
                board.limit(2)
                if job["branch"] != repo.branch or job["state"] == "active":
                    raise ValueError("Nur beendete Aufträge des aktuellen Branches löschen")
                del db["jobs"][args.id]
                return dict(removed=args.id)
            elif action == "reopen":
                board.reopen(job, repo, args.role, args.summary)
            else:
                board.complete(job, repo, args.ticket, action, getattr(args, "summary", ""))
        return board.status(job, repo)


def p40_input():
    if sys.stdin.isatty():
        raise ValueError("Geprüftes Beispiel über stdin erforderlich")
    raw = sys.stdin.buffer.read(8193)
    p40.screened(raw)
    return raw


def main():
    args = parser().parse_args()
    try:
        print(json.dumps(dispatch(args), ensure_ascii=False, indent=2))
    except KeyboardInterrupt:
        print("devteam: Abgebrochen. Auftragsstatus und Belegung vor weiteren Schritten prüfen.", file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException,
            subprocess.SubprocessError) as exc:
        # Never log a helper's arguments, stdin or response on errors.
        message = str(exc) if type(exc) in (ValueError, hub.HubStatusError) else type(exc).__name__
        if isinstance(exc, subprocess.CalledProcessError):
            message = f"Test oder Build fehlgeschlagen (Exitcode {exc.returncode})"
        print(f"devteam: {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
