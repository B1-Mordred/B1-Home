"""Signal handling for the standalone asyncio services that do not use aiohttp.run_app."""
import asyncio
from contextlib import asynccontextmanager
import signal


async def until_signal(work):
    """Cancel once, keeping the signal handlers in place while the service cleans up."""
    loop = asyncio.get_running_loop()
    task = asyncio.create_task(work)
    stopping = False

    def stop():
        nonlocal stopping
        if not stopping:
            stopping = True
            task.cancel()

    signals = (signal.SIGTERM, signal.SIGINT)
    for sig in signals:
        loop.add_signal_handler(sig, stop)
    try:
        await task
    except asyncio.CancelledError:
        if not stopping:
            raise
    finally:
        for sig in signals:
            loop.remove_signal_handler(sig)


@asynccontextmanager
async def listeners():
    """Close all listening sockets, then clients, before awaiting Server.wait_closed()."""
    servers = []
    clients = set()
    closing = False

    async def listen(start, handler, *args, **kwargs):
        async def accept(reader, writer):
            if closing:
                writer.close()
                return
            task = asyncio.current_task()
            clients.add(task)
            try:
                await handler(reader, writer)
            finally:
                clients.remove(task)

        server = await start(accept, *args, start_serving=False, **kwargs)
        servers.append(server)
        await server.start_serving()

    try:
        yield listen
    finally:
        closing = True
        for server in servers:
            server.close()
        for task in clients:
            task.cancel()
        await asyncio.gather(*clients, return_exceptions=True)
        for server in servers:
            await server.wait_closed()


async def close_streams(*writers):
    """Give queued bytes a bounded chance to drain, even when the peer stops reading."""
    streams = [w for w in writers if w is not None]
    for writer in streams:
        writer.close()
    try:
        async with asyncio.timeout(1):
            await asyncio.gather(*(w.wait_closed() for w in streams), return_exceptions=True)
    except (TimeoutError, asyncio.CancelledError) as exc:
        for writer in streams:
            writer.transport.abort()
        if isinstance(exc, asyncio.CancelledError):
            raise
