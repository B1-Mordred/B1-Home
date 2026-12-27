"""One resident CPU recognizer behind a private Unix socket. Never writes audio or text."""
import gc
import hashlib
import json
import os
from pathlib import Path
import socket
import time

from . import resources

ROOT=Path("/asr")
SOCKET=Path("/speech/cohere.sock")
MANIFEST=Path("/srv/cohere_2.json")
REQUIRED={"nano":8192,"2b":18432}
LIMIT=32000*30


def verify(folder,manifest):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError()
    items=set()
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError()
        if path.is_dir() and path==folder/"alignment_tokenizer":
            continue
        name=path.relative_to(folder).as_posix()
        if not path.is_file() or name not in manifest:
            raise ValueError()
        with path.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=manifest[name]:
                raise ValueError()
        items.add(name)
    if items!=set(manifest):
        raise ValueError()


def permitted(name,resident):
    load,_=resources.sensors()
    return (not load["battery"] and (load["free"] or 0)>=(4096 if resident else REQUIRED[name])
            and load["gpu"].get("mode") not in ("loading","draining","waiting"))


class Engine:
    def __init__(self):
        self.name=None
        self.model=self.processor=None
        self.last=0

    def unload(self):
        self.name=self.model=self.processor=None
        gc.collect()

    def decode(self,name,raw):
        import numpy as np
        import torch
        from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor
        if not permitted(name,self.name==name):
            raise ValueError()
        if name!=self.name:
            self.unload()
            options=dict(local_files_only=True,trust_remote_code=False)
            path=str(ROOT/name)
            processor=AutoProcessor.from_pretrained(path,**options)
            model=AutoModelForSpeechSeq2Seq.from_pretrained(
                path,dtype=torch.float32,use_safetensors=True,**options).eval()
            if model.config.model_type!="cohere_asr_v2" or model.device.type!="cpu":
                raise ValueError()
            self.processor,self.model,self.name=processor,model,name
        self.last=time.monotonic()
        with torch.inference_mode():
            signal=np.frombuffer(raw,dtype="<i2").astype(np.float32)/32768
            inputs=self.processor.apply_transcription_request(
                signal,language="de",transcript_mode="verbatim").to(self.model.device,dtype=self.model.dtype)
            ids=self.model.generate(**inputs,return_alignment_logits=False,max_new_tokens=128,do_sample=False)
            if not (ids[:,-1]==self.model.generation_config.eos_token_id).all().item():
                return ""
            return self.processor.decode(ids,skip_special_tokens=True,
                       audio_chunk_index=inputs["audio_chunk_index"])[0].strip()


def status_reply(versions):
    # The existing health check reads only the first 64 bytes on this socket.
    ordered = {"nano": versions["nano"], **versions}
    return json.dumps(ordered).encode()


def serve():
    import torch
    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    manifest=json.loads(MANIFEST.read_bytes())
    allowed={"nano"}
    if os.environ.get("B1_ASR")=="auto" and (ROOT/"2b").exists():
        allowed.add("2b")
    versions={}
    for name in allowed:
        verify(ROOT/name,manifest[name])
        versions[name]=hashlib.sha256(json.dumps(manifest[name],sort_keys=True).encode()).hexdigest()
    status=status_reply(versions)
    engine=Engine()
    if SOCKET.is_socket():
        SOCKET.unlink()
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(SOCKET))
        SOCKET.chmod(0o600)
        server.listen(1)
        server.settimeout(3)
        while True:
            if engine.name and (time.monotonic()-engine.last>90 or not permitted(engine.name,True)):
                engine.unload()
            try:
                conn,_=server.accept()
            except TimeoutError:
                continue
            with conn:
                conn.settimeout(3)
                try:
                    with conn.makefile("rb") as f:
                        name=f.readline(8).strip().decode("ascii")
                        if name=="status":
                            conn.sendall(status)
                            continue
                        raw=f.read(LIMIT+1)
                    if name not in allowed or not 0<len(raw)<=LIMIT or len(raw)%2:
                        raise ValueError()
                    text=engine.decode(name,raw)
                    conn.sendall(json.dumps({"text":text,"revision":versions[name]},ensure_ascii=False).encode())
                except (ValueError,OSError,RuntimeError,IndexError,TypeError):
                    # An unavailable worker yields EOF. Never log inputs or model exceptions.
                    pass
                finally:
                    if engine.name=="2b":
                        engine.unload()


if __name__=="__main__":
    serve()
