"""Local handover after review. Only transfer advances main, never starts a service."""
from contextlib import ExitStack, contextmanager
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

REV = re.compile("[0-9a-f]{40}")
IMAGE = re.compile("sha256:[0-9a-f]{64}")
DOCKER = ("docker", "--host", "unix:///var/run/docker.sock")
GIT = ("git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null")
BASELINE = {"web", "entry", "router", "fast"}
FLOOR = 1024**3


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(*args, output=None, timeout=60):
    job = subprocess.run(args, timeout=timeout, check=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE if output is None else output, stderr=subprocess.DEVNULL,
                         env={"HOME": "/nonexistent", "PATH": os.defpath, "LC_ALL": "C"})
    return job.stdout.decode().strip() if output is None else None


def source(expected, target):
    require(run(*GIT, "symbolic-ref", "-q", "HEAD") == "refs/heads/main"
            and run(*GIT, "rev-parse", "HEAD") == expected
            and not run(*GIT, "status", "--porcelain", "--untracked-files=normal")
            and all(line.startswith("H ") for line in run(*GIT, "ls-files", "-v").splitlines()),
            "Kein sauberer, unveränderter Live-Stand")
    require(run(*GIT, "rev-parse", "--verify", "refs/remotes/origin/main") == target
            and run(*GIT, "rev-parse", "--verify", target + "^{commit}") == target,
            "Geprüftes Ziel weicht vom lokal abgeglichenen Ursprung ab")
    run(*GIT, "merge-base", "--is-ancestor", expected, target)
    require(not run(*GIT, "ls-tree", "-r", "--name-only", target, "--", ".env", ".local"),
            "Ziel enthält geschützte Pfade")


def services(*, preview=False):
    ids = run(*DOCKER, "ps", "-aq", "--no-trunc", "--filter", "label=com.docker.compose.project=b1-home",
              "--filter", "label=com.docker.compose.project.working_dir=" + os.getcwd()).splitlines()
    require(ids and all(re.fullmatch("[a-f0-9]{64}", s) for s in ids), "Projekt nicht eindeutig")
    template = ('{{index .Config.Labels "com.docker.compose.service"}} {{.State.Status}} '
                '{{with index .State "Health"}}{{.Status}}{{else}}-{{end}} {{.Image}}')
    rows = run(*DOCKER, "inspect", "--type=container", "--format", template, *ids).splitlines()
    result = {}
    seen = set()
    for line in rows:
        svc, state, health, image = line.split()
        require(svc not in seen and re.fullmatch("[a-z0-9-]+", svc) and IMAGE.fullmatch(image),
                "Dienst nicht eindeutig")
        seen.add(svc)
        if state == "exited":
            continue
        # A station without a health check is stopped before prepare.
        if preview and (svc, state, health) == ("listener", "running", "-"):
            continue
        require(state == "running" and health == "healthy", "Dienst nicht bereit")
        result[svc] = image
    require(len(ids) == len(rows) and BASELINE <= result.keys(), "Grunddienste nicht vollständig")
    return result


def metadata(root, *, fixed=False):
    # No key values or personal data in the handover record.
    names = [".env", ".local/vault/master", ".local/keys", ".local/workspace",
             ".local/connections.json", ".local/cameras.json", ".local/camera-targets.json"]
    names.extend(".local/" + n + ".enabled" for n in ("github", "connect", "cameras", "remote"))
    keys = root / ".local/keys"
    require(keys.resolve() == keys and keys.is_dir(), "Schlüsselverzeichnis prüfen")
    names.extend(".local/keys/" + p.name for p in keys.iterdir())
    if fixed:
        names = [name for name in names if name.endswith(".enabled") or name in {
            ".local/vault/master", ".local/keys", ".local/workspace"}]
    digest = hashlib.sha256()
    for name in sorted(names):
        p = root / name
        require(p.resolve() == p, "Link im Konfigurationspfad")
        if not p.exists():
            require(name not in {".env", ".local/vault/master", ".local/keys", ".local/workspace"},
                    "Konfiguration unvollständig")
            continue
        st = p.lstat()
        if name in {".local/keys", ".local/workspace"}:
            require(stat.S_ISDIR(st.st_mode), "Verzeichnis erforderlich")
            values = (st.st_dev, st.st_ino, st.st_mode, st.st_uid)
        else:
            require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, "Reguläre Datei erforderlich")
            values = (st.st_dev, st.st_ino, st.st_mode, st.st_uid, st.st_mtime_ns, st.st_size)
        digest.update(repr((name, values)).encode())
    return digest.hexdigest()


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def image_plan(active):
    # Keep all previous application images, including shared images only once.
    names = {"web", "voice", "studio", "cameras", "entry", "cam-link", "encoder", "router",
             "research", "skill-lab", "forge", "connect", "listener"}
    images = sorted({image for service, image in active.items() if service in names})
    sizes = run(*DOCKER, "image", "inspect", "--format", "{{.Size}}", *images).splitlines()
    require(len(sizes) == len(images) and all(int(n) > 0 for n in sizes), "Vorige Images fehlen")
    return images, sum(map(int, sizes))


def minimum_space(size):
    # prepare requires strictly more than twice the reported size plus the reserve.
    return 2 * size + FLOOR + 1


def export_metadata(folder, device):
    """Only stat known names relative to the open directory. Never read a marker or tar."""
    fd = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parent = os.fstat(fd)
        require(parent.st_dev == device and parent.st_uid == os.getuid()
                and not parent.st_mode & 0o077, "Kein privater Vorgangsordner")

        def metadata_of(name):
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                return None
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_dev == device
                    and info.st_uid == os.getuid() and not info.st_mode & 0o077, "Unsicherer Vorgang")
            return info

        markers = [metadata_of(n) for n in ("before.json", "ready.json", "restored.json", "after.json")]
        return all(m and m.st_size for m in markers), metadata_of("images.tar")
    finally:
        os.close(fd)


def list_exports(backups):
    size = allocated = present = unclear = pending = 0
    device = backups.stat().st_dev
    for folder in sorted(backups.iterdir()):
        if folder.name.startswith(".prepare-"):
            require(stat.S_ISDIR(folder.lstat().st_mode), "Ungültige Vorbereitung")
            pending += 1
            continue
        if not folder.name.startswith("transition-"):
            continue
        match = re.fullmatch(r"transition-([a-f0-9]{40})-([a-f0-9]{40})", folder.name)
        require(match, "Vorgangsname unklar")
        complete, image = export_metadata(folder, device)
        state = "Abschlussmarker vollständig" if complete else "Abschluss unklar"
        unclear += not complete
        status = "Export fehlt"
        if image is not None:
            blocks = image.st_blocks * 512
            size += image.st_size
            allocated += blocks
            present += 1
            status = ("Export vorhanden" if image.st_size else "Export leer")
            status += f" · {image.st_size} Byte Dateigröße · {blocks} Byte belegt"
        print(match[1][:12], "→", match[2][:12], "·", state, "·", status)
    print("Image-Exporte in Vorgangsordnern:", present, "·", size, "Byte Dateigröße ·",
          allocated, "Byte belegt")
    print("Unklare Abschlüsse:", unclear, "· Separate Arbeitsordner der Vorbereitung:", pending)
    print("Nur Dateimetadaten. Integrität und Verwendbarkeit des Rückwegs gesondert prüfen.")


def preview_space(folder):
    free = shutil.disk_usage(folder).free
    print("Platz für Image-Exporte:", free, "Byte frei")
    try:
        images, size = image_plan(services(preview=True))
    except (OSError, ValueError, subprocess.SubprocessError):
        print("Vorschau nicht verfügbar. Lokale Dienste und Images prüfen.")
        return
    minimum = minimum_space(size)
    print("Nächster Image-Export · Anzahl Images:", len(images), "·", size, "Byte laut Docker,",
          "mindestens", minimum, "Byte freier Platz erforderlich.")
    if free < minimum:
        print("Warnung · Fehlender Platz für den Export:", minimum - free, "Byte")
    else:
        print("Über der Mindestanforderung:", free - minimum, "Byte")


def save_images(folder, active):
    images, size = image_plan(active)
    require(shutil.disk_usage(folder).free >= minimum_space(size), "Zu wenig Platz für den Rückweg")
    output = folder / "images.tar"
    with output.open("xb") as stream:
        run(*DOCKER, "image", "save", *images, output=stream, timeout=1800)
        stream.flush()
        os.fsync(stream.fileno())
    require(output.stat().st_size > 0 and shutil.disk_usage(folder).free > FLOOR,
            "Image-Sicherung unvollständig")
    return checksum(output)


def seal(path, report):
    with path.open("x") as stream:
        json.dump(report, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())


def protect(root, folder, base, target):
    active = services()
    signature = metadata(root)
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".prepare-") as work:
        stage = Path(work) / "previous"
        stage.mkdir(mode=0o700)
        digest = save_images(stage, active)
        source(base, target)
        require(services() == active and metadata(root) == signature, "Ausgangslage geändert")
        seal(stage / "before.json", dict(base=base, target=target, services=active,
                                        memory=(root / ".local/state/memory.sqlite").is_file(),
                                        metadata=signature, images=digest))
        require(not os.path.lexists(folder), "Neue Vorgangs-ID erforderlich")
        stage.rename(folder)


def checkpoint(action, value):
    script = Path(__file__).resolve().with_name("checkpoint.sh")
    return run("/bin/sh", str(script), action, value, timeout=7200)


def cold(root, folder, report):
    base, target = report["base"], report["target"]
    require(not os.path.lexists(folder / "ready.json"), "Sicherung bereits vorhanden")
    require(checksum(folder / "images.tar") == report["images"], "Image-Sicherung verändert")
    result = checkpoint("update-backup", target).split()
    require(len(result) == 3 and result[:2] == ["Geprüfte", "Updatesicherung"]
            and re.fullmatch("u[0-9]{19}", result[2]), "Keine eindeutige Sicherungs-ID")
    ident = result[2]
    verified = checkpoint("update-compare", ident).split()
    require(len(verified) == 6 and verified[:4] == ["Geprüft", ident, base, target]
            and verified[4].isdigit() and verified[5] in {"mit-Gedächtnis", "ohne-Gedächtnis"},
            "Sicherung gehört zu einem anderen Stand")
    require(report["memory"] == (verified[5] == "mit-Gedächtnis"),
            "Gedächtnisbestand stimmt nicht mit dem Ausgangszustand überein")
    source(base, target)
    require(metadata(root) == report["metadata"], "Konfiguration geändert")
    seal(folder / "ready.json", dict(archive=ident, base=base, target=target, memory=verified[5]))
    print("Sicherung und Vergleich erfolgreich", ident, verified[5])
    return verified


def stopped():
    states = run(*DOCKER, "ps", "-a", "--filter", "label=com.docker.compose.project=b1-home",
                 "--format", "{{.State}}").splitlines()
    require(all(s in ("exited", "created") for s in states), "Dienste sind nicht angehalten")
    require(not os.path.lexists(Path(__file__).resolve().parent.parent / "PAUSE"), "Betrieb pausiert")


def settings(root):
    local = root / ".local"
    state = local / "state"
    keys = local / "keys"
    for folder in (local, state, keys):
        require(folder.resolve() == folder and folder.is_dir() and folder.stat().st_uid == os.getuid()
                and not folder.stat().st_mode & 0o077, "Kein privater Datenordner")
    paths = [root / ".env", *keys.iterdir()]
    paths.extend(local / name for name in ("connections.json", "cameras.json", "camera-targets.json"))
    for name in ("notes.sqlite", "memory.sqlite", "speakers.sqlite"):
        require(not any(state.glob(name + "-*")), "Datenbank belegt")
        paths.append(state / name)
    return {path for path in paths if os.path.lexists(path)}


def private_file(path):
    info = path.lstat()
    require(path.resolve() == path and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and info.st_uid == os.getuid() and not info.st_mode & 0o077, "Unsicheres Einstellungsziel")
    return info


def pin(root, stack):
    # File descriptors survive a rename or unlink. No exported credentials, no old recovery ID.
    saved = {}
    for path in settings(root):
        info = private_file(path)
        handle = stack.enter_context(os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"))
        require(os.path.samestat(info, os.fstat(handle.fileno())), "Datei gewechselt")
        if path == root / ".env":
            require(0 < info.st_size <= 2**21, "Einstellungsdatei prüfen")
            handle = stack.enter_context(io.BytesIO(handle.read(2**21 + 1)))
        digest = hashlib.file_digest(handle, "sha256").digest()
        saved[path] = (handle, digest, stat.S_IMODE(info.st_mode))
    require({root / ".env", root / ".local/keys/login", root / ".local/state/notes.sqlite",
             root / ".local/state/speakers.sqlite"} <= saved.keys(), "Einstellungen unvollständig")
    return saved


def reapply(root, saved):
    # Only repair files lost in this same stopped transaction or a reset to the
    # exact shipped .env.example. Never overwrite a rotation or a newer policy.
    present = settings(root)
    require(present <= saved.keys(), "Neue Einstellungen während der Übernahme")
    repairs = {}
    for path, (handle, digest, mode) in saved.items():
        if path not in present:
            repairs[path] = None
            continue
        info = private_file(path)
        actual = checksum(path)
        if actual == digest.hex():
            require(stat.S_IMODE(info.st_mode) == mode, "Dateirechte verändert")
            continue
        template = root / ".env.example"
        require(path == root / ".env" and template.resolve() == template and template.is_file()
                and actual == checksum(template), "Parallele Änderung oder Widerruf")
        repairs[path] = info
    with ExitStack() as stack:
        pending = []
        for path, previous in repairs.items():
            handle, digest, mode = saved[path]
            stage = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=path.parent, prefix=".restore-")))
            temp = stage / "file"
            handle.seek(0)
            with temp.open("xb") as out:
                shutil.copyfileobj(handle, out)
                os.fchmod(out.fileno(), mode)
                out.flush()
                os.fsync(out.fileno())
            require(checksum(temp) == digest.hex(), "Sicherungsquelle verändert")
            pending.append((path, previous, temp))
        for path, previous, temp in pending:
            if previous is None:
                os.link(temp, path, follow_symlinks=False)
                temp.unlink()
            else:
                require(os.path.samestat(previous, private_file(path))
                        and checksum(path) == checksum(root / ".env.example"), "Datei im Wechsel")
                os.replace(temp, path)
            fd = os.open(path.parent, os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    require(settings(root) == saved.keys(), "Einstellungsbestand geändert")
    for path, (_, digest, mode) in saved.items():
        require(stat.S_IMODE(private_file(path).st_mode) == mode and checksum(path) == digest.hex(),
                "Einstellungen nicht vollständig übernommen")
    return len(repairs)


def transfer(root, folder, report):
    base, target = report["base"], report["target"]
    stopped()
    require(not run(*GIT, "ls-tree", "-r", "--name-only", base, "--", ".env", ".local"),
            "Geschützte Daten in Git")
    fixed = metadata(root, fixed=True)
    with ExitStack() as stack:
        saved = pin(root, stack)
        verified = cold(root, folder, report)
        stopped()
        require(metadata(root, fixed=True) == fixed, "Schlüssel oder Freigabe geändert")
        # Local objects only. No network fetch, merge commit or arbitrary branch selection.
        run(*GIT, "-c", "protocol.allow=never", "-c", "protocol.file.allow=always",
            "pull", "--ff-only", "--no-rebase", "--no-tags", "--no-recurse-submodules", ".", target)
        source(target, target)
        stopped()
        require(metadata(root, fixed=True) == fixed, "Schlüssel oder Freigabe geändert")
        count = reapply(root, saved)
        require(checkpoint("update-compare", verified[1]).split() == verified,
                "Daten nach dem Versionswechsel abweichend")
    source(target, target)
    require(metadata(root, fixed=True) == fixed, "Freigabe im Wechsel")
    seal(folder / "restored.json", dict(archive=verified[1], base=base, target=target,
                                       metadata=metadata(root), repaired=count))
    print("Einstellungen vollständig übernommen. Wiederhergestellte Dateien", count)


def finish(root, folder, report):
    ready = json.loads((folder / "ready.json").read_bytes())
    require(ready["base"] == report["base"] and ready["target"] == report["target"]
            and re.fullmatch("u[0-9]{19}", ready["archive"]), "Übergabe unvollständig")
    restored = json.loads((folder / "restored.json").read_bytes())
    require(all(ready[key] == restored[key] for key in ("base", "target", "archive"))
            and metadata(root) == restored["metadata"], "Konfiguration nach Update abweichend")
    reported = checkpoint("update-config", ready["archive"]).split()
    require(reported == ["Konfiguration", ready["archive"], report["base"], report["target"]],
            "Konfiguration nicht eindeutig bestätigt")
    current = services()
    require(current.keys() == report["services"].keys(), "Dienstwahl nach Update abweichend")
    seal(folder / "after.json", dict(services=current, target=report["target"]))
    print("Dienstwahl und Konfiguration unverändert. HTTP und Programmstand separat prüfen.")


@contextmanager
def locked(root):
    path = root / ".local/backups"
    require(path.resolve() == path, "Ungültiger Sicherungspfad")
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        require(info.st_uid == os.getuid() and not info.st_mode & 0o077, "Private Sicherungsablage erforderlich")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield path
    finally:
        os.close(fd)


def main(args):
    root = Path.cwd()
    if args == ["inventory"]:
        with locked(root) as backups:
            list_exports(backups)
            preview_space(backups)
        return
    require(len(args) == 3 and args[0] in {"prepare", "transfer", "finish"}
            and all(REV.fullmatch(x) for x in args[1:]) and args[1] != args[2], "Aufruf prüfen")
    action, base, target = args
    require(root == Path(run(*GIT, "rev-parse", "--show-toplevel")), "Im Installationsordner starten")
    require(not os.path.lexists(Path(__file__).resolve().parent.parent / "PAUSE"), "Betrieb pausiert")
    with locked(root) as backups:
        source(target if action == "finish" else base, target)
        folder = backups / ("transition-" + base + "-" + target)
        if action == "prepare":
            require(not os.path.lexists(folder), "Vorgang existiert bereits")
            protect(root, folder, base, target)
            print("Vorherige Anwendungsimages und Dienstliste gesichert")
            return
        require(folder.resolve() == folder and folder.is_dir() and not folder.stat().st_mode & 0o077,
                "Privater Rückweg fehlt")
        report = json.loads((folder / "before.json").read_bytes())
        require(report["base"] == base and report["target"] == target, "Anderer Vorgang")
        if action == "transfer":
            transfer(root, folder, report)
        else:
            finish(root, folder, report)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main(sys.argv[1:])
    except Exception:
        if sys.argv[1:] == ["inventory"]:
            sys.exit("Image-Übersicht gesperrt. Ablage, Rechte und laufende Vorgänge prüfen.")
        sys.exit("Übernahme gesperrt. Stand, Sicherung, bisherigen Betrieb und Rückweg prüfen.")
