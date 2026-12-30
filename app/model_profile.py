"""Installation policy for the two local reference services, independent of user rights."""
import json
import os
from pathlib import Path

from .common import CHAT


def cpu():
    name = os.getenv("B1_CPU_PROFILE", CHAT)
    if name not in (CHAT, "granite-4.1-8b"):
        raise ValueError("Unbekanntes CPU-Profil.")
    return name


def cpu_label():
    return "LFM3" if cpu() == CHAT else "Granite 4.1 8B"


def stamp(params):
    # Keep both the short and the full comparison intact on unchanged installations.
    name = cpu()
    if name != CHAT:
        manifest = Path(__file__).resolve().parents[1] / "config" / "cpu.json"
        params.extend([name, json.loads(manifest.read_bytes())[name]])


def prefer_gpu():
    return (os.getenv("B1_PREFER_GPU", "false") == "true"
            and os.getenv("B1_ENDPOINT_MODE", "local") == "local"
            and os.getenv("B1_MODEL_MANAGEMENT", "true") == "true")
