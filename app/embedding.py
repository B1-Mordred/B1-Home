"""Stateless multilingual E5 encoder. No storage, external network or model hub."""
import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from aiohttp import web
from .common import errors


class Encoder:
    def __init__(self, models):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.np = np
        self.tok = Tokenizer.from_file(str(models / "tokenizer.json"))
        self.tok.enable_truncation(max_length=256)
        self.tok.enable_padding(pad_id=1, pad_token="<pad>")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.model = ort.InferenceSession(str(models / "model_quantized.onnx"),
                       sess_options=options, providers=["CPUExecutionProvider"])
        self.names = {i.name for i in self.model.get_inputs()}

    def encode(self, texts):
        np = self.np
        tokens = self.tok.encode_batch(texts)
        mask = np.array([t.attention_mask for t in tokens], dtype=np.int64)
        data = {"attention_mask":mask, "input_ids":np.array([t.ids for t in tokens], dtype=np.int64),
                "token_type_ids":np.zeros_like(mask)}
        out = self.model.run(None, {k:data[k] for k in self.names})[0]
        if out.ndim == 3:
            out = (out * mask[...,None]).sum(1) / mask.sum(1,keepdims=True)
        if out.shape != (len(texts),384):
            raise ValueError("Unexpected embedding dimensions")
        out = out / np.linalg.norm(out,axis=1,keepdims=True)
        if not np.isfinite(out).all():
            raise ValueError()
        return out.astype("<f4").tobytes()


def service(encoder):
    pool = ThreadPoolExecutor(max_workers=1)
    app = web.Application(middlewares=[errors],client_max_size=65536)

    async def work(req):
        if req.path == "/health":
            return web.json_response({"ready":True})
        data = await req.json()
        texts, kind = data["texts"],data["kind"]
        if (kind not in ("query","passage") or not isinstance(texts,list) or not 1<=len(texts)<=12
                or any(not isinstance(t,str) or not 0<len(t)<=1200 for t in texts)):
            raise ValueError()
        raw = await asyncio.get_running_loop().run_in_executor(pool, encoder.encode,
                                         [kind+": "+t for t in texts])
        return web.Response(body=raw,content_type="application/octet-stream")

    async def close(_):
        pool.shutdown(cancel_futures=True)

    app.router.add_get("/health",work)
    app.router.add_post("/embed",work)
    app.on_cleanup.append(close)
    return app


if __name__ == "__main__":
    model = Encoder(Path("/models"))
    model.encode(["query: Funktionstest"])
    os.umask(0o077)
    web.run_app(service(model),path="/encoder/e5.sock",access_log=None,handler_cancellation=True)
