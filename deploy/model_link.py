"""Optional foreground connector on B1. Only specific loopback routes over private sockets."""
import asyncio
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.local_profiles import profiles, catalog_path


def read_config(path):
    attr=path.lstat()
    if (not stat.S_ISREG(attr.st_mode) or attr.st_mode & 0o077
            or attr.st_uid!=os.getuid() or attr.st_size>8192):
        raise ValueError()
    return path.read_bytes()


async def proxy(profile, key, reader, writer):
    upstream=None
    try:
        # Rebuild the HTTP request. Never tunnel arbitrary URLs, methods, headers or redirects.
        header=await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"),5)
        first,*fields=header.decode("ascii").split("\r\n")
        catalog="GET "+catalog_path(profile)
        permitted=(catalog,"POST /v1/chat/completions")
        if first not in {cmd+" HTTP/1.1" for cmd in permitted}:
            return
        lengths=[int(line.split(":",1)[1]) for line in fields if line.lower().startswith("content-length:")]
        prefix=first+"\r\nHost: 127.0.0.1:"+str(profile.port)+"\r\nConnection: close\r\n"
        if key:
            prefix+="Authorization: Bearer "+key+"\r\n"
        body=b""
        if first.startswith("POST "):
            if len(lengths)!=1 or not 0<lengths[0]<=131072:
                return
            body=await asyncio.wait_for(reader.readexactly(lengths[0]),5)
            data=json.loads(body)
            if (not isinstance(data,dict) or data.get("model")!=profile.model or
                set(data)-{"model","messages","temperature","max_tokens","stream","chat_template_kwargs",
                           "response_format","top_k","repeat_penalty","seed"}):
                return
            prefix+="Content-Type: application/json\r\nContent-Length: "+str(len(body))+"\r\n"
        source,upstream=await asyncio.wait_for(asyncio.open_connection("127.0.0.1",profile.port),3)
        upstream.write((prefix+"\r\n").encode("ascii")+body)
        await upstream.drain()
        # Detect a caller disconnect while a model is still computing.
        async def copy():
            while chunk:=await asyncio.wait_for(source.read(32768),300):
                writer.write(chunk)
                await writer.drain()
        calls=(asyncio.create_task(copy()),asyncio.create_task(reader.read(1)))
        try:
            await asyncio.wait(calls,return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in calls:
                task.cancel()
            await asyncio.gather(*calls,return_exceptions=True)
    except (ValueError,TypeError,OverflowError,OSError,asyncio.IncompleteReadError,asyncio.LimitOverrunError,RecursionError):
        pass
    finally:
        if upstream:
            upstream.close()
        writer.close()


async def serve(root, dry=False):
    import fcntl
    os.umask(0o077)
    directory=root/"model-links"
    if root.is_symlink() or directory.is_symlink():
        raise ValueError()
    directory.mkdir(mode=0o700,exist_ok=True)
    raw=read_config(directory/"profiles.json")
    config=profiles(raw)
    digest=hashlib.sha256(raw).hexdigest()
    if dry:
        print(digest)
        return
    with contextlib.ExitStack() as stack:
        lock=stack.enter_context((directory/"link.lock").open("a"))
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for name,profile in config.items():
            secret=root/"keys"/("model-"+name)
            token=read_config(secret).decode().strip() if secret.exists() else ""
            if token and not re.fullmatch("[!-~]{20,1024}",token):
                raise ValueError()
            path=directory/(name+"-"+digest[:12]+".sock")
            if path.is_socket():
                path.unlink()
            server=await asyncio.start_unix_server(
                lambda r,w,p=profile,k=token:proxy(p,k,r,w),path,limit=16384)
            stack.callback(path.unlink,missing_ok=True)
            stack.callback(server.close)
        print("Lokale Modellverbindungen aktiv. Zum Beenden Strg+C.",flush=True)
        await asyncio.Future()


if __name__=="__main__":
    try:
        asyncio.run(serve(Path(".local"),sys.argv[1:]==["check"]))
    except KeyboardInterrupt:
        pass
    except (OSError,ValueError,TypeError):
        sys.exit("Lokale Dienstprofile und Dateirechte prüfen.")
