"""CPU-only voice workers. PCM s16le at 16 kHz, one channel. No disk audio."""
import asyncio
import io
import os
import re
import time
from pathlib import Path
import wave
from aiohttp import web
from .common import app_for, authorized, fail, key, serve


class Speech:
    def __init__(self, models):
        import numpy as np
        from faster_whisper import WhisperModel
        from piper import PiperVoice
        from openwakeword.model import Model
        self.np = np
        self.stt = WhisperModel(str(models / "whisper"), device="cpu", compute_type="int8",
                                cpu_threads=3, local_files_only=True)
        self.tts = PiperVoice.load(str(models / "de_DE-thorsten-medium.onnx"), use_cuda=False)
        self.new_wake = lambda: Model(wakeword_models=[str(models / "hey_jarvis_v0.1.onnx")],
                inference_framework="onnx", melspec_model_path=str(models / "melspectrogram.onnx"),
                embedding_model_path=str(models / "embedding_model.onnx"))
        self.wake = self.new_wake()
        self.rooms = {}
        self.extractor = None
        self.threshold = float(os.getenv("B1_WAKE_THRESHOLD", "0.55"))
        self.hits = 0

    def room(self, op, raw):
        name, audio = raw[:32], raw[32:]
        now = time.monotonic()
        if not re.fullmatch(b"[0-9a-f]{32}", name):
            raise ValueError()
        for k, (_, _, last) in list(self.rooms.items()):
            if now - last > 90:
                del self.rooms[k]
        if op == "room-drop":
            self.rooms.pop(name, None)
            return {"ok": True}
        if op == "room-reset":
            if name not in self.rooms and len(self.rooms) >= 12:
                raise ValueError()
            engine = self.rooms[name][0] if name in self.rooms else self.new_wake()
            engine.reset()
            self.rooms[name] = (engine, 0, now)
            return {"ok": True}
        if (op != "room-wake" or name not in self.rooms or not 2560 <= len(audio) <= 25600
                or len(audio) % 2560):
            raise ValueError()
        engine, hits, _ = self.rooms[name]
        for chunk in self.np.frombuffer(audio, dtype="<i2").reshape((-1,1280)):
            score = max(engine.predict(chunk).values(), default=0)
            hits = hits+1 if score >= self.threshold else 0
            if hits >= 2:
                engine.reset()
                break
        self.rooms[name] = (engine, hits if hits < 2 else 0, now)
        return {"awake": hits >= 2}

    def execute(self, op, raw):
        if op in ("speaker-ready","speaker"):
            from .speakers.model import Extractor, MODEL
            if self.extractor is None:
                self.extractor = Extractor(Path("/opt/speakers"))
            if op == "speaker-ready":
                return {"model":MODEL}
            return self.extractor.verify(raw)
        if op.startswith("room-"):
            return self.room(op, raw)
        if op == "acquire":
            self.wake.reset()
            self.hits = 0
            return {"ok": True}
        if op == "tts":
            phrase = raw.decode().strip()
            if not phrase or len(phrase) > 600:
                raise ValueError()
            file = io.BytesIO()
            with wave.open(file, "wb") as target:
                self.tts.synthesize_wav(phrase, target)
            return file.getvalue()
        if len(raw) % 2 or not 0 < len(raw) <= 32_000 * 35:
            raise ValueError()
        samples = self.np.frombuffer(raw, dtype="<i2")
        if op == "wake":
            if len(samples) % 1280 or len(samples) > 12800:
                raise ValueError()
            for chunk in samples.reshape((-1, 1280)):
                score = max(self.wake.predict(chunk).values(), default=0)
                self.hits = self.hits + 1 if score >= self.threshold else 0
                if self.hits >= 2:
                    self.hits = 0
                    self.wake.reset()
                    return {"awake": True}
            return {"awake": False}
        if op == "stt":
            pieces, _ = self.stt.transcribe(samples.astype("float32") / 32768, language="de",
                             beam_size=2, vad_filter=True, condition_on_previous_text=False)
            return {"text": " ".join(p.text.strip() for p in pieces).strip()}
        raise ValueError()


class Worker:
    def __init__(self, speech):
        self.engine = speech
        self.secret = key("voice")
        from concurrent.futures import ThreadPoolExecutor
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.verifier = ThreadPoolExecutor(max_workers=1)

    async def work(self, req):
        if not authorized(req, self.secret):
            return fail(401, "Zugang fehlt.")
        if req.path == "/health":
            return web.json_response({"ready": True})
        data = await req.read()
        op = req.match_info["op"]
        pool = self.verifier if op in ("speaker","speaker-ready") else self.pool
        result = await asyncio.get_running_loop().run_in_executor(pool,self.engine.execute,op,data)
        if isinstance(result, bytes):
            return web.Response(body=result, content_type="audio/wav")
        return web.json_response(result)

    def app(self):
        app = app_for(self)
        app.router.add_get("/health", self.work)
        app.router.add_post("/{op}", self.work)
        return app


if __name__ == "__main__":
    serve(Worker(Speech(Path("/models"))).app(), 8090)
