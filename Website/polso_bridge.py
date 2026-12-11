#!/usr/bin/env python3
"""PolSo live bridge: STM32 serial port  ->  PolSo-19 website (Live pages).

Reads the text the PolSo v1.2 firmware prints on the ST-LINK COM port, turns every
decision window into a telemetry packet (schema v1, website/src/live/telemetry.schema.json)
and pushes it to the browser over Server-Sent Events. It also serves the website itself,
so ONE program does everything:

    python polso_bridge.py --port COM4                       # real board
    python polso_bridge.py --replay replay_samples/x.txt     # play a recorded session, no board needed

The firmware is not changed. The only byte the bridge ever sends to the board is 'g'
(turns the raw data lines on, exactly like PolSo Studio does).

Only ONE program can own the COM port: close PuTTY and PolSo Studio first.
Uses the Python standard library; the real-board mode needs pyserial (pip install pyserial).
"""
import argparse
import collections
import datetime as dt
import importlib.util
import json
import os
import queue
import re
import statistics
import sys
import threading
import time
import webbrowser
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, "website")

D_COLS = ["board_ms", "step", "heat_c", "gas_r_ohm", "gas_valid", "t_c", "rh_pct",
          "p_hpa", "pm1_atm", "pm25_atm", "pm10_atm", "pm1_cf1", "pm25_cf1",
          "pm10_cf1", "n03", "n05", "n10", "n25", "n50", "n100",
          "pms_age_ms", "pms_good", "pms_bad", "mq_raw", "mq_mv", "mq_ok"]

# board label -> telemetry category
CATEGORY = {"VEHICLE": "vehicle_exhaust", "BIOMASS": "biomass_burning", "DUST": "dust",
            "OTHERS": "others", "INDUSTRIAL": "industrial", "CLEAN": "background",
            "UNCERTAIN": "uncertain", "UNKNOWN": "unknown", "MIXED": "mixed",
            "WARMING": "warmup", "SENSOR-FAULT": "fault"}
SAMPLE_CATEGORIES = {"vehicle_exhaust", "biomass_burning", "dust", "others", "industrial",
                     "background", "uncertain", "unknown", "mixed"}

RE_TS = re.compile(r"^(\d{4}-\d\d-\d\dT[\d:.]+)\s+(.*)$")          # raw.txt lines carry a PC timestamp
RE_SRC = re.compile(r"^\[t=(\d+)s\]\s+SOURCE:\s+([A-Z\-]+)(?:\s+(\d+)%)?")
RE_SHARES = re.compile(r"shares dust (\d+)% comb (\d+)% diesel (\d+)%")
RE_PM5 = re.compile(r"PM2\.5\s+(\S+)")
RE_10MIN = re.compile(r"10-min:\s+([A-Z\-]+)")
RE_STATE = re.compile(r"^\[t=(\d+)s\]\s+(WARMING|SENSOR-FAULT)")
RE_WARM = re.compile(r">>\s+WARMING\s+(\d+)/(\d+)")
RE_BASE = re.compile(r">>\s+BASELINE\s+(\d+)/(\d+)")
RE_BOOT = re.compile(r">>\s+PolSo\s+(v[\d.]+)")
RE_EVERY = re.compile(r"a decision every (\d+) s")           # v1.2: 30 s, v1.2.1: 5 s
RE_MQCLEAN = re.compile(r"MQ clean (\d+) mV")
HEARTBEAT_S = 15.0


def utc_iso(t=None):
    d = dt.datetime.fromtimestamp(time.time() if t is None else t, dt.timezone.utc)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"


def parse_d(line):
    """'D,...' data line -> dict (same format as PolSo Studio). None if it is not one."""
    p = line.split(",")
    if len(p) != 27 or p[0] != "D":
        return None
    try:
        v = [int(x) for x in p[1:]]
    except ValueError:
        return None
    row = dict(zip(D_COLS, v))
    row["t_c"], row["rh_pct"], row["p_hpa"] = v[5] / 100.0, v[6] / 100.0, v[7] / 100.0
    return row


# --------------------------------------------------------------------------------------
class Hub:
    """Keeps the latest packets and fans events out to every connected browser."""

    def __init__(self, backlog=60):
        self.lock = threading.Lock()
        self.clients = set()
        self.packets = collections.deque(maxlen=backlog)      # (event id, json text)
        self.status = {"state": "starting", "text": "Starting…"}
        self.next_id = 1
        self.n_packets = 0

    def publish_packet(self, packet):
        with self.lock:
            eid = self.next_id
            self.next_id += 1
            text = json.dumps(packet, separators=(",", ":"))
            self.packets.append((eid, text))
            self.n_packets += 1
            for q in list(self.clients):
                q.put(("packet", eid, text))

    def publish_status(self, state, text, **extra):
        with self.lock:
            self.status = dict(extra, state=state, text=text, at=round(time.time(), 3))
            msg = json.dumps(self.status, separators=(",", ":"))
            for q in list(self.clients):
                q.put(("status", None, msg))

    def subscribe(self, last_event_id=0):
        q = queue.Queue()
        with self.lock:
            backlog = [("packet", eid, text) for eid, text in self.packets if eid > last_event_id]
            status = json.dumps(self.status, separators=(",", ":"))
            self.clients.add(q)
        return q, backlog, status

    def unsubscribe(self, q):
        with self.lock:
            self.clients.discard(q)


# --------------------------------------------------------------------------------------
class Translator:
    """Board text lines in -> telemetry packets out. Used by both the serial and replay modes."""

    def __init__(self, hub, device_id, site=None, replay=False, fw_version=None):
        self.hub, self.device_id, self.site = hub, device_id, site        # site = (lat, lon) or None
        self.replay = replay
        self.fw_version = fw_version
        self.boot_n = 0
        self.boot_id = None
        self.seq = 0
        self.prev_ms = None
        self.since = []                       # D rows since the last decision
        self.window = collections.deque(maxlen=60)
        self.phase = "starting"
        self.last_attr = None
        self.last_packet_at = 0.0
        self.last_d_at = 0.0
        self.n_decisions = 0
        self.decision_s = 30          # updated from the board's "a decision every N s" line
        self.mq_clean_mv = None       # from ">> baseline learned (MQ clean N mV)"
        self.new_boot("bridge start")

    # ---- boots ------------------------------------------------------------------
    def new_boot(self, why):
        self.boot_n += 1
        self.boot_id = f"BOOT-{dt.datetime.now(dt.timezone.utc):%Y%m%d%H%M%S}-{self.boot_n}"
        self.seq = 0
        self.prev_ms = None
        self.since.clear()
        self.window.clear()
        self.last_attr = None
        self.phase = "starting"
        self.mq_clean_mv = None
        if self.boot_n > 1:
            print(f"[bridge] board restart detected ({why}); new boot id {self.boot_id}", flush=True)

    # ---- one line from the board --------------------------------------------------
    def feed(self, line, now=None):
        now = time.time() if now is None else now
        line = line.strip()
        if not line:
            return
        m = RE_TS.match(line)
        if m:
            line = m.group(2)
        row = parse_d(line)
        if row:
            self.on_d(row, now)
            return
        m = RE_BOOT.search(line)
        if m and line.startswith(">>"):
            self.fw_version = m.group(1)
            if self.seq or self.window:                 # a banner after data has flowed = the board rebooted
                self.new_boot("boot message")
            self.hub.publish_status("warming", "Board started · warming up (3 min)")
            return
        m = RE_WARM.search(line)
        if m:
            self.phase = "warming"
            self.hub.publish_status("warming", f"Board warming up {m.group(1)}/{m.group(2)} s", phase="warming", done=int(m.group(1)), total=int(m.group(2)))
            return
        m = RE_BASE.search(line)
        if m:
            self.phase = "baseline"
            self.hub.publish_status("baseline", f"Learning clean-air baseline {m.group(1)}/{m.group(2)} s — keep the air clean", phase="baseline", done=int(m.group(1)), total=int(m.group(2)))
            return
        if line.startswith(">>") and "baseline learned" in line:
            self.phase = "running"
            m = RE_EVERY.search(line)
            if m:
                self.decision_s = int(m.group(1))
            m = RE_MQCLEAN.search(line)
            if m:
                self.mq_clean_mv = float(m.group(1))
            self.hub.publish_status("running", f"Baseline learned · first decision in about 60 s, then one every {self.decision_s} s",
                                    phase="running", every_s=self.decision_s, first=True, mq_clean_mv=self.mq_clean_mv)
            return
        m = RE_SRC.match(line)
        if m:
            self.on_decision(m, line, now)
            return
        m = RE_STATE.match(line)
        if m:
            self.on_state(m.group(2), now)

    # ---- raw data lines ---------------------------------------------------------------
    def on_d(self, row, now):
        if self.prev_ms is not None and row["board_ms"] + 2000 < self.prev_ms:
            self.new_boot("board clock went backwards")
        self.prev_ms = row["board_ms"]
        self.since.append(row)
        self.window.append(row)
        self.last_d_at = now
        if now - self.last_packet_at >= HEARTBEAT_S and self.window:
            self.emit(now, None, complete=False)

    # ---- decisions --------------------------------------------------------------------
    def on_decision(self, m, line, now):
        t_s, label, pct = int(m.group(1)), m.group(2), m.group(3)
        cat = CATEGORY.get(label)
        if cat is None:
            return
        self.phase = "running"
        attr = {"category": cat, "confidence": (int(pct) / 100.0) if pct is not None else None,
                "modelVersion": f"PolSo {self.fw_version}" if self.fw_version else "PolSo firmware"}
        if cat not in ("warmup", "fault"):
            self.last_attr = attr
        info = {"t_s": t_s, "label": label}
        sh = RE_SHARES.search(line)
        if sh:
            info["shares"] = [int(sh.group(1)), int(sh.group(2)), int(sh.group(3))]
        pm5 = RE_PM5.search(line)
        if pm5:
            info["pm25_board"] = pm5.group(1)
        t10 = RE_10MIN.search(line)
        if t10:
            info["ten_min"] = t10.group(1)
        self.n_decisions += 1
        self.emit(now, attr, complete=cat in SAMPLE_CATEGORIES, sample_id=f"{self.boot_id}-t{t_s}", info=info)
        self.since = []
        self.hub.publish_status("running", f"{label}" + (f" {pct}%" if pct else "") +
                                (f" · 10-min {info['ten_min']}" if "ten_min" in info else ""),
                                phase="running", label=label, confidence=pct, every_s=self.decision_s, t_s=t_s,
                                mq_clean_mv=self.mq_clean_mv, **{k: v for k, v in info.items() if k in ("shares", "ten_min", "pm25_board")})

    def on_state(self, what, now):
        cat = CATEGORY[what]
        self.emit(now, {"category": cat, "confidence": None,
                        "modelVersion": f"PolSo {self.fw_version}" if self.fw_version else "PolSo firmware"}, complete=False)
        self.hub.publish_status("warming" if what == "WARMING" else "fault", "Board: " + what.lower().replace("-", " "))

    # ---- packet builder -----------------------------------------------------------------
    def emit(self, now, attr, complete, sample_id=None, info=None):
        # a decision describes the board's last 60 s window, so its sample uses those 60 s of rows;
        # in-between heartbeats show the last 15 s
        rows = list(self.window) if complete else list(self.window)[-15:]
        if not rows:
            return
        last = rows[-1]
        valid = [r for r in rows if r["gas_valid"] and r["gas_r_ohm"] > 0]

        def mean(key):
            vals = [r[key] for r in rows]
            return round(sum(vals) / len(vals), 2) if vals else None

        pms_ok = last["pms_good"] > 0 and last["pms_age_ms"] < 5000
        bme_ok = len(valid) >= max(1, len(rows) // 2)
        steps = {r["step"] for r in rows}
        pm = ({"pm1UgM3": mean("pm1_atm"), "pm25UgM3": mean("pm25_atm"), "pm10UgM3": mean("pm10_atm")}
              if pms_ok else {"pm1UgM3": None, "pm25UgM3": None, "pm10UgM3": None})
        mq_rows = [r for r in rows if r["mq_ok"] and r["mq_mv"] > 0]
        mq_mv = round(sum(r["mq_mv"] for r in mq_rows) / len(mq_rows), 1) if mq_rows else None
        mq = {"outputMv": mq_mv, "cleanAirMv": self.mq_clean_mv,
              "ratioToCleanAir": round(mq_mv / self.mq_clean_mv, 3) if (mq_mv and self.mq_clean_mv) else None,
              "status": "ok" if mq_rows else "fault",
              "phase": {"warming": "heating", "baseline": "baseline", "running": "running"}.get(self.phase, "unknown")}
        ts = utc_iso(now)
        if self.site:
            gps = {"fixValid": True, "fixStatus": "unknown", "latitudeDeg": self.site[0], "longitudeDeg": self.site[1],
                   "timestamp": ts, "horizontalAccuracyM": None, "hdop": None, "satellites": None}
        else:
            gps = {"fixValid": False, "fixStatus": "no_fix", "latitudeDeg": None, "longitudeDeg": None,
                   "timestamp": None, "horizontalAccuracyM": None, "hdop": None, "satellites": None}
        if attr is None:
            attr = self.last_attr if self.phase == "running" else (
                {"category": "warmup", "confidence": None, "modelVersion": None} if self.phase in ("warming", "baseline", "starting") else None)
        complete = bool(complete and pm["pm1UgM3"] is not None)
        self.seq += 1
        packet = {
            "schemaVersion": 1, "deviceId": self.device_id, "bootId": self.boot_id, "sequence": self.seq,
            "timestamp": ts, "provenance": "TEST_FIXTURE" if self.replay else "LIVE_MEASURED",
            "firmware": {"version": self.fw_version, "status": "ok"},
            "health": {"controller": "ok", "pms7003": "ok" if pms_ok else "fault", "bme688": "ok" if bme_ok else "fault",
                       "gps": "unknown", "packetIntegrity": "ok", "mq": mq["status"]},
            "pm": pm,
            "bme688": {"gasResistanceOhm": float(statistics.median(r["gas_r_ohm"] for r in valid)) if valid else None,
                       "temperatureC": mean("t_c"), "relativeHumidityPct": mean("rh_pct"), "pressureHpa": mean("p_hpa"),
                       "heaterCycleStatus": "ok" if len(steps) >= 8 or not complete else "unknown", "calibrationStatus": "uncalibrated"},
            "mq": mq,
            "gps": gps,
            "observation": ({"complete": True, "sampleId": sample_id, "windowStart": utc_iso(now - 60), "windowEnd": ts}
                            if complete else {"complete": False, "sampleId": None, "windowStart": None, "windowEnd": None}),
            "attribution": attr,
        }
        # values that fall outside what the website accepts are sent as null, never clipped
        b = packet["bme688"]
        if b["temperatureC"] is not None and not -80 <= b["temperatureC"] <= 100: b["temperatureC"] = None
        if b["relativeHumidityPct"] is not None and not 0 <= b["relativeHumidityPct"] <= 100: b["relativeHumidityPct"] = None
        if b["pressureHpa"] is not None and not 300 <= b["pressureHpa"] <= 1200: b["pressureHpa"] = None
        self.last_packet_at = now
        self.hub.publish_packet(packet)


# --------------------------------------------------------------------------------------
class SerialReader(threading.Thread):
    def __init__(self, port, translator, hub, log_path):
        super().__init__(daemon=True)
        self.port, self.tr, self.hub, self.log_path = port, translator, hub, log_path
        self.stop = False

    def run(self):
        try:
            import serial
        except ImportError:
            self.hub.publish_status("error", "pyserial is missing: run  pip install pyserial")
            print("[bridge] ERROR: pyserial is not installed.  Run:  python -m pip install pyserial", flush=True)
            return
        log = open(self.log_path, "w", encoding="utf-8", newline="") if self.log_path else None
        while not self.stop:
            try:
                ser = serial.Serial(self.port, 115200, timeout=0.2)
            except Exception as e:
                msg = f"Cannot open {self.port}: {e}. Close PuTTY / PolSo Studio (only one program can use the port)."
                self.hub.publish_status("error", msg)
                print(f"[bridge] {msg}", flush=True)
                time.sleep(3)
                continue
            print(f"[bridge] {self.port} open. Waiting for the board…", flush=True)
            self.hub.publish_status("no-data", f"{self.port} open · waiting for the board")
            buf, last_data, last_g, log_on = b"", time.time(), 0.0, None
            try:
                while not self.stop:
                    chunk = ser.read(512)
                    now = time.time()
                    if chunk:
                        buf += chunk
                        while b"\n" in buf:
                            ln, buf = buf.split(b"\n", 1)
                            line = ln.decode("ascii", "replace").strip()
                            if not line:
                                continue
                            if log:
                                log.write(f"{dt.datetime.now().isoformat(timespec='milliseconds')} {line}\r\n")
                            if line.startswith("D,"):
                                last_data, log_on = now, True
                            elif "DATA LOG on" in line:
                                log_on = True
                            elif "DATA LOG off" in line:
                                log_on = False
                            self.tr.feed(line, now)
                        if log:
                            log.flush()
                    # 'g' toggles the raw data lines; only send it when none are arriving
                    if now - last_data > 6 and now - last_g > 8:
                        ser.write(b"g")
                        last_g = now
                        print("[bridge] no data lines yet -> sent 'g' (data log on)", flush=True)
                        self.hub.publish_status("no-data", "Asking the board for data lines…")
            except Exception as e:
                self.hub.publish_status("error", f"Serial error: {e}. Retrying…")
                print(f"[bridge] serial error: {e}", flush=True)
            finally:
                try:
                    ser.close()
                except Exception:
                    pass
            time.sleep(2)


class ReplayReader(threading.Thread):
    """Plays a recorded raw.txt (from PolSo Studio) as if the board were connected."""

    def __init__(self, path, translator, hub, speed, loop):
        super().__init__(daemon=True)
        self.path, self.tr, self.hub, self.speed, self.loop = path, translator, hub, max(0.1, speed), loop

    def run(self):
        while True:
            self.hub.publish_status("replay", f"REPLAY of {os.path.basename(os.path.dirname(self.path)) or self.path} · recorded data, not live", phase="replay")
            prev = None
            with open(self.path, encoding="utf-8", errors="replace") as f:
                for raw in f:
                    m = RE_TS.match(raw.strip())
                    if m:
                        try:
                            t = dt.datetime.fromisoformat(m.group(1)).timestamp()
                        except ValueError:
                            t = None
                        if t is not None and prev is not None and t > prev:
                            time.sleep(min(t - prev, 5.0) / self.speed)
                        if t is not None:
                            prev = t
                    self.tr.feed(raw)
            if not self.loop:
                self.hub.publish_status("replay", "Replay finished")
                return
            self.tr.new_boot("replay loop")


# --------------------------------------------------------------------------------------
def load_site_handler():
    spec = importlib.util.spec_from_file_location("polso_site_server", os.path.join(SITE, "server.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.WebsiteHandler


def make_handler(hub, info):
    Base = load_site_handler()

    class Handler(Base):
        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/api/bridge":
                body = json.dumps(info).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/api/stream":
                return self.stream()
            return super().do_GET()

        def stream(self):
            try:
                last = int(self.headers.get("Last-Event-ID") or 0)
            except ValueError:
                last = 0
            q, backlog, status = hub.subscribe(last)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                self.wfile.write(b"retry: 2000\n\n")
                self.wfile.write(f"event: status\ndata: {status}\n\n".encode())
                for kind, eid, text in backlog:
                    self.wfile.write(f"id: {eid}\nevent: {kind}\ndata: {text}\n\n".encode())
                self.wfile.flush()
                while True:
                    try:
                        kind, eid, text = q.get(timeout=15)
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        continue
                    head = f"id: {eid}\n" if eid else ""
                    self.wfile.write(f"{head}event: {kind}\ndata: {text}\n\n".encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                hub.unsubscribe(q)

        def log_message(self, fmt, *args):          # keep the console readable: skip the SSE/asset noise
            if "/api/" in (args[0] if args else ""):
                return
            super().log_message(fmt, *args)

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True


def main():
    ap = argparse.ArgumentParser(description="PolSo live bridge: board serial port -> PolSo-19 website")
    ap.add_argument("--port", default="COM4", help="serial port of the board (default COM4)")
    ap.add_argument("--http-port", type=int, default=8768, help="website port (default 8768)")
    ap.add_argument("--lat", type=float, help="fixed site latitude (optional; this node has no GPS)")
    ap.add_argument("--lon", type=float, help="fixed site longitude (optional)")
    ap.add_argument("--device-id", default="POLSO-NUCLEO-G474RE")
    ap.add_argument("--replay", metavar="RAW_TXT", help="play a recorded raw.txt instead of opening the board")
    ap.add_argument("--speed", type=float, default=20.0, help="replay speed factor (default 20x)")
    ap.add_argument("--loop", action="store_true", help="repeat the replay")
    ap.add_argument("--log-dir", default=os.path.join(HERE, "bridge_logs"), help="where the raw board text is saved")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--list-ports", action="store_true")
    a = ap.parse_args()

    if a.list_ports:
        try:
            from serial.tools import list_ports
            for p in list_ports.comports():
                print(p.device, "-", p.description)
        except ImportError:
            print("pyserial is not installed:  python -m pip install pyserial")
        return
    if (a.lat is None) != (a.lon is None):
        ap.error("give both --lat and --lon, or neither")
    site = (a.lat, a.lon) if a.lat is not None else None
    if site and not (-90 <= site[0] <= 90 and -180 <= site[1] <= 180):
        ap.error("latitude/longitude out of range")
    if not os.path.isfile(os.path.join(SITE, "index.html")):
        sys.exit(f"website folder not found next to this script: {SITE}")

    hub = Hub()
    tr = Translator(hub, a.device_id, site=site, replay=bool(a.replay))
    info = {"bridge": "polso_bridge", "version": 1, "mode": "replay" if a.replay else "serial",
            "port": None if a.replay else a.port, "positionOptional": True,
            "fixedSite": site is not None, "replay": bool(a.replay),
            "speed": a.speed if a.replay else 1.0}
    if a.replay:
        ReplayReader(a.replay, tr, hub, a.speed, a.loop).start()
    else:
        os.makedirs(a.log_dir, exist_ok=True)
        log_path = os.path.join(a.log_dir, f"{dt.datetime.now():%Y%m%d_%H%M%S}_raw.txt")
        print(f"[bridge] saving the board's raw text to {log_path}", flush=True)
        SerialReader(a.port, tr, hub, log_path).start()

    srv = Server(("127.0.0.1", a.http_port), make_handler(hub, info))
    url = f"http://127.0.0.1:{a.http_port}/live/dashboard"
    print(f"[bridge] website + live feed at {url}", flush=True)
    print("[bridge] position: " + (f"fixed site {site[0]}, {site[1]} (not GPS)" if site else "none (this node has no GPS) - samples are listed and charted, not placed on the map"), flush=True)
    print("[bridge] press Ctrl+C to stop", flush=True)
    if not a.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
