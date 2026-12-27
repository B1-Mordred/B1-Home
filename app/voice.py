"""CPU-only voice workers. PCM s16le at 16 kHz, one channel. No disk audio."""
import asyncio
import io
import json
import os
import re
import time
from pathlib import Path
import wave
from aiohttp import web
from .common import app_for, authorized, fail, key, serve
from .speakers.model import ShortSpeech
from . import character, asr
from .speakers.activation import Trigger

SPEAKER_OPS = ("speaker-ready", "speaker", "speaker-public", "speaker-follow")


class Speech:
    def __init__(self, models):
        import numpy as np
        from faster_whisper import WhisperModel
        from piper import PiperVoice
        from openwakeword.model import Model
        self.np = np
        self.stt = WhisperModel(str(models / "whisper"), device="cpu", compute_type="int8",
                                cpu_threads=3, local_files_only=True)
        self.asr = asr.Local(models / "whisper")
        self.models = models
        self.active_voice = character.DEFAULT_VOICE
        self.tts = PiperVoice.load(str(models / (self.active_voice + ".onnx")), use_cuda=False)
        self.custom = {}
        self.new_wake = lambda: Model(wakeword_models=[str(models / "hey_jarvis_v0.1.onnx")],
                inference_framework="onnx", melspec_model_path=str(models / "melspectrogram.onnx"),
                embedding_model_path=str(models / "embedding_model.onnx"))
        self.wake = self.new_wake()
        self.rooms = {}
        self.extractor = None
        self.threshold = float(os.getenv("B1_WAKE_THRESHOLD", "0.55"))
        self.hits = 0

    def voices(self):
        available = []
        for model in sorted(self.models.glob("de_*.onnx")):
            config = model.with_suffix(".onnx.json")
            if (not re.fullmatch(r"de_[A-Z]{2}-[a-zA-Z0-9_-]{1,72}", model.stem)
                    or model.is_symlink() or not model.is_file()
                    or config.is_symlink() or not config.is_file() or config.stat().st_size > 2_000_000):
                continue
            try:
                meta = json.loads(config.read_text(encoding="utf-8"))
                count = meta["num_speakers"]
                if meta["audio"]["sample_rate"] == 22050 and type(count) is int and 1 <= count <= 4096:
                    available.append(dict(id=model.stem, count=count))
            except (OSError, KeyError, ValueError, TypeError):
                continue
        return available

    def synthesize(self, phrase, target, settings):
        from piper import PiperVoice, SynthesisConfig
        if settings is None:
            settings = character.sound(character.defaults())
        voice = settings["voice"]
        if self.active_voice != voice:
            if not any(row["id"] == voice for row in self.voices()):
                raise ValueError()
            engine = PiperVoice.load(str(self.models / (voice + ".onnx")), use_cuda=False)
            if engine.config.sample_rate != 22050:
                raise ValueError()
            self.tts, self.active_voice = engine, voice
        if settings["speaker"] >= self.tts.config.num_speakers:
            raise ValueError()
        variation = settings["variation"] / 100
        speaker = settings["speaker"]
        if voice == "de_DE-thorsten_emotional-medium" and character.SERIOUS.search(phrase):
            speaker = 4  # neutral
        config = SynthesisConfig(
            speaker_id=speaker, length_scale=100 / settings["speed"],
            noise_scale=min(.88, self.tts.config.noise_scale * (.65 + .7 * variation)),
            noise_w_scale=min(.95, self.tts.config.noise_w_scale * (.60 + .8 * variation)),
            volume=settings["volume"] / 100)
        pause = settings.get("pause_ms", 0)
        if not pause:
            self.tts.synthesize_wav(phrase, target, syn_config=config)
            return
        # One synthesis pass and one WAV. Pauses are only between Piper sentences.
        for i, chunk in enumerate(self.tts.synthesize(phrase, syn_config=config)):
            if not i:
                target.setframerate(chunk.sample_rate)
                target.setsampwidth(chunk.sample_width)
                target.setnchannels(chunk.sample_channels)
            elif i < 6:
                target.writeframes(bytes(chunk.sample_rate * pause // 1000 * chunk.sample_width * chunk.sample_channels))
            target.writeframes(chunk.audio_int16_bytes)

    def trigger(self, key, audio, settings):
        phrase = settings["wake"] if settings else character.DEFAULT_WAKE
        if character.normalized(phrase) == character.normalized(character.DEFAULT_WAKE):
            if getattr(self, "custom", {}).pop(key, None):
                engine = self.rooms[key][0] if key else self.wake
                engine.reset()
                if not key:
                    self.hits = 0
            return None
        if key not in self.custom or self.custom[key].target != character.normalized(phrase):
            self.custom[key] = Trigger(phrase)
        return self.custom[key].detect(self.stt, audio)

    def room(self, op, raw, settings=None):
        name, audio = raw[:32], raw[32:]
        now = time.monotonic()
        if not re.fullmatch(b"[0-9a-f]{32}", name):
            raise ValueError()
        for k, (_, _, last) in list(self.rooms.items()):
            if now - last > 90:
                del self.rooms[k]
                getattr(self, "custom", {}).pop(k, None)
        if op in ("room-drop", "room-reset"):
            getattr(self, "custom", {}).pop(name, None)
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
        custom = self.trigger(name, audio, settings)
        if custom is not None:
            self.rooms[name] = (engine, 0, now)
            return custom
        chunks = self.np.frombuffer(audio, dtype="<i2").reshape((-1,1280))
        for index, chunk in enumerate(chunks):
            score = max(engine.predict(chunk).values(), default=0)
            hits = hits+1 if score >= self.threshold else 0
            if hits >= 2:
                engine.reset()
                break
        self.rooms[name] = (engine, hits if hits < 2 else 0, now)
        # Only the blocks *after* the trigger may start a command.
        return {"awake": hits >= 2, "tail": len(chunks) - index - 1 if hits >= 2 else 0}

    def execute(self, op, raw, settings=None, compare=None, detailed=False):
        if op == "voices":
            return {"voices": self.voices()}
        if op in SPEAKER_OPS:
            from .speakers.model import Extractor, MODEL
            if self.extractor is None:
                self.extractor = Extractor(Path("/opt/speakers"))
            if op == "speaker-ready":
                return {"model":MODEL}
            if op == "speaker-public":
                return self.extractor.public_sample(raw)
            if op == "speaker-follow":
                return self.extractor.public_sample(raw, follow=True)
            return self.extractor.verify(raw)
        if op.startswith("room-"):
            return self.room(op, raw, settings)
        if op == "acquire":
            self.custom.pop(b"", None)
            self.wake.reset()
            self.hits = 0
            return {"ok": True}
        if op == "tts":
            phrase = raw.decode().strip()
            if not phrase or len(phrase) > 600:
                raise ValueError()
            file = io.BytesIO()
            with wave.open(file, "wb") as target:
                self.synthesize(phrase, target, settings)
            return file.getvalue()
        if op=="stt-trial":
            if len(raw)<2 or len(raw)>384001:
                raise ValueError()
            index,raw=raw[0],raw[1:]
        if len(raw) % 2 or not 0 < len(raw) <= 32_000 * 35:
            raise ValueError()
        samples = self.np.frombuffer(raw, dtype="<i2")
        if op == "wake":
            if len(samples) % 1280 or len(samples) > 12800:
                raise ValueError()
            custom = self.trigger(b"", raw, settings)
            if custom is not None:
                return custom
            chunks = samples.reshape((-1, 1280))
            for index, chunk in enumerate(chunks):
                score = max(self.wake.predict(chunk).values(), default=0)
                self.hits = self.hits + 1 if score >= self.threshold else 0
                if self.hits >= 2:
                    self.hits = 0
                    self.wake.reset()
                    return {"awake": True, "tail": len(chunks) - index - 1}
            return {"awake": False}
        if op=="stt-trial":
            result=self.asr.trial(self.stt,raw,samples.astype("float32")/32768,index)
            if compare:
                return dict(models=result,revision=self.asr.revision())
            return result
        if compare and op in ("stt","stt-whisper","stt-nano","stt-2b"):
            return self.asr.compare(self.stt,raw,samples.astype("float32")/32768,op[4:],compare,
                                    **({"detailed":True} if detailed else {}))
        if op in ("stt-whisper","stt-nano","stt-2b"):
            return self.asr.tuned(self.stt,raw,samples.astype("float32")/32768,op[4:])
        if op == "stt-follow":
            # Only used after an authenticated short reply came back empty from standard VAD.
            from .speakers.activation import transcribe_phrase
            from .speakers.model import follow_signal, speech
            if len(raw) > 128000:
                raise ValueError()
            waveform, _ = speech(raw, public_only=True, follow=True)
            text, silence, confidence = transcribe_phrase(self.stt, follow_signal(waveform))
            return {"text":text.strip() if silence < .15 and confidence >= -.55 else ""}
        if op == "stt":
            if detailed and settings is True:
                from .asr import Trace
                trace=Trace(True)
                return trace.attach(self.asr.transcribe(self.stt,raw,samples.astype("float32")/32768,
                                                        verify=True,trace=trace))
            return self.asr.transcribe(self.stt, raw, samples.astype("float32") / 32768,verify=settings is True)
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
            info=await asyncio.to_thread(self.engine.asr.status) if hasattr(self.engine,"asr") else {}
            return web.json_response({"ready": True, "asr": info})
        data = await req.read()
        op = req.match_info["op"]
        pool = self.verifier if op in SPEAKER_OPS else self.pool
        try:
            options = ()
            if req.headers.get("X-B1-Verified-Channel")=="1":
                if op in ("stt","stt-whisper","stt-nano","stt-2b","stt-trial") and "X-B1-ASR-Compare" in req.headers:
                    options=(True,req.headers["X-B1-ASR-Compare"])
                elif op=="stt":
                    options=(True,)
                if options and op!="stt-trial" and req.headers.get("X-B1-ASR-Detail")=="turn":
                    options=(True,options[1] if len(options)>1 else None,True)
            if op in ("tts", "wake", "room-wake") and character.HEADER in req.headers:
                settings = character.validate_sound(json.loads(req.headers[character.HEADER]))
                options = (settings,)
            result = await asyncio.get_running_loop().run_in_executor(pool,self.engine.execute,op,data,*options)
        except ShortSpeech:
            return fail(422, "Zu wenig Sprache für die Stimmprüfung.")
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
