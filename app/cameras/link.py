"""Only camera component with a LAN interface. Each private Unix socket has one fixed peer."""

import asyncio
import os
from contextlib import AsyncExitStack

from . import config


async def race(*jobs):
    tasks = [asyncio.create_task(job) for job in jobs]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def copy(reader, writer):
    while chunk := await reader.read(65536):
        writer.write(chunk)
        await asyncio.wait_for(writer.drain(), 6)


async def bridge(reader, writer, address, port):
    remote = None
    try:
        async with asyncio.timeout(960):
            source, remote = await asyncio.wait_for(asyncio.open_connection(address, port), 4)
            await race(copy(reader, remote), copy(source, writer))
    except OSError:
        pass
    finally:
        writer.close()
        if remote:
            remote.close()


async def serve(devices, root):
    async with AsyncExitStack() as stack:
        for ident, d in devices.items():
            for kind in ("http", "rtsp"):
                name = root / (ident + "." + kind)
                name.unlink(missing_ok=True)

                async def accept(r, w, host=d["host"], port=d[kind]):
                    await bridge(r, w, host, port)

                await stack.enter_async_context(await asyncio.start_unix_server(accept, path=name))
                name.chmod(0o600)
        (root / "ready").touch()
        await asyncio.Future()


if __name__ == "__main__":
    os.umask(0o077)
    ready = config.LINK / "ready"
    ready.unlink(missing_ok=True)
    try:
        asyncio.run(serve(config.load_targets(), config.LINK))
    except (ValueError, KeyError, TypeError, OSError):
        raise SystemExit("Kameraliste ungültig oder nicht freigegeben.") from None
    finally:
        ready.unlink(missing_ok=True)
