"""Fixed optical transceivers. No user-provided pins, templates or network endpoints."""

# Timings on the wire are signed microseconds, beginning and ending with a mark.
# The same limits are applied by the broker and on the board, before RMT fires.
CHECK = """
if (wave.size() < 7 || wave.size() > 301 || wave.size() % 2 == 0) return;
uint32_t total = 0, lit = 0;
for (size_t i = 0; i < wave.size(); ++i) {
  const int32_t t = wave[i];
  if (i % 2 == 0) {
    if (t < 80 || t > 12000) return;
    lit += t;
    total += t;
  } else {
    if (t > -80 || t < -55000) return;
    total += -t;
  }
}
if (total > 300000 || lit > 120000) return;
"""


def attach(out, pins, base, version, *, gateway=False):
    """Reuse the signed node image, TLS, per-device ACL and live challenge."""
    for name in ("ir_ticket", "ir_start", "ir_nonce", "ir_last", "ir_previous"):
        out["globals"].append(dict(id=name, type="uint32_t", initial_value="0", restore_value=False))
    out["remote_transmitter"] = dict(id="ir_tx", pin=pins["tx"], carrier_duty_percent="33%", non_blocking=True)
    out["remote_receiver"] = dict(
        id="ir_rx", pin=dict(number=pins["rx"], inverted=True, mode="INPUT_PULLUP"),
        # Preserve a second frame after the inter-frame gap (e.g. Pioneer).
        clock_resolution=500000, idle="55ms", filter="60us", receive_symbols=192,
        on_raw={"then": [{"lambda": """
if (!id(ir_ticket) || uint32_t(millis()-id(ir_start)) > 12000U ||
    !id(wire_bus).is_connected() || x.size() > 302) return;
auto wave = x;
if (!wave.empty() && wave.back() < 0) wave.pop_back();
""" + CHECK + f"""
id(wire_bus).publish_json("{base}/ir", [&](JsonObject root) {{
  root["seq"] = id(ir_ticket);
  root["n"] = id(ir_nonce);
  auto data = root["raw"].to<JsonArray>();
  for (auto v : wave) data.add(v);
}});
id(ir_ticket) = 0;
"""}]})
    stop = "b1_znp::stop();" if gateway else ""
    renew = f"""
if (x["znp"].is<uint32_t>()) {{
  if (id(wire_bus).is_connected() && x["version"].is<const char *>() &&
      !strcmp(x["version"].as<const char *>(), "{version}"))
    b1_znp::renew(x["znp"].as<uint32_t>());
  return;
}}
""" if gateway else ""
    out["mqtt"]["on_disconnect"] = [{"lambda": "id(ir_ticket)=0; id(nonce_b1)=0; id(ir_previous)=0;" + stop}]
    out["mqtt"]["on_json_message"] = [dict(topic=base + "/cmd", qos=0, then=[{"lambda": f"""
{renew}
if (!x["n"].is<uint32_t>() || !x["seq"].is<uint32_t>()) return;
const uint32_t n=x["n"].as<uint32_t>(), seq=x["seq"].as<uint32_t>();
if (!n) {{ {stop} id(ir_ticket)=0; id(nonce_b1)=0; id(ir_previous)=0; return; }}
if (!seq || (n!=id(nonce_b1) && n!=id(ir_previous)) || uint32_t(millis()-id(stamp_b1))>2000U ||
    !id(safe_b1) || !id(wire_bus).is_connected() ||
    !x["version"].is<const char *>() || strcmp(x["version"].as<const char *>(),"{version}")) return;
if (id(ir_ticket) && uint32_t(millis()-id(ir_start))<=12000U) return;
id(nonce_b1)=0; id(ir_previous)=0;
if (x["learn"].is<bool>() && x["learn"].as<bool>()) {{
  id(ir_ticket)=seq; id(ir_start)=millis(); id(ir_nonce)=n;
  return;
}}
if (!x["raw"].is<JsonArrayConst>() || !x["khz"].is<int>() || id(ir_tx).is_failed() ||
    uint32_t(millis()-id(ir_last))<500U) return;
int hz=x["khz"].as<int>();
if (hz!=36 && hz!=38 && hz!=40 && hz!=56) return;
auto data=x["raw"].as<JsonArrayConst>();
if (data.size()>301) return;
std::vector<int32_t> wave;
wave.reserve(data.size());
for (auto v : data) {{
  if (!v.is<int32_t>()) return;
  wave.push_back(v.as<int32_t>());
}}
""" + CHECK + f"""
id(ir_last)=millis();
auto call=id(ir_tx).transmit();
call.get_data()->set_carrier_frequency(hz * 1000);
call.get_data()->set_data(wave);
call.perform();
id(wire_bus).publish_json("{base}/ir", [&](JsonObject root) {{
  root["seq"]=seq; root["n"]=n;
}});
"""}])]
    # Accept an in-flight packet on the heartbeat boundary. Both challenges
    # are consumed together. Never retain a capture across disconnect or wrap.
    out["interval"][0]["then"][0]["lambda"] += """
if (!id(safe_b1)) id(ir_previous)=0;
if (!id(safe_b1) || uint32_t(millis()-id(ir_start))>12000U) id(ir_ticket)=0;
"""
    pub = out["interval"][1]["then"][0]["mqtt.publish_json"]
    pub["payload"] = "id(ir_previous)=id(nonce_b1);\n" + pub["payload"]
    out["interval"][1]["interval"] = "1s"
