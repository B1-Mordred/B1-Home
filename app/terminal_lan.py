"""Publish a single LAN address. Only opaque TLS records reach the isolated gateway."""
import asyncio
import contextlib
import ipaddress
import os
from pathlib import Path
import re
import signal
import socket

from .nodes import catalog, rpc

LINK = Path("/terminal-link")
SERVICE = "_b1-jarvis._tcp.local."
PORT = 8843
IDLE_TIMEOUT = 110
WRITE_TIMEOUT = 15


def select(adapters, selected="", fixed=""):
    """Fail closed on ambiguous networks. Never guess a Docker or VPN interface."""
    candidates = set()
    for nic in adapters:
        if selected and nic.name != selected:
            continue
        if not selected and nic.name.startswith(("lo", "br-", "docker", "veth", "virbr",
                                                 "tun", "tap", "tailscale", "wg", "zt", "vpn")):
            continue
        for record in nic.ips:
            if not isinstance(record.ip, str) or not 8 <= record.network_prefix <= 30:
                continue
            try:
                ip = catalog.address(record.ip)
                net = ipaddress.IPv4Interface(f"{ip}/{record.network_prefix}")
            except ValueError:
                continue
            if net.ip in (net.network.network_address, net.network.broadcast_address):
                continue
            if not fixed or ip == fixed:
                candidates.add((nic.name, ip))
    return next(iter(candidates)) if len(candidates) == 1 else None


def service_info(name, ip):
    from zeroconf import ServiceInfo
    if not re.fullmatch(r"jarvis-[a-f0-9]{16}\.local", name):
        raise ValueError("Terminalname")
    return ServiceInfo(SERVICE, name[:-6] + "." + SERVICE,
                       addresses=[socket.inet_aton(catalog.address(ip))],
                       port=PORT, server=name + ".", properties={"v": "1"})


async def advertise(name, ip):
    from zeroconf import IPVersion
    from zeroconf.asyncio import AsyncZeroconf
    # Loss of multicast must not prevent use of a manually entered address.
    while True:
        try:
            async with AsyncZeroconf(interfaces=[ip], ip_version=IPVersion.V4Only) as zc:
                info = service_info(name, ip)
                await zc.async_register_service(info)
                try:
                    await asyncio.Future()
                finally:
                    await zc.async_unregister_service(info)
        except Exception:
            await asyncio.sleep(15)


async def copy(reader, writer, idle):
    loop = asyncio.get_running_loop()
    while chunk := await reader.read(32768):
        if idle.expired():
            return
        idle.reschedule(loop.time() + IDLE_TIMEOUT)
        writer.write(chunk)
        await asyncio.wait_for(writer.drain(), WRITE_TIMEOUT)


async def relay(reader, writer, connections, sock):
    if len(connections) >= 48:
        writer.close()
        return
    current = asyncio.current_task()
    connections.add(current)
    tasks, writers = [], [writer]
    try:
        upstream, out = await asyncio.wait_for(asyncio.open_unix_connection(sock), 3)
        writers.append(out)
        # A long download can keep the client side silent for its entire duration.
        async with asyncio.timeout(IDLE_TIMEOUT) as idle:
            tasks = [asyncio.create_task(copy(reader, out, idle)),
                     asyncio.create_task(copy(upstream, writer, idle))]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except (OSError, TimeoutError):
        pass
    finally:
        for task in tasks:
            task.cancel()
        for stream in writers:
            stream.close()
        connections.discard(current)
        await asyncio.gather(*tasks, return_exceptions=True)


async def serve():
    import ifaddr
    selected = os.getenv("B1_TERMINAL_INTERFACE", "")
    fixed = os.getenv("B1_TERMINAL_IP", "")
    sock = LINK / "https.sock"
    status = Path("/tmp/ready")
    while True:
        status.unlink(missing_ok=True)
        pair = select(ifaddr.get_adapters(), selected, fixed)
        if not pair:
            await asyncio.sleep(3)
            continue
        # Stay on this interface even during a transient outage.
        selected, ip = pair
        rpc.save(LINK / "address", ip.encode())
        if not sock.is_socket() or not (LINK / "name").is_file():
            await asyncio.sleep(1)
            continue
        name = (LINK / "name").read_text()
        connections = set()
        server = await asyncio.start_server(
            lambda r, w: relay(r, w, connections, sock), ip, PORT, backlog=32)
        async with server:
            announcement = asyncio.create_task(advertise(name, ip))
            try:
                while (select(ifaddr.get_adapters(), selected, fixed) == pair and
                       sock.is_socket() and (LINK / "name").read_text() == name):
                    status.touch()
                    await asyncio.sleep(3)
            finally:
                server.close()
                status.unlink(missing_ok=True)
                for task in tuple(connections):
                    task.cancel()
                announcement.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await announcement


async def main():
    os.umask(0o077)
    task = asyncio.create_task(serve())
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
    with contextlib.suppress(asyncio.CancelledError):
        await task


if __name__ == "__main__":
    asyncio.run(main())
