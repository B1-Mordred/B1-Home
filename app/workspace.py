"""The only host workspace. Walk using directory descriptors; never follow links."""
import contextlib
import hashlib
import os
from pathlib import PurePosixPath
import re
import secrets
import stat

from .memory import project

LIMIT = 8 * 1024 * 1024
TEXT_LIMIT = 128000


class EditorError(ValueError):
    """A fixed explanation safe to show in the local editor."""


TEXT = {".txt", ".md", ".csv", ".json", ".rst", ".log", ".py", ".js", ".css",
        ".php", ".c", ".cpp", ".h", ".ini", ".yaml", ".yml", ".html", ".htm", ".patch"}
OUTPUT = {".txt", ".md", ".csv", ".json", ".patch"}
ARTIFACTS = {".pptx",".fcstd",".step",".stl",".scad",".bundle"}
READABLE = TEXT | ARTIFACTS | {".pdf", ".docx", ".xlsx", ".stp"}
PART = re.compile(r"[\wÄÖÜäöüß][\w .()+-]{0,119}")
HIDDEN = re.compile(r"(?i)(?:^|[_. -])(secrets?|credentials?|private[-_ ]?key|passwd|passwords?|"
                    r"tokens?|id_rsa|cookies?|auth|anmeldecode)(?:[_. -]|$)")
DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def text_format(raw):
    """Count the hidden bytes a textarea discards when displaying UTF-8."""
    pairs = raw.count(b"\r\n")
    return dict(bom=raw.startswith(b"\xef\xbb\xbf"), crlf=pairs,
                breaks=raw.count(b"\n")+raw.count(b"\r")-pairs)


def editor_text(raw, body):
    """Preserve the loaded source's BOM and individual line endings."""
    endings = re.findall(r"\r\n?|\n", raw.decode("utf-8-sig"))
    normalized = body.replace("\r\n","\n").replace("\r","\n")
    if len(set(endings)) <= 1:
        text = normalized.replace("\n", endings[0]) if endings else normalized
    elif normalized.count("\n") == len(endings):
        iterator = iter(endings)
        text = re.sub("\n", lambda _: next(iterator), normalized)
    else:
        raise EditorError("Gemischte Zeilenenden und geänderte Zeilenzahl. Bitte eine Kopie unter neuem Namen speichern.")
    if raw.startswith(b"\xef\xbb\xbf"):
        text = "\ufeff"+text
    if len(text.encode()) > TEXT_LIMIT:
        raise EditorError("Mit Zeilenenden und UTF-8-Kennung mehr als 128.000 Bytes. Bitte kürzen.")
    return text


def check(path, writing=False):
    if (not isinstance(path, str) or len(path) > 400 or len(path.split("/")) > 7
            or any(not PART.fullmatch(x) or HIDDEN.search(x) or x.endswith((".", " "))
                   for x in path.split("/"))):
        raise ValueError("Unzulässiger Projektpfad")
    suffix = PurePosixPath(path).suffix.lower()
    if suffix not in (OUTPUT if writing else READABLE):
        raise ValueError("Dateityp gesperrt")
    return suffix


def source_bytes(fd, name, *, count=LIMIT+1):
    f = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    with os.fdopen(f, "rb") as stream:
        info = os.fstat(f)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > LIMIT:
            raise ValueError("Keine zulässige Datei")
        blob = stream.read(count)
        if len(blob)>LIMIT:
            raise ValueError()
        return blob


class Workspace:
    def __init__(self, path="/work"):
        self.root = path

    @contextlib.contextmanager
    def directory(self, scope, parts=(), create=False):
        if project(scope) != scope:
            raise ValueError()
        fd = os.open(self.root, DIR)
        try:
            for part in (scope, *parts):
                if create:
                    with contextlib.suppress(FileExistsError):
                        os.mkdir(part, 0o700, dir_fd=fd)
                child = os.open(part, DIR, dir_fd=fd)
                os.close(fd)
                fd = child
            yield fd
        finally:
            os.close(fd)

    def files(self, scope):
        result = {}
        visited = 0

        def walk(fd, prefix):
            nonlocal visited
            with os.scandir(fd) as entries:
                for entry in entries:
                    visited += 1
                    if visited > 25000:
                        raise ValueError("Projekt zu groß")
                    name = entry.name
                    if not PART.fullmatch(name) or HIDDEN.search(name):
                        continue
                    path = "/".join([*prefix, name])
                    if entry.is_dir(follow_symlinks=False) and len(prefix)<6:
                        with self.directory(scope, (*prefix, name)) as sub:
                            walk(sub, (*prefix, name))
                    elif entry.is_file(follow_symlinks=False):
                        try:
                            check(path)
                        except ValueError:
                            continue
                        info = entry.stat(follow_symlinks=False)
                        if info.st_nlink==1 and info.st_size<=LIMIT:
                            result[path] = f"{info.st_ino}-{info.st_ctime_ns}-{info.st_size}"
        try:
            with self.directory(scope) as fd:
                walk(fd, ())
        except FileNotFoundError:
            pass
        return dict(sorted(result.items()))

    def read(self, scope, path):
        check(path)
        *folders, name = path.split("/")
        with self.directory(scope, folders) as fd:
            return source_bytes(fd, name)

    def current(self, scope, path):
        try:
            return self.read(scope, path)
        except FileNotFoundError:
            return None

    def upload(self,scope,path,blob):
        suffix=check(path)
        if suffix not in (".pdf",".docx",".xlsx",".pptx",".txt",".md",".csv",".rst",".json"):
            raise ValueError()
        if not 0<len(blob)<=LIMIT:
            raise ValueError()
        if suffix==".pdf":
            if not blob.startswith(b"%PDF-"):
                raise ValueError()
        elif suffix in (".docx",".xlsx",".pptx"):
            if not blob.startswith(b"PK\x03\x04"):
                raise ValueError()
        elif b"\0" in blob or not blob.decode("utf-8-sig").strip():
            raise ValueError()
        return self._commit(scope,path,blob,None)

    def write(self, scope, path, body, expected):
        check(path, True)
        if not isinstance(body, str) or not 1<=len(body.encode())<=TEXT_LIMIT or "\0" in body:
            raise ValueError()
        return self._commit(scope,path,body.encode(),expected)

    def _commit(self,scope,path,blob,expected):
        *folders, name = path.split("/")
        with self.directory(scope, folders, True) as fd:
            tmp = ".pending-" + secrets.token_hex(16)
            out = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
            try:
                with os.fdopen(out, "wb") as stream:
                    stream.write(blob)
                    stream.flush()
                    os.fsync(stream.fileno())
                if expected is None:
                    os.link(tmp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
                else:
                    if digest(source_bytes(fd, name)) != expected:
                        raise ValueError("Inhalt seit Vorschau geändert")
                    os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
                os.fsync(fd)
            finally:
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(tmp, dir_fd=fd)
        if self.read(scope, path) != blob:
            raise OSError("Schreibkontrolle fehlgeschlagen")
        return digest(blob)

    def undo(self,scope,path,expected):
        check(path)
        if not re.fullmatch(r"Ergebnisse/Auftrag-[0-9]+-[a-f0-9]{16}\.(md|xlsx)",path):
            raise ValueError()
        folder,name=path.split("/")
        with self.directory(scope,[folder]) as fd:
            if digest(source_bytes(fd,name))!=expected:
                raise ValueError("Ausgabe inzwischen geändert")
            os.unlink(name,dir_fd=fd)
            os.fsync(fd)

    def move(self,scope,path,dest,expected):
        import ctypes
        if check(path)!=check(dest) or path==dest:
            raise ValueError()
        *source,name=path.split("/")
        *target,out=dest.split("/")
        with self.directory(scope,source) as a, self.directory(scope,target,True) as b:
            if digest(source_bytes(a,name))!=expected:
                raise ValueError()
            # RENAME_NOREPLACE, including races with other writers.
            if ctypes.CDLL(None,use_errno=True).renameat2(a,os.fsencode(name),b,os.fsencode(out),1):
                raise OSError("Ziel prüfen")
            os.fsync(a)
            os.fsync(b)

    def discard_product(self,scope,path,expected):
        check(path)
        if not path.startswith("Ergebnisse/"):
            raise ValueError()
        self.remove_created(scope,path,expected)

    def remove_created(self,scope,path,expected):
        check(path)
        *folders,name=path.split("/")
        with self.directory(scope,folders) as fd:
            if digest(source_bytes(fd,name))!=expected:
                raise ValueError()
            os.unlink(name,dir_fd=fd)
            os.fsync(fd)
