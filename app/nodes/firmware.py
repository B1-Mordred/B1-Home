"""Reviewed ESPHome templates. Never accept user code, pin numbers, URLs or includes."""

import re
from . import catalog as c


def render(device, s, version, registry, wifi):
    device = c.ident(device)
    s = c.profile(s)
    version = c.token(version)
    addr = c.address(registry["host"])
    key = c.token(registry["password"], 64)
    wired = s.get("gateway") == "w5500"
    for name, n, m in (() if wired else (("ssid", 1, 32), ("password", 8, 63))):
        value = wifi[name]
        if (
            not isinstance(value, str)
            or not n <= len(value.encode()) <= m
            or "$" + "{" in value
            or any(ord(a) < 32 for a in value)
        ):
            raise ValueError("WLAN-Angaben lokal prüfen")
    chip = c.HARDWARE[s["board"]]["chip"]
    pins = c.HARDWARE[s["board"]]["pins"]
    parts = s["parts"]
    outputs = c.outputs(s)
    base = "b1/" + device
    mqtt = dict(
        id="wire_bus",
        broker=addr,
        port=8883,
        username=device,
        password=key,
        client_id=device,
        topic_prefix=base,
        discovery=False,
        log_topic=None,
        reboot_timeout="5min",
        birth_message=dict(topic=base + "/status", payload="online", retain=False),
        will_message=dict(topic=base + "/status", payload="offline", retain=False),
        shutdown_message=dict(topic=base + "/status", payload="offline", retain=False),
    )
    if chip == "esp32":
        pem = registry["ca"]
        if not re.fullmatch(
            r"-----BEGIN CERTIFICATE-----\n[A-Za-z0-9+/\n=]+-----END CERTIFICATE-----\n?", pem
        ):
            raise ValueError()
        mqtt.update(certificate_authority=pem, verify_ssl=True, skip_cert_cn_check=False)
    else:
        mqtt.update(ssl_fingerprints=[c.token(registry["fingerprint"], 40)])
    out = {
        "esphome": dict(name=device, build_path="/tmp/forge/build", compile_process_limit=2),
        chip: dict(board=s["board"]),
        "mqtt": mqtt,
        "logger": dict(level="WARN", baud_rate=0),
    }
    if wired:
        out["ethernet"] = dict(type="W5500", clk_pin=18, miso_pin=19, mosi_pin=23,
                               cs_pin=21, interrupt_pin=22, reset_pin=26, clock_speed="20MHz")
    else:
        out["wifi"] = dict(ssid=wifi["ssid"], password=wifi["password"], power_save_mode="none")
    if chip == "esp32":
        out[chip]["framework"] = dict(type="esp-idf")
    if s["addresses"]:
        out["i2c"] = dict(sda=pins["sda"], scl=pins["scl"], scan=False)
    sensors = []

    def sensor(k):
        return dict(
            id="read_" + k,
            internal=True,
            **({} if k in ("contact", "motion") else {"filters": [{"timeout": "15s"}]}),
        )

    for k, a in sorted(s["addresses"].items()):
        entry = dict(address=a, update_interval="5s")
        if k == "bme":
            entry.update(platform="bme280_i2c", **{key: sensor(key) for key in c.READS[k]})
        if k == "lux":
            entry.update(platform="bh1750", **sensor("lux"))
        if k == "power":
            entry.update(
                platform="ina219",
                power=sensor("power"),
                current=sensor("current"),
                shunt_resistance="0.1 ohm",
                max_voltage="26V",
                max_current="3.2A",
            )
        sensors.append(entry)
    if sensors:
        out["sensor"] = sensors
    binary = []
    if "motion" in parts:
        binary.append(dict(platform="gpio", pin=pins["motion"], **sensor("motion")))
    if outputs:
        binary.append(
            dict(
                platform="gpio",
                pin=dict(number=pins["guard"], mode="INPUT_PULLUP", inverted=True),
                **sensor("contact"),
            )
        )
    if binary:
        out["binary_sensor"] = binary
    globals_list = []

    def glob(name, kind="uint32_t", v="0"):
        globals_list.append(dict(id=name, type=kind, restore_value=False, initial_value=v))

    for k in ("nonce_b1", "confirmed_b1", "stamp_b1", "lease_b1"):
        glob(k)
    glob("safe_b1", "bool", "false")
    levels = []
    for k in outputs:
        glob("pct_" + k, "int")
        levels.append(
            dict(
                platform="gpio" if k == "signal" else ("ledc" if chip == "esp32" else "esp8266_pwm"),
                id="out_" + k,
                pin=pins[k],
            )
        )
    if levels:
        out["output"] = levels
    out["globals"] = globals_list
    # Guard locally and independently of the hub, including lease expiry across millis() wrap.
    ok = ["id(wire_bus).is_connected()"]
    if parts == ["ir"]:
        ok.extend(["!id(ir_rx).is_failed()", "!id(ir_tx).is_failed()"])
    if outputs:
        ok += ["id(read_contact).has_state()", "id(read_contact).state"]
    vals = []
    for k in c.measures(s):
        var = f"id(read_{k})"
        if k == "motion":
            vals.append(
                f'if ({var}.has_state()) v["motion"]=int({var}.state); else v["motion"]=nullptr;'
            )
            continue
        low, high, _ = c.MEASURES[k]
        ok.append(
            f"({var}.has_state() && std::isfinite({var}.state) && {var}.state >= {low} && {var}.state <= {high})"
        )
        vals.append(f'if (std::isfinite({var}.state)) v["{k}"]={var}.state; else v["{k}"]=nullptr;')
    if "bme" in parts:
        ok.append(f"id(read_temperature).state < {s['thermal']}")
    if "power" in parts:
        ok.append(f"id(read_current).state * 1000 < {s['amps']}")
    reset = " ".join(f"id(pct_{k})=0;" for k in outputs)
    apply = " ".join(
        f"id(out_{k}).set_level(id(pct_{k})/100.0f);"
        if k != "signal"
        else "if (id(pct_signal)) id(out_signal).turn_on(); else id(out_signal).turn_off();"
        for k in outputs
    )
    safety = (
        "id(safe_b1)="
        + " && ".join(ok)
        + ";\n"
        + """
if (!id(safe_b1)) id(nonce_b1)=0;
if (!id(safe_b1) || uint32_t(millis()-id(lease_b1)) >= 15000U) {
"""
        + reset
        + "\n}\n"
        + apply
    )
    if outputs:
        command = [
            'if (!x["n"].is<uint32_t>() || !x["seq"].is<uint32_t>()) return;',
            'const uint32_t challenge=x["n"].as<uint32_t>();',
            "if (challenge==0) { " + reset + " id(nonce_b1)=0; id(confirmed_b1)=0; return; }",
            "if (challenge!=id(nonce_b1) || uint32_t(millis()-id(stamp_b1))>6000U || !id(safe_b1)) return;",
            f'if (!x["version"].is<const char *>() || strcmp(x["version"].as<const char *>(),"{version}") != 0) return;',
        ]
        for k in outputs:
            command.append(
                f'if (!x["{k}"].is<int>() || x["{k}"].as<int>()<0 || x["{k}"].as<int>()>{s["maximum"] if k != "signal" else 100}) return;'
            )
            if k == "signal":
                command.append('if (x["signal"].as<int>()!=0 && x["signal"].as<int>()!=100) return;')
        command += ['id(nonce_b1)=0; id(confirmed_b1)=x["seq"].as<uint32_t>(); id(lease_b1)=millis();']
        command += [f'id(pct_{k})=x["{k}"].as<int>();' for k in outputs]
        mqtt["on_json_message"] = [
            dict(topic=base + "/cmd", qos=0, then=[{"lambda": "\n".join(command)}])
        ]
    publish = [
        "id(stamp_b1)=millis(); id(nonce_b1)=random_uint32() | 1U;",
        f'root["version"]="{version}";',
        'root["n"]=id(nonce_b1); root["ack"]=id(confirmed_b1); root["guard"]=id(safe_b1);',
        'auto v=root["values"].to<JsonObject>();',
        *vals,
        'auto l=root["levels"].to<JsonObject>();',
        *(f'l["{k}"]=id(pct_{k});' for k in outputs),
    ]
    out["interval"] = [
        dict(interval="100ms", then=[{"lambda": safety}]),
        dict(
            interval="4s",
            then=[
                {
                    "mqtt.publish_json": dict(
                        topic=base + "/state", retain=False, qos=0, payload="\n".join(publish)
                    )
                }
            ],
        ),
    ]
    if parts == ["ir"]:
        from .ir_firmware import attach
        attach(out, pins, base, version, gateway="gateway" in s)
    if "gateway" in s:
        out["esphome"].update(includes=["znp_bridge.h"], on_boot={
            "priority": -100, "then": [{"lambda": f'b1_znp::begin("{addr}", {c.ZNP_PORT});'}]})
        out["mdns"] = dict(services=[dict(service="_b1-znp", protocol="_tcp", port=c.ZNP_PORT,
                                          txt=dict(mac=device[4:], radio_type="zstack", version="1"))])
        out["mqtt"]["reboot_timeout"] = "0s"
        out["interval"][1]["then"][0]["mqtt.publish_json"]["payload"] += """
b1_znp::heartbeat(id(nonce_b1));
auto znp = root["znp"].to<JsonObject>();
znp["mode"] = b1_znp::mode.load();
znp["rx"] = b1_znp::received.load();
znp["tx"] = b1_znp::sent.load();
znp["errors"] = b1_znp::errors.load();
"""
    return out
