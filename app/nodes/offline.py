"""Reproduce the reviewed PlatformIO resolution in the disposable ESPHome build."""
import hashlib
import json
from pathlib import Path


# Registry cache key, extracted directory, version, archive size and full tree SHA-256.
# The URL identifies ESPHome's existing extraction. Offline workers have no network.
LIBRARIES = (
    ("3a76448fcc41efcbc173027ddd0bc591d1b2cb17", "47267290/bblanchon/ArduinoJson", "7.4.3", 72355,
     "b945461740f8b263bf2063c2b3015af6cacf8b4b0422332ca5e6d8da2d504938"),
    ("4e4c60eccd2256909bc44776dd4eed9adfc61bb5", "5c31ff36/esphome/AsyncMqttClient-esphome", "2.3.0", 19878,
     "632351b06fc65ed8d620d4712fff805daee6d43803d4d5e2a7424d78fea28c2c"),
    ("7758326aa9d95ae581df81ec7bacf5428454a618", "9d7c8871/esphome/ESP8266AsyncTCP", "2.2.3", 43413,
     "c3982c973984965d8d6482d2cc3de579bf48d00a03715ee87a715f3a3ffdbae4"),
)
ROOT = Path("/opt/esp/data/pio_components/arduino8266")


def tree_digest(folder):
    digest = hashlib.sha256()
    if folder.resolve() != folder:
        raise ValueError("Verknüpfung in der Firmwarebibliothek")
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Ungültige Firmwarebibliothek")
        if path.is_file():
            digest.update(path.relative_to(folder).as_posix().encode() + b"\0")
            with path.open("rb") as src:
                digest.update(hashlib.file_digest(src, "sha256").digest())
    return digest.hexdigest()


def prepare(work, root=ROOT):
    # No mutable global HTTP index, renewal of expired timestamps, or fallback
    # to another version. PlatformIO reads key files from this build alone.
    cache = work / "pio-cache"
    http = cache / "http"
    http.mkdir(mode=0o700, parents=True, exist_ok=False)
    for key, path, version, size, expected in LIBRARIES:
        if tree_digest(root / path) != expected:
            raise ValueError("ESP8266-Bibliothek fehlt oder hat sich geändert")
        _, owner, name = path.split("/")
        archive = f"{name}-{version}.tar.gz"
        url = f"https://dl.registry.piolabs.com/download/{owner}/library/{name}/{version}/{archive}"
        package = dict(name=archive, size=size, system="*", download_url=url)
        row = dict(name=name, owner=dict(username=owner), versions=[dict(name=version, files=[package])])
        (http / key).write_text(json.dumps(row), encoding="utf-8")
    return str(cache)
