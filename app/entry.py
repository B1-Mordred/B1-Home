"""Loopback port publisher. There is only one possible upstream, a Unix socket."""
import asyncio
import socket
import sys

from .shutdown import close_streams, listeners, until_signal


def only_local(event, args):
    if event == "socket.connect" and args[0].family != socket.AF_UNIX:
        raise PermissionError("Ingress only permits local sockets")


async def copy(source, dest):
    while chunk := await source.read(65536):
        dest.write(chunk)
        await dest.drain()


async def proxy(reader, writer):
    server = None
    tasks = set()
    try:
        source, server = await asyncio.open_unix_connection("/socket/b1.sock")
        tasks = {asyncio.create_task(copy(reader, server)), asyncio.create_task(copy(source, writer))}
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except OSError:
        pass
    finally:
        for task in tasks:
            task.cancel()
        try:
            await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            await close_streams(writer, server)


async def main():
    sys.addaudithook(only_local)
    async with listeners() as listen:
        await listen(asyncio.start_server, proxy, "0.0.0.0", 8787)
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(until_signal(main()))
