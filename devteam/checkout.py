"""Read-only Git and bounded source snapshots for the development checkout."""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess

# Only reviewed, public test sources. Never accept a whole tools subtree.
TEST_FILES = {
    "tools/B1-Modellvergleich/" + name for name in (
        "LIESMICH.md", "QUALITAET.md", "b1-test.sh", "vergleich.py", "qualitaet.py",
        "test_vergleich.py", "test_optimierung.py", "test_qualitaet.py",
    )
} | {
    "tools/B1-Medientest/" + name for name in (
        "LIESMICH.md", "audio.py", "auswerten.py", "bilder.py", "cohere_2.json",
        "cohere_asr.py", "lauf.py", "messwerte.py", "sehen.py", "test_medien.py",
        "video.py", "vosk_de_015.json", "zweite_asr.py",
    )
}
ROOT_FILES = TEST_FILES | {
    "app/nodes/znp_bridge.h", "checks/znp_bridge.cpp", "gateway.yaml",
    "tools/build_discovery_catalog.py",
    "app/local_profiles.py", "app/static/terminal.webmanifest",
    "terminals/release.py", "terminals/provision.py", "terminals/desktop/debian.sh", "terminals/desktop/windows.ps1", "terminals/desktop/search.html",
    "terminals/desktop/room.py",
    "terminals/android/AndroidManifest.xml", "terminals/android/Terminal.java",
    "terminals/android/build.sh", "terminals/android/ring.xml", "terminals/android/trust.xml",
    "terminals/esp32/platformio.ini", "terminals/esp32/update.sh", "terminals/esp32/src/main.cpp",
    "terminals/esp32/src/panel.h", "terminals/esp32/src/audio.h", "terminals/esp32/src/transport.h",
    "AGENTS.md", "README.md", "b1", ".gitignore", ".dockerignore", ".github/workflows/test.yml",
    "compose.yaml", "stack.yaml", "remote.yaml", "audio.yaml", "audio-output.yaml", "devices.yaml",
    "terminals.yaml", "valetudo.yaml", "wled.yaml", "discovery.yaml", "cinema.yaml", "tuya.yaml",
    "devteam/Testfile", "app/nodes/vault.py", "app/reports.py",
}
CONFIG = {"cinema.example.json", "cameras.example.json", "voice.json", "voices.json", "embeddings.json", "models.json", "vision.json",
          "cohere.json", "cpu.json"}
SUFFIXES = {
    "app": {".py", ".js", ".css", ".html", ".svg"},
    "bootstrap": {".py"}, "tests": {".py"}, "checks": {".py", ".sh", ".yaml"},
    "devteam": {".py", ".md"}, "docs": {".md"}, "deploy": {".py", ".sh"},
}
PRIVATE = re.compile(r"(^|[./_-])(secret[s]?|private|keys?|tokens?|credentials?|passwords?|"
                     r"local|state|logs|backups|volumes|reports|vault)([./_-]|$)", re.I)


def source_path(name):
    if name in ROOT_FILES:
        return True
    if (len(name) > 200 or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*(/[a-zA-Z0-9_][a-zA-Z0-9_.-]*)+", name)
            or PRIVATE.search(name)):
        return False
    top, tail = name.split("/", 1)
    if top == "config":
        return tail in CONFIG
    if top == "deploy" and (tail in {"Dockerfile", "Browserfile", "Coherefile", "Nodefile", "ESPfile", "Terminalfile", "Cinemafile", "Tuyafile"}
                            or tail.startswith("licenses/LICENSE.")):
        return True
    return Path(tail).suffix in SUFFIXES.get(top, ())


def read_source(root, name, *, with_mode=False):
    """No link traversal, devices, FIFOs or oversized files in a build or test."""
    if not source_path(name):
        raise ValueError("Unzulässiger Quellpfad")
    return _regular_file(root, name, with_mode=with_mode)


def _regular_file(root, name, *, with_mode=False, metadata_only=False):
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        *parents, leaf = name.split("/")
        for part in parents:
            sub = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = sub
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        meta = os.stat(leaf, dir_fd=fd, follow_symlinks=False)
        if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1:
            raise ValueError("Nur einfach verlinkte reguläre Quelldateien")
        if metadata_only:
            return
        with os.fdopen(os.open(leaf, flags, dir_fd=fd), "rb") as file:
            st = os.fstat(file.fileno())
            if not os.path.samestat(meta, st) or st.st_nlink != 1:
                raise ValueError("Datei während der Prüfung gewechselt")
            data = file.read(2**21 + 1)
            if len(data) > 2**21 or b"\0" in data:
                raise ValueError("Nur Textdateien bis 2 MiB")
            return (data, st.st_mode & 0o111) if with_mode else data
    finally:
        os.close(fd)


@dataclass
class Snapshot:
    stamp: str
    files: dict[str, bytes]
    modes: dict[str, int]


class Checkout:
    def __init__(self, path):
        self.root = Path(path).resolve()
        production = Path("/srv/b1-home")
        if (self.root.is_relative_to(production) or (self.root / ".git").is_symlink()
                or not (self.root / ".git").is_dir()):
            raise ValueError("Separaten Entwicklungscheckout im Projektstamm verwenden")
        if self.git("rev-parse", "--show-toplevel") != str(self.root):
            raise ValueError("Falscher Git-Stamm")
        self.branch = self.git("branch", "--show-current")
        self.head = self.git("rev-parse", "HEAD")
        self.ref = self.git("for-each-ref", "--count=1", "--format=%(refname)", "refs/remotes/origin/main")
        if not self.ref:
            self.ref = self.git("for-each-ref", "--count=1", "--format=%(refname)", "refs/heads/main")
        self.ahead = self.behind = None
        if self.ref:
            self.ahead, self.behind = map(int, self.git("rev-list", "--left-right", "--count",
                                                       f"HEAD...{self.ref}").split())

    def git(self, *args):
        env = dict(PATH=os.defpath, LC_ALL="C", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
                   GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
        p = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", *args],
                           cwd=self.root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        if p.returncode:
            if "--check" in args:
                raise ValueError("Git meldet Leerraumfehler oder Konflikte. git diff --check prüfen.")
            raise ValueError("Git-Stand nicht lesbar")
        return p.stdout.decode().rstrip("\n")

    def require_branch(self):
        if not self.branch or self.branch in {"main", "master"}:
            raise ValueError("Einen eigenen Feature-Branch wählen")

    def require_base(self, base):
        if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", base):
            raise ValueError("Ungültige Basis")
        if self.head != base and self.git("merge-base", base, self.head) != base:
            raise ValueError("Der Branch stammt nicht mehr von der Auftragsbasis ab")

    def validate_paths(self, paths):
        for name in paths:
            try:
                read_source(self.root, name)
            except FileNotFoundError:
                pass  # A new source file may not exist yet.

    def changed(self, base="HEAD"):
        args = ("--name-only", "--no-ext-diff", "--no-textconv", "--no-renames", "-z")
        paths = (self.git("diff", *args, base, "--") + self.git("diff", "--cached", *args, base, "--")
                 + self.git("ls-files", "-z", "--others", "--exclude-standard"))
        return sorted(set(paths.split("\0")) - {""})

    def info(self):
        return dict(branch=self.branch, head=self.head, reference=self.ref, ahead=self.ahead,
                    behind=self.behind, stale=bool(self.behind), changed=self.changed())

    def snapshot(self, paths, base, *, lint=False, draft=False):
        self.require_branch()
        self.require_base(base)
        changes = self.changed(base)
        outside = sorted(set(changes) - set(paths))
        if outside:
            raise ValueError("Änderung außerhalb der Zuständigkeit: " + repr(outside[:10]))
        index = self.git("ls-files", "--stage", "-z")
        entries = [line.split("\t", 1) for line in index.split("\0") if line]
        if any(not entry.endswith(" 0") for entry, _ in entries):
            raise ValueError("Index enthält ungelöste Konflikte")
        if any(name.startswith("testergebnisse/") and not entry.startswith("100644 ")
               for entry, name in entries):
            raise ValueError("Nur reguläre Ergebnisdateien ohne Ausführungsrecht")
        names = {name for _, name in entries}
        if lint:
            flags = ("--name-only", "--no-renames", "-z")
            staged = set(self.git("diff", "--cached", *flags).split("\0")) - {""}
            other = self.git("diff", *flags) + self.git("ls-files", "-z", "--others", "--exclude-standard")
            if staged.intersection(other.split("\0")):
                raise ValueError("Index und Arbeitsbaum enthalten verschiedene Änderungen derselben Datei")
            for args in ((base,), ("--cached", base), ()):
                self.git("diff", "--check", "--no-ext-diff", "--no-textconv", *args, "--")
        files, modes = {}, {}
        digest = hashlib.sha256(f"{self.branch}\0{self.head}\0{index}".encode())
        size = 0
        for name in sorted(names | set(paths)):
            # Published data are not sources. Keep them out of tasks, prompts and test archives.
            # changed() above still rejects unrelated edits, including additions.
            if name.startswith("testergebnisse/") and name not in paths and name not in changes:
                _regular_file(self.root, name, metadata_only=True)
                continue
            if name in {".env.example", "CODEX.md"} and name not in paths:
                continue
            try:
                data, mode = read_source(self.root, name, with_mode=True)
            except FileNotFoundError:
                if name not in changes and not (draft and name not in names):
                    raise ValueError(f"Quelldatei fehlt: {name}")
                continue
            if lint and name not in names and any(line.endswith((b" ", b"\t")) for line in data.splitlines()):
                raise ValueError(f"Leerraum am Zeilenende in {name}")
            size += len(data)
            if size > 32 << 20:
                raise ValueError("Quellstand über 32 MiB")
            files[name] = data
            modes[name] = mode
            digest.update(name.encode() + b"\0" + bytes([mode]) + hashlib.sha256(data).digest())
        return Snapshot(digest.hexdigest(), files, modes)
