"""Opt-in 1:1 corroboration of a *verified speaker*. No face search or passive identification."""

from functools import lru_cache
import threading
import time
import numpy as np

MODEL = "yunet-2023mar-sface-2021dec-v1"
DIM = 128
LOCK = threading.Lock()


def unit(vector):
    x = np.asarray(vector, dtype=np.float32)
    if x.shape != (DIM,) or not np.isfinite(x).all():
        raise ValueError()
    size = float(np.linalg.norm(x))
    if not 1e-5 < size < 1e6:
        raise ValueError()
    return x / size


@lru_cache(maxsize=1)
def engines():
    import cv2

    cv2.setNumThreads(2)
    detector = cv2.FaceDetectorYN.create("/opt/yunet.onnx", "", (800, 450), 0.75, 0.3, 100)
    recognizer = cv2.FaceRecognizerSF.create("/opt/sface.onnx", "")
    return detector, recognizer


def extract(rgb):
    """Camera worker only. Discard unclear, small, blurred and multi-face samples."""
    import cv2

    with LOCK:
        detector, recognizer = engines()
        bgr = np.ascontiguousarray(np.frombuffer(rgb, np.uint8).reshape(450, 800, 3)[:, :, ::-1])
        _, found = detector.detect(bgr)
        if found is None or len(found) != 1:
            return None
        row = found[0]
        x, y, w, h = row[:4]
        if (
            not np.isfinite(row).all()
            or row[-1] < 0.9
            or min(w, h) < 85
            or min(x, y) < 0
            or x + w > 800
            or y + h > 450
            or np.linalg.norm(row[4:6] - row[6:8]) < 30
        ):
            return None
        crop = recognizer.alignCrop(bgr, row)
        if cv2.Laplacian(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), cv2.CV_32F).var() < 40:
            return None
        return unit(recognizer.feature(crop).ravel()).tolist()


def smoke():
    """Run both real CPU models against synthetic arrays only."""
    if extract(bytes(800 * 450 * 3)) is not None:
        raise ValueError()
    _, recognizer = engines()
    v = recognizer.feature(np.zeros((112, 112, 3), np.uint8))
    if v.size != DIM or not np.isfinite(v).all():
        raise ValueError()
    print("JARVIS 4.5 · YuNet and SFace CPU inference OK")


class Pairing:
    def __init__(self, rooms):
        self.rooms = rooms
        self.training = None

    @property
    def voices(self):
        return self.rooms.front.speakers

    def forget(self, stream=None):
        if self.training and (stream is None or self.training["stream"] is stream):
            self.training = None

    def expire(self):
        if self.training and self.training["until"] <= time.monotonic():
            self.forget()

    def profiles(self, p):
        for who in self.voices.vault.profiles(p):
            cams = [k[4:] for k, rights in who.rights.items() if "pair" in rights and k.startswith("cam/")]
            if cams:
                row = self.voices.vault.db.execute(
                    "SELECT model FROM face_reference WHERE id=?", (who.ident,)
                ).fetchone()
                yield dict(
                    id=who.ident, name=who.name, devices=cams, enrolled=bool(row and row[0] == MODEL)
                )

    def status(self, scope):
        self.expire()
        e = self.training
        if not e or e["stream"].grant.scope != scope:
            return None
        return dict(phrase=e["phrase"], count=len(e["samples"]), device=e["stream"].grant.device)

    def manage(self, scope, data):
        from ..speakers import profiles

        self.expire()
        action = data["action"]
        if action == "faceCancel":
            if self.status(scope):
                self.forget()
            return
        person = next((v for v in self.profiles(scope.project) if v["id"] == data["person"]), None)
        if not person:
            raise ValueError()
        if action == "faceDelete":
            with self.voices.vault.db:
                self.voices.vault.db.execute("DELETE FROM face_reference WHERE id=?", (person["id"],))
            self.voices.lock()
            self.rooms.revoke()
            return
        if (
            data.get("consent") is not True
            or self.training
            or person["enrolled"]
            or data["id"] not in person["devices"]
        ):
            raise ValueError()
        stream = next(
            (s for s in self.rooms.live if s.grant.scope == scope and s.grant.device == data["id"]), None
        )
        if not stream or stream.socket is None:
            raise ValueError()
        stream.check("face")
        self.training = dict(
            stream=stream,
            person=person["id"],
            samples=[],
            phrase=profiles.phrase(),
            until=time.monotonic() + 180,
            serial=self.voices.serial,
        )

    async def verify(self, ctx, words):
        """Training consumes the entire turn. A match never adds rights or replaces voice verification."""
        from ..speakers import profiles

        self.expire()
        e = self.training
        training = e and e["stream"] is ctx.stream
        if not training and "pair" not in ctx.rights:
            return False
        if not ctx.stream or "pair" not in ctx.rights or ctx.cap < 3:
            raise ValueError()
        ctx.stream.check("face")
        if training and (
            e["person"] != ctx.ident
            or ctx.serial != e["serial"]
            or profiles.normal(words) != profiles.normal(e["phrase"])
        ):
            raise ValueError()
        db = self.voices.vault.db
        if not training:
            row = db.execute(
                "SELECT reference FROM face_reference WHERE id=? AND model=?", (ctx.ident, MODEL)
            ).fetchone()
            if not row or len(row[0]) != 3 * DIM * 4:
                raise ValueError()
        vector = unit(await ctx.stream.face_sample())
        ctx.check()
        ctx.stream.check("face")
        if training:
            self.expire()
            if self.training is not e or any(not 0.50 <= float(v @ vector) < 0.99999 for v in e["samples"]):
                raise ValueError()
            e["samples"].append(vector)
            if len(e["samples"]) == 3:
                with db:
                    db.execute(
                        "INSERT OR REPLACE INTO face_reference VALUES(?,?,?)",
                        (ctx.ident, MODEL, np.stack(e["samples"]).astype("<f4").tobytes()),
                    )
                self.forget()
                self.rooms.desk.schedule.log(ctx.project, "Gesicht und Stimme", "Referenz eingerichtet")
            else:
                e["phrase"] = profiles.phrase()
            return True
        refs = np.frombuffer(row[0], "<f4").reshape((3, DIM))
        if float(unit(refs.mean(0)) @ vector) < 0.52 or np.count_nonzero(refs @ vector >= 0.45) < 2:
            raise ValueError()
        return False
