"""Conservative admission checks. No change to device settings or runtime leases."""
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import subprocess
import time


def boottime():
    """Include time spent with the B1 notebook suspended, regardless of wall-clock changes."""
    try:
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    except (AttributeError, OSError, ValueError):
        raise ValueError("Gültigkeitsdauer der Hub-Angaben nicht sicher messbar") from None


@dataclass(frozen=True)
class P40Capacity:
    """Fresh operator readings for the resident LAN model. No connection to the worker."""
    free_mib: int
    vram_mib: int
    started: float = field(default_factory=boottime, init=False)

    def require(self):
        if not 0 <= boottime() - self.started <= 120:
            raise ValueError("P40-Angaben abgelaufen. Auslastung und Speicher erneut prüfen.")
        if type(self.free_mib) is not int or self.free_mib < 6144 + 768:
            raise ValueError("Auf P40 mindestens 6912 MiB freier RAM erforderlich")
        if type(self.vram_mib) is not int or self.vram_mib < 1024:
            raise ValueError("Auf P40 mindestens 1024 MiB freier VRAM erforderlich")


@dataclass(frozen=True)
class Capacity:
    free_mib: int | None
    load: float
    vram_mib: int | None = None
    gpu_busy: int | None = None

    def require(self, extra_mib):
        # Model jobs share B1 with interactive inference.
        self._require_capacity(6144 + extra_mib)

    def require_test(self, extra_mib):
        # The lower reserve applies only to development builds and isolated tests.
        self._require_capacity(4096 + extra_mib)

    def _require_capacity(self, required_mib):
        if self.free_mib is None:
            raise ValueError("Freier RAM unbekannt")
        if self.free_mib < required_mib:
            raise ValueError(f"{self.free_mib} MiB RAM frei, mindestens {required_mib} MiB erforderlich")
        if self.load >= 0.9:
            raise ValueError("CPU ausgelastet. Auftrag später erneut anfordern.")

    def require_scheduler(self):
        # The Hub can reclaim an idle model. A cold-load VRAM estimate here
        # would prevent it from considering that switch or its separate P40 GPU.
        self.require(0)
        if type(self.vram_mib) is not int or self.vram_mib < 0:
            raise ValueError("GPU-Speicherstand auf B1 unbekannt")
        if type(self.gpu_busy) is not int or self.gpu_busy != 0:
            raise ValueError("GPU ausgelastet oder Auslastung unbekannt")

    def require_hub(self, *, compact=False, long_input=False):
        # Incremental guard for an already resident model, never a cold-start estimate.
        self.require((1024 if compact else 768) + (512 if long_input else 0))
        if type(self.vram_mib) is not int or self.vram_mib < (1280 if long_input else 1024):
            raise ValueError("Zu wenig freier VRAM oder unbekannter GPU-Speicherstand")
        if type(self.gpu_busy) is not int or self.gpu_busy != 0:
            raise ValueError("GPU ausgelastet oder Auslastung unbekannt")


def capacity(gpu=False):
    ram = vram = busy = None
    try:
        info = Path("/proc/meminfo").read_text()
        ram = int(re.search(r"^MemAvailable:\s+(\d+) kB", info, re.M)[1]) // 1024
    except (OSError, TypeError, ValueError):
        pass
    if gpu:
        try:
            values = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.free,utilization.gpu", "--format=csv,noheader,nounits"],
                timeout=3, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
            vram, busy = map(int, values.strip().split(","))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return Capacity(ram, round(os.getloadavg()[0] / len(os.sched_getaffinity(0)), 3), vram, busy)
