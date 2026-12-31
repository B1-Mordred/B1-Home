"""One bounded SDK job per process. No secrets in command lines, logs, or return values."""

import asyncio
import json
import logging
import os
import sys

from . import protocol


def lan(row, password, data):
    import tinytuya

    params = dict(
        version=float(row["version"]),
        connection_timeout=2,
        connection_retry_limit=1,
        connection_retry_delay=0,
        send_retry_limit=0,
    )
    parent = tinytuya.Device(row.get("gateway", row["id"]), row["ip"], password, **params)
    try:
        device = parent
        if row["via"] in ("mesh", "gateway"):
            device = tinytuya.Device(row["id"], parent=parent, node_id=row["node"], **params)
        if data:
            # One frame, no library fallback to multiple independent writes.
            reply = device.set_multiple_values(data, nowait=True)
            if reply and "Error" in reply:
                raise ValueError()
        result = device.status()
        if "Error" in result:
            raise ValueError()
        return result["dps"]
    finally:
        parent.close()


def cloud(row, account, data):
    if os.getenv("B1_TUYA_CLOUD") != "true":
        raise ValueError()
    import tinytuya

    api = tinytuya.Cloud(
        apiRegion=account["region"],
        apiKey=account["client"],
        apiSecret=account["secret"],
        apiDeviceID=row["id"],
    )
    if data:
        commands = [{"code": key, "value": val} for key, val in data.items()]
        sent = api.sendcommand(row["id"], {"commands": commands})
        if sent.get("success") is not True or sent.get("result") is not True:
            raise ValueError()
    status = api.getstatus(row["id"])
    if status.get("success") is not True:
        raise ValueError()
    fields = {r["code"]: r["value"] for r in status["result"]}
    if len(fields) != len(status["result"]):
        raise ValueError()
    return fields


async def bluetooth(row, password, data):
    from bleak import BleakScanner
    from tuya_ble import TuyaBLE, TuyaDeviceInfo
    from tuya_ble.const import MANUFACTURER_DATA_ID, SERVICE_UUID
    from tuya_ble.const import TuyaBLEDataPointType as Type

    class Manager:
        async def get_device_info(self, mac_address, force_update=False):
            if mac_address != row["mac"] or force_update:
                raise ValueError()
            return TuyaDeviceInfo(row["uuid"], password, row["id"], "", "", None, None)

    device, adv = (await BleakScanner.discover(timeout=2.5, return_adv=True))[row["mac"]]
    manufacturer = adv.manufacturer_data[MANUFACTURER_DATA_ID]
    if SERVICE_UUID not in adv.service_data or len(manufacturer) < 7 or manufacturer[1] != 3:
        raise ValueError()

    async def session(write):
        link = TuyaBLE(Manager(), device, adv)
        try:
            await link.initialize()
            points = link.datapoints
            if write:
                # The pinned 0.1.0 SDK normally schedules writes in the background.
                # Batch changes, await its sender explicitly, then discard the session.
                points.begin_update()
                for key, value in write.items():
                    dp = points[int(key)]
                    if dp.type != (Type.DT_BOOL if type(value) is bool else Type.DT_VALUE):
                        raise ValueError()
                    dp.value = value
                await link._send_datapoints([int(k) for k in write])
                return
            await asyncio.sleep(0.35)
            result = {}
            for key in range(1, 256):
                try:
                    result[str(key)] = points[key].value
                except KeyError:
                    pass
            return result
        finally:
            await link.stop()

    if data:
        await session(data)
    # A local assignment to a datapoint must never count as hardware confirmation.
    return await session(None)


async def execute(row, password, data, account=None):
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-B",
        "-m",
        "app.tuya.transports",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        payload = json.dumps([row, password, data, account], allow_nan=False).encode()
        out, _ = await process.communicate(payload)
        if process.returncode or len(out) > 32768:
            raise ValueError()
        return json.loads(out)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    row, password, data, account = json.load(sys.stdin)
    if row["via"] == "ble":
        raw = asyncio.run(bluetooth(row, password, data))
    elif row["via"] == "cloud":
        raw = cloud(row, account, data)
    else:
        raw = lan(row, password, data)
    print(json.dumps(protocol.project(row, raw), allow_nan=False))
