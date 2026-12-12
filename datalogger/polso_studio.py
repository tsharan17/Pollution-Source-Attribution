"""
PolSo Studio  -  record PolSo datasets and check their quality
===============================================================
Double-click  PolSo_Studio.bat   (or:  python polso_studio.py)

Menu
  1  Record a new session   (guided: questions -> sensor check -> timers)
  2  Dashboard              (data quality + model training, opens dashboard.html)
  3  What should I record next?
  4  Back up all data        (zip file)
  5  Quit

Data lives in  polso_data/<session>/  : raw.txt, data.csv, meta.json
Reference values (datasheet, WHO/NAAQS, literature) are in standards.json.
Close PuTTY before recording - only one program can use COM4.
"""
import csv
import datetime as dt
import glob
import json
import math
import os
import shutil
import statistics as st
import sys
import threading
import time
import webbrowser
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "polso_data")
STD = json.load(open(os.path.join(HERE, "standards.json"), encoding="utf-8"))
CFG_PATH = os.path.join(HERE, "studio_config.json")

CLASSES = ["clean", "biomass", "traffic", "dust", "industrial",
           "incense", "mosquito_coil", "cooking", "sanitiser", "other"]
CLASS_HELP = {
    "clean": "no source; ventilated room or terrace away from roads (10 min)",
    "biomass": "dry leaves / paper on a metal plate, OUTDOORS, 1-2 m downwind",
    "traffic": "busy road at rush hour, 2-5 m from road (before = quiet spot)",
    "dust": "sweeping a dusty floor / shaking a mat, 1 m",
    "industrial": "ONLY near a real industrial area",
    "incense": "1-2 agarbatti sticks, 1 m",
    "mosquito_coil": "one coil, 1 m",
    "cooking": "tadka / frying, 2 m from stove",
    "sanitiser": "rub hands 30 cm from sensor",
    "other": "anything else - you will type a name",
}
SAFETY = {
    "biomass": "Outdoors only. Bucket of water ready. Never burn plastic. Laptop and cables away from fire.",
    "traffic": "Never run a vehicle in a closed garage. Stay safe from traffic.",
    "dust": "Do not blow powder straight into the sensor.",
    "cooking": "Keep the board away from heat and oil splashes.",
    "sanitiser": "Keep sanitiser away from any flame.",
    "industrial": "Stay on public roads, do not trespass, ventilated area only.",
}
D_COLS = ["board_ms", "step", "heat_c", "gas_r_ohm", "gas_valid", "t_c", "rh_pct",
          "p_hpa", "pm1_atm", "pm25_atm", "pm10_atm", "pm1_cf1", "pm25_cf1",
          "pm10_cf1", "n03", "n05", "n10", "n25", "n50", "n100",
          "pms_age_ms", "pms_good", "pms_bad", "mq_raw", "mq_mv", "mq_ok"]
OUT_COLS = ["pc_time", "session_id", "cls", "state"] + D_COLS

try:
    import msvcrt
except ImportError:
    msvcrt = None
try:
    import winsound
except ImportError:
    winsound = None


# ----------------------------------------------------------------------------
# small helpers
# ----------------------------------------------------------------------------
def beep(n=1):
    for _ in range(n):
        if winsound:
            winsound.Beep(1200, 250)
        else:
            print("\a", end="", flush=True)
        time.sleep(0.1)


def load_cfg():
    try:
        return json.load(open(CFG_PATH, encoding="utf-8"))
    except Exception:
        return {"port": "COM4", "places": [], "who": ""}


def save_cfg(c):
    json.dump(c, open(CFG_PATH, "w", encoding="utf-8"), indent=2)


def ask(prompt, default=""):
    s = input(f"  {prompt}" + (f" [{default}]" if default != "" else "") + ": ").strip()
    return s or default


def choose(prompt, options, default=None):
    for i, o in enumerate(options, 1):
        print(f"   {i:2d}. {o}")
    while True:
        s = ask(prompt, str(default) if default else "")
        if s.isdigit() and 1 <= int(s) <= len(options):
            return int(s) - 1
        print("   type the number from the list")


def parse_d(line):
    p = line.split(",")
    if len(p) != 27 or p[0] != "D":
        return None
    try:
        v = [int(x) for x in p[1:]]
    except ValueError:
        return None
    row = dict(zip(D_COLS, v))
    row["t_c"] = v[5] / 100.0
    row["rh_pct"] = v[6] / 100.0
    row["p_hpa"] = v[7] / 100.0
    return row


def mmss(s):
    s = max(0, int(s))
    return f"{s // 60:02d}:{s % 60:02d}"


# ----------------------------------------------------------------------------
# 1. RECORD
# ----------------------------------------------------------------------------
class Board:
    """Reads COM port in a thread; writes raw.txt + data.csv."""

    def __init__(self, port):
        import serial  # pyserial
        self.ser = serial.Serial(port, 115200, timeout=0.2)
        self.lock = threading.Lock()
        self.rows = []
        self.last = None
        self.last_t = 0
        self.raw_f = None
        self.writer = None
        self.state = "check"
        self.sid = ""
        self.cls = ""
        self.stop = False
        self.msgs = []
        self.port = port
        self.prev_ms = None          # last board_ms seen
        self.restarts = []           # [(pc_time, old_ms, new_ms)] board restarted
        self.want_log = True         # keep the D data lines on
        self.last_g = 0.0
        self.opened = time.time()
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._keep_log_on, daemon=True).start()

    def _keep_log_on(self):
        """If D lines stop (e.g. the board restarted, which turns the data log off), turn them back on."""
        while not self.stop:
            time.sleep(1.0)
            quiet = time.time() - max(self.last_t, self.opened)
            if self.want_log and quiet > 6 and time.time() - self.last_g > 6:
                self.last_g = time.time()
                try:
                    self.send("g")
                except Exception:
                    pass

    def detach_files(self):
        """End of a session: close the files but KEEP the port open (stops Windows cutting USB power)."""
        with self.lock:
            self.writer = None
            for f in ("raw_f", "csv_f"):
                if getattr(self, f, None):
                    getattr(self, f).close()
                    setattr(self, f, None)
            self.rows = []
            self.state = "check"

    def uptime_min(self):
        return self.last["board_ms"] / 60000 if self.last else None

    def attach_files(self, folder, sid, cls):
        self.raw_f = open(os.path.join(folder, "raw.txt"), "w", encoding="utf-8", newline="")
        self.csv_f = open(os.path.join(folder, "data.csv"), "w", encoding="utf-8", newline="")
        self.writer = csv.DictWriter(self.csv_f, fieldnames=OUT_COLS)
        self.writer.writeheader()
        self.sid, self.cls = sid, cls

    def note(self, text):
        now = dt.datetime.now().isoformat(timespec="seconds")
        with self.lock:
            if self.raw_f:
                self.raw_f.write(f"{now} # {text}\r\n")
        return now

    def _run(self):
        buf = b""
        while not self.stop:
            try:
                chunk = self.ser.read(512)
            except Exception as e:
                self.msgs.append(f"SERIAL ERROR: {e}")
                self.stop = True
                break
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                ln, buf = buf.split(b"\n", 1)
                line = ln.decode("ascii", "replace").strip()
                if not line:
                    continue
                now = dt.datetime.now().isoformat(timespec="milliseconds")
                with self.lock:
                    if self.raw_f:
                        self.raw_f.write(f"{now} {line}\r\n")
                    if line.startswith(">> DATA LOG"):
                        if line.endswith("off") and self.want_log:
                            self.last_g = 0.0          # it was on and got toggled off: switch back on
                        continue
                    row = parse_d(line)
                    if row:
                        if self.prev_ms is not None and row["board_ms"] + 2000 < self.prev_ms:
                            self.restarts.append((now, self.prev_ms, row["board_ms"]))
                            if self.raw_f:
                                self.raw_f.write(f"{now} # BOARD RESTARTED (was {self.prev_ms} ms, now {row['board_ms']} ms)\r\n")
                        self.prev_ms = row["board_ms"]
                        self.last, self.last_t = row, time.time()
                        if self.writer and self.state not in ("check", "done"):
                            row = dict(row, pc_time=now, session_id=self.sid,
                                       cls=self.cls, state=self.state)
                            self.writer.writerow(row)
                            self.rows.append(row)
                    elif not line.startswith("D,"):
                        self.msgs = (self.msgs + [line])[-50:]

    def send(self, s):
        self.ser.write(s.encode("ascii", "ignore"))

    def close(self):
        self.stop = True
        time.sleep(0.3)
        for f in ("raw_f", "csv_f"):
            if getattr(self, f, None):
                getattr(self, f).close()
        self.ser.close()


def preflight(b):
    """Make sure D lines flow and all three sensors look healthy."""
    print("\n  Checking the sensors (about 15 s)...")
    t0 = time.time()
    while time.time() - t0 < 4 and b.last is None:
        time.sleep(0.2)
    t1 = time.time()                     # the keep-alive thread turns the data lines on by itself
    while time.time() - t1 < 10 and b.last is None:
        time.sleep(0.2)
    if b.last is None:
        print("  [!!] No data lines from the board.\n"
              "       - Is the PolSo v1.1 firmware flashed?  (PuTTY: press h, look for 'g data-log')\n"
              "       - Is PuTTY closed?  Is the USB cable in?")
        return False
    seen = []
    t1 = time.time()
    while time.time() - t1 < 11:
        if b.last and (not seen or b.last is not seen[-1]):
            seen.append(b.last)
        time.sleep(0.2)
    r = b.last
    ok = True
    print()
    def line(good, text):
        nonlocal ok
        ok = ok and good
        print(f"   [{'OK' if good else '!!'}] {text}")
    line(r["pms_age_ms"] < 3000, f"PMS7003 particles: PM2.5 = {r['pm25_atm']} ug/m3")
    valid = sum(x["gas_valid"] for x in seen) / max(1, len(seen))
    line(valid >= 0.8, f"BME688 gas: {valid:.0%} of heater steps valid, R = {r['gas_r_ohm']/1000:.1f} kOhm")
    line(r["mq_ok"] == 1, f"MQ gas sensor: {r['mq_mv']} mV")
    up_min = r["board_ms"] / 60000
    need = STD["protocol_minutes"]["warmup_needed_min"]
    if up_min < need:
        print(f"   [..] Board has been on {up_min:.0f} min. Sensors settle after {need} min "
              f"- wait {need - up_min:.0f} more min for best data (you may still continue).")
        if up_min < 5:
            print("        This counts from the board's last RESTART, not from plugging in. If the cable was in\n"
                  "        longer, the laptop cut USB power (USB power saving / on battery) and the sensors cooled.\n"
                  "        Keep PolSo Studio open between sessions: it now holds the port open so this can't happen.")
    if b.restarts:
        print(f"   [!!] The board restarted {len(b.restarts)} time(s) since Studio opened the port "
              "(power cut). Check the USB cable / charger.")
    rh = r["rh_pct"]
    if rh > STD["session_quality"]["rh_high"]:
        print(f"   [..] Humidity {rh:.0f}% is high: PM readings will be inflated. Add a note.")
    print(f"   T = {r['t_c']:.1f} C (board, self-heated)  RH = {rh:.0f}%")
    return ok


def record():
    try:
        import serial  # noqa
    except ImportError:
        print("\n  pyserial is missing. In Anaconda Prompt run:   pip install pyserial")
        return
    cfg = load_cfg()
    print("\n=== NEW SESSION ===  (Ctrl+C to cancel)\n")
    print("  What are you recording?")
    ci = choose("number", [f"{c:14s} - {CLASS_HELP[c]}" for c in CLASSES])
    cls = CLASSES[ci]
    if cls == "other":
        cls = "other:" + ask("name it (e.g. soldering, mixed_incense_cooking)", "unnamed").replace(" ", "_")
    print()
    if cfg["places"]:
        print("  Where?  (pick or type 0 for a new place)")
        for i, p in enumerate(cfg["places"], 1):
            print(f"   {i:2d}. {p}")
        s = ask("number", "0")
        place = cfg["places"][int(s) - 1] if s.isdigit() and 0 < int(s) <= len(cfg["places"]) else ""
    else:
        place = ""
    if not place:
        place = ask("new place name (e.g. bedroom, terrace, main_gate_road)", "room").replace(" ", "_")
        cfg["places"].append(place)
    env = "outdoor" if ask("indoor or outdoor? (i/o)", "i").lower().startswith("o") else "indoor"
    dist = ask("distance source -> sensor in metres", "0" if cls == "clean" else "1")
    detail = ask("what exactly (e.g. 2 agarbatti, dry neem leaves)", "")
    vent = ask("windows / door / fan (e.g. window open, fan off)", "")
    cfg["who"] = ask("your initials", cfg.get("who") or "ST")
    cfg["port"] = ask("COM port", cfg.get("port", "COM4"))
    save_cfg(cfg)
    if cls.split(":")[0] in SAFETY:
        print(f"\n  SAFETY: {SAFETY[cls.split(':')[0]]}")

    b = get_board(cfg["port"])
    if b is None:
        return
    n_restart0 = len(b.restarts)
    try:
        if not preflight(b):
            if ask("\n  Problems found. Record anyway? (y/n)", "n").lower() != "y":
                b.detach_files(); return
        background_check(b, cls)
        input("\n  Everything ready? Press Enter to START the session... ")
        start = dt.datetime.now()
        sid = f"{start:%Y%m%d_%H%M%S}_{cls.replace(':', '-')}_{place}"
        folder = os.path.join(DATA, sid)
        os.makedirs(folder, exist_ok=True)
        meta = dict(session_id=sid, cls=cls, place=place, env=env, distance_m=dist,
                    detail=detail, ventilation=vent, recorded_by=cfg["who"],
                    start_pc=start.isoformat(timespec="seconds"), port=cfg["port"],
                    board_uptime_min=round(b.last["board_ms"] / 60000, 1),
                    firmware="PolSo v1.1 D-line", events=[])
        b.attach_files(folder, sid, cls)
        run_protocol(b, cls, meta)
    except KeyboardInterrupt:
        print("\n  cancelled")
        meta = locals().get("meta")
    finally:
        rows = len(b.rows)
        b.detach_files()
        if b.stop:                       # serial error: drop it, reopen next time
            close_board()
    if not meta:
        return
    if len(b.restarts) > n_restart0:
        meta["board_restarts"] = [dict(pc_time=t, from_ms=a, to_ms=c) for t, a, c in b.restarts[n_restart0:]]
    meta["end_pc"] = dt.datetime.now().isoformat(timespec="seconds")
    meta["rows"] = rows
    json.dump(meta, open(os.path.join(folder, "meta.json"), "w", encoding="utf-8"), indent=2)
    print(f"\n  Saved {rows} rows ({rows / 60:.1f} min) to polso_data/{sid}")
    s = analyse_session(folder)
    print_session_verdict(s)


# ----------------------------------------------------------------------------
# LIVE CHECKS: is the data I'm recording right now correct?  (every 5 s)
# ----------------------------------------------------------------------------
WHY = {
    "nodata":   "No data from the board for 5 s. Check the USB cable; the laptop must not sleep.",
    "pms":      "PMS7003 is not sending particle data. Check its cable. Without it the particle half of the dataset is missing.",
    "gas":      "Many BME688 heater steps are invalid. Keep the board still and away from fans/heat; if it continues, reset the board.",
    "mq":       "MQ sensor not ready (still warming or disconnected). Wait, or check the A0 wire.",
    "rh":       "Humidity is above 80 %. Particles swell with water, so the PMS7003 reads too high. Note it, or record on a drier day.",
    "sat":      "PM2.5 is above 1000 ug/m3: the PMS7003 is saturated (its maximum). Move the source further away.",
    "range":    "PM2.5 is above 500 ug/m3, outside the datasheet effective range. Readings are less accurate - move the source a bit further.",
    "unstable": "Background air is changing on its own (something else nearby: cooking, someone walking, a door). The 'before' reference must be steady - wait for it to settle or remove the cause.",
    "gasdrift": "Gas sensor is drifting during 'before' (perfume, sanitiser, cooking smell nearby?). The reference must be steady.",
    "dirty":    "This air is above India's 24-h PM2.5 limit (60), so it is not truly clean air. Record 'clean' at a fresher time/place (e.g. afternoon, ventilated room).",
    "notseen":  "Source NOT detected: no sensor has changed beyond its own noise. Is it really lit/running? Move it closer or upwind, or make it stronger.",
    "nopm":     "The gas sensors see the source but particles did not rise. This class normally makes particles - move closer, or the source is too weak.",
    "pmbad":    "Particles are rising, but this class should not make particles. Something else may be burning nearby - check before keeping this session.",
    "ratio":    "Particle sizes do not match this class (see numbers). Check that the label is right and that no other source is mixed in.",
    "noclear":  "Air is not clearing after the source was stopped. Make sure the source is really off/removed; open a window if needed.",
}


class LiveCheck:
    def __init__(self, b, cls):
        self.b, self.cls = b, cls
        self.base = cls.split(":")[0]
        self.sig = STD["signatures"].get(self.base)
        self.active = {}           # code -> level ('x' problem, '!' warning)
        self.good_said = set()
        self.ref = None            # medians of 'before'

    def _say(self, level, code, extra=""):
        if self.active.get(code) == level:
            return
        self.active[code] = level
        tag = {"x": "[PROBLEM]", "!": "[CHECK]  "}[level]
        print(f"\n  {tag} {extra + ' - ' if extra else ''}{WHY[code]}")
        beep(1 if level == "!" else 2)

    def _clear(self, code):
        if code in self.active:
            del self.active[code]
            print(f"\n  [OK]      fixed: {WHY[code].split('.')[0].lower()}")

    def _good(self, code, msg):
        if code not in self.good_said:
            self.good_said.add(code)
            print(f"\n  [GOOD]    {msg}")

    def status(self):
        if any(v == "x" for v in self.active.values()):
            return "PROBLEM"
        return "CHECK" if self.active else "OK"

    def run(self, part, secs_in):
        b, T, Q = self.b, STD["pms7003"], STD["session_quality"]
        rows = [r for r in b.rows if r["state"] == part]
        last = rows[-30:]
        # --- health, all parts ---
        (self._say("x", "nodata") if time.time() - b.last_t > 5 else self._clear("nodata"))
        if len(last) >= 10:
            f = lambda cond: sum(1 for r in last if cond(r)) / len(last)
            (self._say("x", "pms") if f(lambda r: r["pms_age_ms"] > 3000) > 0.2 else self._clear("pms"))
            (self._say("x", "gas") if f(lambda r: not r["gas_valid"]) > 0.3 else self._clear("gas"))
            (self._say("x", "mq") if f(lambda r: not r["mq_ok"]) > 0.5 else self._clear("mq"))
            rh = med([r["rh_pct"] for r in last])
            (self._say("!", "rh", f"RH {rh:.0f}%") if rh > Q["rh_high"] else self._clear("rh"))
            pm = max(r["pm25_atm"] for r in last)
            if pm > T["maximum_ugm3"]:
                self._say("x", "sat", f"PM2.5 {pm}")
            elif pm > T["effective_max_ugm3"]:
                self._clear("sat"); self._say("!", "range", f"PM2.5 {pm}")
            else:
                self._clear("sat"); self._clear("range")

        # --- BEFORE: steady reference? ---
        if part == "before" and len(rows) >= 60:
            w = [r["pm25_atm"] for r in rows[-60:]]
            spread = max(w) - min(w)
            lim = max(T["consistency_abs_ugm3"] * 2, 0.3 * med(w))
            (self._say("!", "unstable", f"PM2.5 moved {min(w):.0f}-{max(w):.0f} in the last minute")
             if spread > lim else self._clear("unstable"))
            d = []
            for s in range(10):
                a = [r["gas_r_ohm"] for r in rows[-60:-30] if r["step"] == s and r["gas_valid"] and r["gas_r_ohm"] > 0]
                c = [r["gas_r_ohm"] for r in rows[-30:] if r["step"] == s and r["gas_valid"] and r["gas_r_ohm"] > 0]
                if a and c:
                    d.append(abs(math.log(med(c) / med(a))))
            drift = med(d) if d else 0
            (self._say("!", "gasdrift", f"gas changed {drift:.2f} in 30 s") if drift > STD["bme688"]["min_response_ln"]
             else self._clear("gasdrift"))
            if self.base == "clean":
                p = med(w)
                (self._say("!", "dirty", f"PM2.5 {p:.0f} ug/m3") if p > STD["air_quality_24h"]["india_naaqs_pm25"]
                 else self._clear("dirty"))
            if not self.active and len(rows) >= 120:
                self._good("steady", "Background is steady - good reference.")

        # --- ON: is the source seen, and does it look like this class? ---
        if part == "on":
            bef = [r for r in b.rows if r["state"] == "before"]
            skip = STD["protocol_minutes"]["skip_after_on_s"]
            on = rows[skip:]
            if not bef or len(on) < 30:
                return
            if self.ref is None:
                self.ref = dict(pm25=med([r["pm25_atm"] for r in bef]), pm10=med([r["pm10_atm"] for r in bef]),
                                mq=med([r["mq_mv"] for r in bef]),
                                r0={s: med([r["gas_r_ohm"] for r in bef if r["step"] == s and r["gas_valid"]] or [0])
                                    for s in range(10)})
            ref, cur = self.ref, on[-60:]
            pm25, pm10 = med([r["pm25_atm"] for r in cur]), med([r["pm10_atm"] for r in cur])
            dpm = pm25 - ref["pm25"]
            thr = max(T["consistency_abs_ugm3"], T["consistency_rel"] * ref["pm25"] if ref["pm25"] > 100 else 0)
            resp = []
            for s in range(10):
                v = [r["gas_r_ohm"] for r in cur if r["step"] == s and r["gas_valid"] and r["gas_r_ohm"] > 0]
                if v and ref["r0"][s] > 0:
                    resp.append(abs(math.log(med(v) / ref["r0"][s])))
            g = med(resp) if resp else 0
            mq = (med([r["mq_mv"] for r in cur]) - ref["mq"]) / ref["mq"] if ref["mq"] else 0
            pm_up, gas_up, mq_up = dpm > thr, g >= STD["bme688"]["min_response_ln"], abs(mq) >= STD["mq"]["min_response_rel"]
            nums = f"PM2.5 {ref['pm25']:.0f}->{pm25:.0f} (+{dpm:.0f}), gas {g:.2f}, MQ {mq:+.0%}"
            self.last_nums = nums
            if not (pm_up or gas_up or mq_up):
                if len(on) >= 60:
                    self._say("x", "notseen", nums)
                return
            self._clear("notseen")
            self._good("seen", f"Source detected: {nums}")
            if self.sig:
                (self._say("!", "nopm", nums) if self.sig["pm_rise"] and not pm_up and len(on) >= 120
                 else self._clear("nopm"))
                (self._say("!", "pmbad", nums) if not self.sig["pm_rise"] and dpm > 3 * thr
                 else self._clear("pmbad"))
                rng = self.sig.get("pm_ratio")
                add10 = pm10 - ref["pm10"]
                if rng and pm_up and add10 > T["consistency_abs_ugm3"]:
                    ratio = dpm / add10
                    if not (rng[0] - 0.05 <= ratio <= rng[1] + 0.05):
                        self._say("!", "ratio", f"PM2.5/PM10 of added particles = {ratio:.2f}, expected "
                                                f"{rng[0]}-{rng[1]} for {self.base}")
                    else:
                        self._clear("ratio")
                        self._good("ratio", f"Particle size matches {self.base} "
                                            f"(PM2.5/PM10 = {ratio:.2f}, published {rng[0]}-{rng[1]})")

        # --- AFTER: is the air clearing? ---
        if part == "after" and self.ref and len(rows) >= 120:
            on_rows = [r for r in b.rows if r["state"] == "on"]
            peak = med([r["pm25_atm"] for r in on_rows[-60:]]) if on_rows else 0
            now = med([r["pm25_atm"] for r in rows[-30:]])
            rise = peak - self.ref["pm25"]
            if rise > 2 * T["consistency_abs_ugm3"]:
                if now > self.ref["pm25"] + 0.8 * rise and len(rows) >= 240:
                    self._say("!", "noclear", f"PM2.5 still {now:.0f} (background was {self.ref['pm25']:.0f})")
                elif now < self.ref["pm25"] + 0.5 * rise:
                    self._clear("noclear")
                    self._good("clear", f"Air is clearing: PM2.5 {peak:.0f} -> {now:.0f}")


def background_check(b, cls):
    """Before starting: is the air right for this kind of session?"""
    r = b.last
    if not r:
        return
    A = STD["air_quality_24h"]
    pm = r["pm25_atm"]
    lvl = ("below the WHO 2021 guideline (15)" if pm <= A["who_2021_pm25"] else
           "between WHO (15) and India's limit (60)" if pm <= A["india_naaqs_pm25"] else
           "ABOVE India's 24-h limit (60)")
    print(f"\n  Air right now: PM2.5 = {pm} ug/m3 - {lvl}")
    if cls == "clean" and pm > A["india_naaqs_pm25"]:
        print("  [CHECK]   " + WHY["dirty"])
    elif cls != "clean" and pm > 300:
        print("  [CHECK]   Background is very polluted (>300). A source may be hard to see on top of it, "
              "and strong smoke may saturate the sensor. Consider another time/place.")
    elif cls != "clean":
        print("  OK for a source session: the source is compared with this same air ('before').")


def run_protocol(b, cls, meta):
    P = STD["protocol_minutes"]
    is_clean = cls == "clean"
    plan = [("before", P["clean_total"] * 60)] if is_clean else \
           [("before", P["before"] * 60), ("on", P["on"] * 60), ("after", P["after"] * 60)]
    lc = LiveCheck(b, cls)
    meta["live_flags"] = []
    n_rs = len(b.restarts)
    print("\n  Keys:  #=add a note   q=stop early")
    print("  The recorder checks your data every 5 s and tells you here if anything is wrong.\n")
    for part, secs in plan:
        if part == "on":
            beep(2)
            print("\n\n  >>> START THE SOURCE NOW, then press  o  (or Enter) <<<")
            wait_key(b, meta, ("o", "\r"))
        elif part == "after":
            beep(3)
            print("\n\n  >>> STOP / REMOVE THE SOURCE NOW, then press  f  (or Enter) <<<")
            wait_key(b, meta, ("f", "\r"))
        b.state = part
        ev = {"before": "session_start", "on": "source_on", "after": "source_off"}[part]
        meta["events"].append({"pc_time": b.note(ev), "event": ev})
        label = {"before": "CLEAN AIR" if is_clean else "BEFORE",
                 "on": "SOURCE ON", "after": "AFTER"}[part]
        if part == "before" and not is_clean:
            print("\n  ****************************************************************")
            print("  *  DO NOT START THE SOURCE YET. Keep it ready but OFF / unlit.  *")
            print("  *  You will hear beeps and see 'START THE SOURCE NOW' later.    *")
            print("  ****************************************************************")
        print(f"\n  --- {label}: " + {"before": "leave everything as it is" if not is_clean else "no source, do nothing",
                                     "on": "keep the source going", "after": "source off, do nothing"}[part] + " ---")
        t0 = time.time(); last_chk = 0
        while time.time() - t0 < secs:
            if b.stop:
                print("\n  [PROBLEM] board connection lost"); return
            k = getkey()
            if k == "q":
                print("\n  stopped early"); b.state = "done"; return
            if k == "#":
                txt = input("\n  note: ")
                meta["events"].append({"pc_time": b.note("note " + txt), "event": "note", "text": txt})
            if time.time() - last_chk > 5:
                last_chk = time.time()
                before = dict(lc.active)
                lc.run(part, time.time() - t0)
                for code, lvl in lc.active.items():
                    if before.get(code) != lvl:
                        meta["live_flags"].append({"pc_time": dt.datetime.now().isoformat(timespec="seconds"),
                                                   "part": part, "code": code, "level": lvl})
                        b.note(f"LIVE {lvl} {code}")
            if len(b.restarts) > n_rs:
                n_rs = len(b.restarts)
                beep(3)
                print("\n  [PROBLEM] The board RESTARTED (USB power was cut or the cable moved). The data before"
                      "\n            and after the restart don't join up - press q and record this session again"
                      "\n            after the board has been on for a few minutes.")
                meta["events"].append({"pc_time": b.note("board_restart"), "event": "board_restart"})
            r = b.last
            info = (f"PM2.5 {r['pm25_atm']:4d} PM10 {r['pm10_atm']:4d} gas {r['gas_r_ohm']/1000:6.1f}k "
                    f"MQ {r['mq_mv']:4d} RH {r['rh_pct']:3.0f}%") if r else "waiting for data"
            print(f"\r  {label:9s} {mmss(secs - (time.time() - t0))} left | {info} | data: {lc.status():7s}",
                  end="", flush=True)
            time.sleep(0.25)
        print()
    b.state = "done"
    beep(1)
    meta["events"].append({"pc_time": b.note("session_end"), "event": "session_end"})
    print("\n  Session complete.")


def getkey():
    if msvcrt and msvcrt.kbhit():
        return msvcrt.getwch()
    return None


def wait_key(b, meta, keys):
    t0 = time.time()
    while True:
        k = getkey()
        if k in keys:
            return
        if time.time() - t0 > 30:
            beep(1); t0 = time.time()
            print("  ...waiting: press the key when the source has really started/stopped")
        time.sleep(0.1)


# ----------------------------------------------------------------------------
# 2. ANALYSIS
# ----------------------------------------------------------------------------
def med(x):
    return st.median(x) if x else float("nan")


def analyse_session(folder):
    meta = json.load(open(os.path.join(folder, "meta.json"), encoding="utf-8"))
    rows = list(csv.DictReader(open(os.path.join(folder, "data.csv"), encoding="utf-8")))
    for r in rows:
        for k in D_COLS:
            r[k] = float(r[k])
    base = meta["cls"].split(":")[0]
    S = dict(meta=meta, folder=folder, cls=meta["cls"], base=base, n=len(rows),
             problems=[], warnings=[], info=[])
    if not rows:
        S["problems"].append("no data rows"); S["ok"] = False; return S
    Q, P, T = STD["session_quality"], STD["protocol_minutes"], STD["pms7003"]
    parts = defaultdict(list)
    for r in rows:
        parts[r["state"]].append(r)
    S["min"] = {k: len(v) / 60 for k, v in parts.items()}

    # --- completeness ---
    if base == "clean":
        if len(rows) < 0.9 * P["clean_total"] * 60:
            S["problems"].append(f"only {len(rows)/60:.1f} of {P['clean_total']} min recorded")
    else:
        for k in ("before", "on", "after"):
            need = 0.9 * P[k]
            if S["min"].get(k, 0) < need:
                S["problems"].append(f"'{k}' part {S['min'].get(k,0):.1f} min (need {P[k]})")
    gaps = sum(1 for a, c in zip(rows, rows[1:])
               if c["board_ms"] - a["board_ms"] > 3000 or c["board_ms"] < a["board_ms"])
    if gaps:
        S["problems"].append(f"{gaps} gap(s)/reset(s) in the data")

    # --- sensor health ---
    S["gas_valid"] = sum(r["gas_valid"] for r in rows) / len(rows)
    S["pms_missing"] = sum(r["pms_age_ms"] > 3000 for r in rows) / len(rows)
    S["mq_bad"] = sum(r["mq_ok"] == 0 for r in rows) / len(rows)
    S["rh_high"] = sum(r["rh_pct"] > Q["rh_high"] for r in rows) / len(rows)
    if S["gas_valid"] < Q["gas_valid_min"]:
        S["problems"].append(f"BME688 valid only {S['gas_valid']:.0%} (need {Q['gas_valid_min']:.0%})")
    if S["pms_missing"] > Q["pms_missing_max"]:
        S["problems"].append(f"PMS7003 missing {S['pms_missing']:.0%} of the time")
    if S["mq_bad"] > Q["mq_not_ready_max"]:
        S["problems"].append(f"MQ not ready {S['mq_bad']:.0%} of the time")
    if S["rh_high"] > Q["rh_high_frac_max"]:
        S["warnings"].append(f"RH > {Q['rh_high']}% for {S['rh_high']:.0%} of the session: "
                             "PM is inflated by humidity (Crilley 2018; Di Antonio 2018)")
    pmax = max(r["pm25_atm"] for r in rows)
    S["pm25_max"] = pmax
    if pmax > T["maximum_ugm3"]:
        S["warnings"].append(f"PM2.5 hit {pmax:.0f} ug/m3: above the PMS7003 maximum range "
                             f"({T['maximum_ugm3']}) - sensor saturated, move the source further away")
    elif pmax > T["effective_max_ugm3"]:
        S["warnings"].append(f"PM2.5 reached {pmax:.0f} ug/m3: above the datasheet effective range "
                             f"({T['effective_max_ugm3']}); readings there are less accurate")
    if S["meta"].get("board_uptime_min", 99) < P["warmup_needed_min"]:
        S["warnings"].append(f"recorded only {S['meta']['board_uptime_min']} min after power-on "
                             f"(sensors settle after {P['warmup_needed_min']} min)")

    # --- contrast: did the source really change the readings? ---
    bef = parts.get("before") or rows[:300]
    skip = STD["protocol_minutes"]["skip_after_on_s"]
    on = (parts.get("on") or [])[skip:]
    S["pm25_before"] = med([r["pm25_atm"] for r in bef])
    S["pm10_before"] = med([r["pm10_atm"] for r in bef])
    who, naaqs = STD["air_quality_24h"]["who_2021_pm25"], STD["air_quality_24h"]["india_naaqs_pm25"]
    S["baseline_vs_std"] = ("below WHO 2021 (15)" if S["pm25_before"] <= who else
                            "between WHO 2021 (15) and India NAAQS (60)" if S["pm25_before"] <= naaqs
                            else "above India NAAQS (60) - not really clean air")
    if base == "clean" and S["pm25_before"] > naaqs:
        S["warnings"].append(f"'clean' air had PM2.5 {S['pm25_before']:.0f} ug/m3, above the India 24-h "
                             "standard (60). Record clean air somewhere/time with fresher air too.")
    sig = STD["signatures"].get(base)
    if on and base != "clean":
        pm_on = med([r["pm25_atm"] for r in on])
        pm10_on = med([r["pm10_atm"] for r in on])
        S["pm25_on"], S["pm10_on"] = pm_on, pm10_on
        d_pm = pm_on - S["pm25_before"]
        thr = max(T["consistency_abs_ugm3"],
                  T["consistency_rel"] * S["pm25_before"] if S["pm25_before"] > T["consistency_rel_above_ugm3"] else 0)
        S["d_pm25"], S["pm_thr"] = d_pm, thr
        S["pm_rise"] = d_pm > thr
        # gas: per-step ln(R_on / R_before)
        resp = []
        for s in range(10):
            rb = [r["gas_r_ohm"] for r in bef if r["step"] == s and r["gas_valid"] and r["gas_r_ohm"] > 0]
            ro = [r["gas_r_ohm"] for r in on if r["step"] == s and r["gas_valid"] and r["gas_r_ohm"] > 0]
            if rb and ro:
                resp.append(math.log(med(ro) / med(rb)))
        S["gas_resp"] = med([abs(x) for x in resp]) if resp else float("nan")
        S["gas_rise"] = S["gas_resp"] >= STD["bme688"]["min_response_ln"]
        mb = med([r["mq_mv"] for r in bef]); mo = med([r["mq_mv"] for r in on])
        S["mq_resp"] = (mo - mb) / mb if mb else float("nan")
        S["mq_rise"] = abs(S["mq_resp"]) >= STD["mq"]["min_response_rel"]
        # ratio of the ADDED particles (source only), PM2.5/PM10
        add25, add10 = pm_on - S["pm25_before"], pm10_on - S["pm10_before"]
        S["pm_ratio"] = add25 / add10 if add10 > T["consistency_abs_ugm3"] else float("nan")

        if not (S["pm_rise"] or S["gas_rise"] or S["mq_rise"]):
            S["problems"].append("no sensor saw the source (PM, BME688 and MQ all within noise) "
                                 "- move closer or use a stronger source")
        if sig:
            if sig["pm_rise"] and not S["pm_rise"]:
                S["warnings"].append(f"PM2.5 rose only {d_pm:.0f} ug/m3, within the PMS7003 "
                                     f"consistency error (+/-{thr:.0f}); expected a clear rise for {base}")
            rng = sig.get("pm_ratio")
            if rng and not math.isnan(S["pm_ratio"]):
                if not (rng[0] <= S["pm_ratio"] <= rng[1]):
                    S["warnings"].append(f"PM2.5/PM10 of the added particles = {S['pm_ratio']:.2f}, "
                                         f"expected {rng[0]}-{rng[1]} for {base}. Check label/setup.")
                else:
                    S["info"].append(f"PM2.5/PM10 = {S['pm_ratio']:.2f}: matches published {base} range")
            if sig["gas_response"] == "strong" and not S["gas_rise"]:
                S["warnings"].append(f"BME688 response {S['gas_resp']:.2f} is weak for {base} "
                                     f"(expected >= {STD['bme688']['min_response_ln']})")
    S["ok"] = not S["problems"]
    return S


def print_session_verdict(S):
    print("\n  ----- session check -----")
    if S["ok"]:
        print("  RESULT: GOOD - keep it")
    else:
        print("  RESULT: REDO")
        for p in S["problems"]:
            print("   x", p)
    for w in S["warnings"]:
        print("   !", w)
    for i in S["info"]:
        print("   +", i)
    if "d_pm25" in S:
        print(f"   PM2.5 {S['pm25_before']:.0f} -> {S['pm25_on']:.0f} ug/m3 | BME688 |ln R/R0| "
              f"{S['gas_resp']:.2f} | MQ {S['mq_resp']:+.0%}")
    print(f"   'before' air: {S['baseline_vs_std']}")


def all_sessions():
    out = []
    for f in sorted(glob.glob(os.path.join(DATA, "*"))):
        if os.path.exists(os.path.join(f, "meta.json")) and os.path.exists(os.path.join(f, "data.csv")):
            try:
                out.append(analyse_session(f))
            except Exception as e:
                print("  could not read", f, e)
    return out


# ----------------------------------------------------------------------------
# separability preview: can the classes be told apart yet?
# ----------------------------------------------------------------------------
def window_features(S):
    rows = list(csv.DictReader(open(os.path.join(S["folder"], "data.csv"), encoding="utf-8")))
    for r in rows:
        for k in D_COLS:
            r[k] = float(r[k])
    bef = [r for r in rows if r["state"] == "before"] or rows[:300]
    r0 = {}
    for s in range(10):
        v = [r["gas_r_ohm"] for r in bef if r["step"] == s and r["gas_valid"] and r["gas_r_ohm"] > 0]
        r0[s] = med(v) if v else None
    mq0 = med([r["mq_mv"] for r in bef]) or 1
    pm0 = med([r["pm25_atm"] for r in bef])
    if S["base"] == "clean":
        use = rows[300:]
    else:
        use = [r for r in rows if r["state"] == "on"][STD["protocol_minutes"]["skip_after_on_s"]:]
    X = []
    for i in range(0, len(use) - 59, 30):
        w = use[i:i + 60]
        f = []
        pm25 = med([r["pm25_atm"] for r in w]); pm10 = med([r["pm10_atm"] for r in w])
        f += [math.log1p(max(pm25 - pm0, 0)), (pm25 + 1) / (pm10 + 1)]
        n = [med([r[k] for r in w]) for k in ("n03", "n05", "n10", "n25", "n50", "n100")]
        tot = n[0] + 1
        f += [x / tot for x in n[1:]]
        for s in range(10):
            v = [r["gas_r_ohm"] for r in w if r["step"] == s and r["gas_valid"] and r["gas_r_ohm"] > 0]
            f.append(math.log(med(v) / r0[s]) if v and r0[s] else 0.0)
        f.append(math.log(max(med([r["mq_mv"] for r in w]), 1) / mq0))
        f.append(med([r["rh_pct"] for r in w]) / 100)
        X.append(f)
    return X


def separability(sessions):
    try:
        import numpy as np
        from sklearn.linear_model import LogisticRegression
        from sklearn.preprocessing import StandardScaler
        from sklearn.pipeline import make_pipeline
    except ImportError:
        return None, "scikit-learn not installed - preview skipped"
    good = [s for s in sessions if s["ok"]]
    by = defaultdict(list)
    for s in good:
        by[s["cls"]].append(s)
    classes = [c for c, v in by.items() if len(v) >= 2]
    if len(classes) < 2:
        return None, "needs at least 2 classes with 2+ good sessions each"
    X, y, g = [], [], []
    for gi, s in enumerate(x for c in classes for x in by[c]):
        for f in window_features(s):
            X.append(f); y.append(s["cls"]); g.append(gi)
    X, y, g = np.array(X), np.array(y), np.array(g)
    pred = np.empty(len(y), dtype=object)
    for gi in np.unique(g):          # leave-one-SESSION-out: no leakage
        tr, te = g != gi, g == gi
        if len(set(y[tr])) < 2:
            pred[te] = "?"; continue
        m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, C=0.5))
        m.fit(X[tr], y[tr]); pred[te] = m.predict(X[te])
    res = {}
    for c in classes:
        msk = y == c
        res[c] = (float((pred[msk] == c).mean()), int(msk.sum()))
    overall = float((pred == y).mean())
    conf = {c: {d: int(((y == c) & (pred == d)).sum()) for d in classes} for c in classes}
    return dict(per_class=res, overall=overall, n=len(y), conf=conf, classes=classes), None


# ----------------------------------------------------------------------------
# 2. QUALITY REPORT (HTML)
# ----------------------------------------------------------------------------
def coverage(sessions):
    T = STD["targets"]
    cov = {}
    for c in CLASSES[:-1]:
        ss = [s for s in sessions if s["cls"] == c and s["ok"]]
        days = {s["meta"]["session_id"][:8] for s in ss}
        places = {s["meta"]["place"] for s in ss}
        dists = {s["meta"].get("distance_m") for s in ss}
        n = len(ss)
        level = "strong" if n >= T["sessions_strong"] else "good" if n >= T["sessions_good"] else \
                "minimum" if n >= T["sessions_min"] else "too few"
        cov[c] = dict(n=n, days=len(days), places=len(places), dists=len(dists), level=level,
                      mins=sum(s["n"] for s in ss) / 60)
    return cov


def readiness(sessions, cov, sep):
    T = STD["targets"]
    core = ["clean", "biomass", "traffic", "dust"]
    conf = ["incense", "cooking", "sanitiser", "mosquito_coil"]
    c1 = st.mean(min(cov[c]["n"] / T["sessions_good"], 1) for c in core)
    c2 = st.mean(min(cov[c]["n"] / T["sessions_min"], 1) for c in conf)
    qual = sum(s["ok"] for s in sessions) / len(sessions) if sessions else 0
    div = st.mean(min(cov[c]["days"] / T["days_min"], 1) * 0.5 +
                  min(cov[c]["places"] / T["places_min"], 1) * 0.5 for c in core)
    sigok = [s for s in sessions if s["ok"] and s["base"] not in ("clean", "other")]
    sig = (sum(not any("expected" in w for w in s["warnings"]) for s in sigok) / len(sigok)) if sigok else 0
    sepv = sep["overall"] if sep else 0
    parts = {"Core classes recorded (clean, biomass, traffic, dust)": (c1, 30),
             "Confuser classes recorded (incense, cooking, sanitiser, coil)": (c2, 15),
             "Sessions passing quality checks": (qual, 20),
             "Variety (different days and places)": (div, 15),
             "Signals match published signatures": (sig, 10),
             "Classes separable (leave-one-session-out preview)": (sepv, 10)}
    score = sum(v * w for v, w in parts.values())
    return score, parts


def next_steps(sessions, cov):
    T = STD["targets"]
    out = []
    for c in ["clean", "biomass", "traffic", "dust", "incense", "sanitiser", "cooking", "mosquito_coil"]:
        v = cov[c]
        if v["n"] < T["sessions_min"]:
            out.append(f"Record {T['sessions_min'] - v['n']} more '{c}' session(s)  ({CLASS_HELP[c]})")
        elif v["days"] < T["days_min"]:
            out.append(f"Record '{c}' on another day (all {v['n']} are on the same day)")
        elif v["places"] < T["places_min"]:
            out.append(f"Record '{c}' in a different place (all are at one place)")
    redo = [s for s in sessions if not s["ok"]]
    if redo:
        out.append(f"Redo {len(redo)} session(s) marked REDO in the report")
    if cov["industrial"]["n"] == 0:
        out.append("Industrial: no data. Only record near a real industrial area; otherwise "
                   "present it as 'not trained yet'.")
    ns = [cov[c]["n"] for c in ["clean", "biomass", "traffic", "dust"] if cov[c]["n"] > 0]
    if ns and max(ns) / max(min(ns), 1) > T["max_class_imbalance"]:
        out.append("Classes are unbalanced: record the smaller classes before adding more of the big ones")
    return out or ["Dataset meets all targets - keep adding variety (new places, distances, days)."]


def plot_png(fig):
    import base64, io
    b = io.BytesIO()
    fig.savefig(b, format="png", dpi=110, bbox_inches="tight")
    import matplotlib.pyplot as plt
    plt.close(fig)
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def make_report(open_it=True):
    sessions = all_sessions()
    if not sessions:
        print("\n  No sessions yet - record one first."); return
    cov = coverage(sessions)
    sep, sep_msg = separability(sessions)
    score, parts = readiness(sessions, cov, sep)
    steps = next_steps(sessions, cov)
    T, A = STD["targets"], STD["air_quality_24h"]
    imgs = {}
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        cls = CLASSES[:-1]
        fig, ax = plt.subplots(figsize=(8, 3))
        cols = ["#c0392b" if cov[c]["n"] < T["sessions_min"] else "#d68910" if cov[c]["n"] < T["sessions_good"]
                else "#1e8449" for c in cls]
        ax.bar(cls, [cov[c]["n"] for c in cls], color=cols)
        ax.axhline(T["sessions_min"], ls="--", c="gray", lw=1, label=f"minimum {T['sessions_min']}")
        ax.axhline(T["sessions_good"], ls=":", c="gray", lw=1, label=f"good {T['sessions_good']}")
        ax.set_ylabel("good sessions"); ax.legend(frameon=False, fontsize=8)
        plt.xticks(rotation=30, ha="right", fontsize=8); ax.spines[["top", "right"]].set_visible(False)
        imgs["cov"] = plot_png(fig)
        pts = [s for s in sessions if "pm_ratio" in s and not math.isnan(s["pm_ratio"])]
        if pts:
            fig, ax = plt.subplots(figsize=(8, 3.4))
            names = sorted({s["base"] for s in pts})
            for i, n in enumerate(names):
                rng = STD["signatures"].get(n, {}).get("pm_ratio")
                if rng:
                    ax.add_patch(plt.Rectangle((rng[0], i - 0.35), rng[1] - rng[0], 0.7, color="#d5f5e3"))
                xs = [s["pm_ratio"] for s in pts if s["base"] == n]
                ax.scatter(xs, [i] * len(xs), c="#2e4053", zorder=3)
            ax.set_yticks(range(len(names))); ax.set_yticklabels(names)
            ax.set_xlim(0, 1.05); ax.set_xlabel("PM2.5 / PM10 of particles added by the source")
            ax.set_title("Green band = published range, dots = your sessions", fontsize=9)
            ax.spines[["top", "right"]].set_visible(False)
            imgs["sig"] = plot_png(fig)
        ok = [s for s in sessions if "d_pm25" in s]
        if ok:
            fig, ax = plt.subplots(figsize=(8, 3.4))
            for s in ok:
                ax.scatter(max(s["d_pm25"], 0.5), s["gas_resp"] if not math.isnan(s["gas_resp"]) else 0,
                           c="#1e8449" if s["ok"] else "#c0392b")
                ax.annotate(s["base"], (max(s["d_pm25"], 0.5), s["gas_resp"] if not math.isnan(s["gas_resp"]) else 0),
                            fontsize=7, xytext=(3, 3), textcoords="offset points")
            ax.set_xscale("log")
            ax.axvline(STD["pms7003"]["consistency_abs_ugm3"], ls="--", c="gray", lw=1)
            ax.axhline(STD["bme688"]["min_response_ln"], ls="--", c="gray", lw=1)
            ax.set_xlabel("PM2.5 rise (ug/m3, log)  | dashed = PMS7003 datasheet error 10")
            ax.set_ylabel("BME688 |ln R/R0|")
            ax.set_title("How strongly each session's source showed up (dashed = noise limits)", fontsize=9)
            ax.spines[["top", "right"]].set_visible(False)
            imgs["con"] = plot_png(fig)
    except ImportError:
        pass

    def esc(s):
        return str(s).replace("&", "&amp;").replace("<", "&lt;")

    grade = "READY FOR A DEMO" if score >= 70 else "GETTING THERE" if score >= 40 else "EARLY STAGE"
    h = [f"""<!doctype html><html><head><meta charset="utf-8"><title>PolSo dataset quality</title>
<style>body{{font-family:Segoe UI,Arial;max-width:980px;margin:24px auto;color:#222;padding:0 12px}}
h1{{font-weight:600}} h2{{margin-top:32px;border-bottom:1px solid #ddd;padding-bottom:4px}}
table{{border-collapse:collapse;width:100%;font-size:13px}} td,th{{border:1px solid #ddd;padding:5px 7px;text-align:left;vertical-align:top}}
th{{background:#f4f6f7}} .g{{color:#1e8449;font-weight:600}} .r{{color:#c0392b;font-weight:600}} .o{{color:#b9770e;font-weight:600}}
.big{{font-size:44px;font-weight:700}} .bar{{background:#eee;height:10px;border-radius:5px}} .bar>div{{background:#2e86c1;height:10px;border-radius:5px}}
.small{{font-size:12px;color:#666}} img{{max-width:100%}}</style></head><body>
<h1>PolSo dataset quality report</h1><div class="small">Generated {dt.datetime.now():%d %b %Y %H:%M} from {len(sessions)} session(s)</div>
<h2>Overall readiness</h2><div class="big">{score:.0f}/100</div><div><b>{grade}</b></div><table>
<tr><th>Part</th><th>Score</th><th style="width:40%">Progress</th><th>Weight</th></tr>"""]
    for k, (v, w) in parts.items():
        h.append(f"<tr><td>{k}</td><td>{v:.0%}</td><td><div class='bar'><div style='width:{v*100:.0f}%'></div></div></td><td>{w}</td></tr>")
    h.append("</table><h2>What to record next</h2><ol>" + "".join(f"<li>{esc(x)}</li>" for x in steps) + "</ol>")
    h.append("<h2>Coverage per class</h2>")
    if "cov" in imgs: h.append(f"<img src='{imgs['cov']}'>")
    h.append("<table><tr><th>Class</th><th>Good sessions</th><th>Level</th><th>Minutes</th><th>Days</th><th>Places</th><th>Distances</th></tr>")
    for c, v in cov.items():
        cl = "g" if v["level"] in ("good", "strong") else "o" if v["level"] == "minimum" else "r"
        h.append(f"<tr><td>{c}</td><td>{v['n']}</td><td class='{cl}'>{v['level']}</td><td>{v['mins']:.0f}</td>"
                 f"<td>{v['days']}</td><td>{v['places']}</td><td>{v['dists']}</td></tr>")
    h.append(f"</table><p class='small'>Targets: minimum {T['sessions_min']}, good {T['sessions_good']}, strong "
             f"{T['sessions_strong']} sessions per class, on at least {T['days_min']} days and {T['places_min']} places.</p>")
    h.append("<h2>Can the classes be told apart yet?</h2>")
    if sep:
        h.append(f"<p>Leave-one-session-out accuracy (each session is tested by a model that never saw it): "
                 f"<b>{sep['overall']:.0%}</b> over {sep['n']} one-minute windows. This is a rough preview "
                 f"with a simple model, not the final PolSo model.</p><table><tr><th>true \\ predicted</th>"
                 + "".join(f"<th>{c}</th>" for c in sep["classes"]) + "<th>recall</th></tr>")
        for c in sep["classes"]:
            h.append(f"<tr><th>{c}</th>" + "".join(f"<td>{sep['conf'][c][d]}</td>" for d in sep["classes"])
                     + f"<td>{sep['per_class'][c][0]:.0%}</td></tr>")
        h.append("</table>")
    else:
        h.append(f"<p class='small'>{esc(sep_msg)}</p>")
    h.append("<h2>Do the signals match published values?</h2>")
    if "sig" in imgs: h.append(f"<img src='{imgs['sig']}'>")
    if "con" in imgs: h.append(f"<img src='{imgs['con']}'>")
    h.append("<h2>Every session</h2><table><tr><th>Session</th><th>Result</th><th>Before air (PM2.5)</th>"
             "<th>Source effect</th><th>Health</th><th>Problems / warnings</th></tr>")
    for s in sessions:
        eff = (f"PM2.5 +{s['d_pm25']:.0f}<br>BME {s['gas_resp']:.2f}<br>MQ {s['mq_resp']:+.0%}"
               + (f"<br>ratio {s['pm_ratio']:.2f}" if not math.isnan(s.get('pm_ratio', float('nan'))) else "")) \
            if "d_pm25" in s else "-"
        hl = f"gas {s.get('gas_valid',0):.0%}<br>PMS miss {s.get('pms_missing',0):.0%}<br>RH&gt;80 {s.get('rh_high',0):.0%}"
        notes = "".join(f"<div class='r'>x {esc(p)}</div>" for p in s["problems"]) + \
                "".join(f"<div class='o'>! {esc(w)}</div>" for w in s["warnings"]) + \
                "".join(f"<div class='g'>+ {esc(i)}</div>" for i in s["info"])
        h.append(f"<tr><td>{esc(s['meta']['session_id'])}<div class='small'>{esc(s['meta'].get('detail',''))}, "
                 f"{esc(s['meta'].get('distance_m',''))} m, {esc(s['meta'].get('env',''))}</div></td>"
                 f"<td class='{'g' if s['ok'] else 'r'}'>{'GOOD' if s['ok'] else 'REDO'}</td>"
                 f"<td>{s.get('pm25_before', float('nan')):.0f}<div class='small'>{esc(s.get('baseline_vs_std',''))}</div></td>"
                 f"<td>{eff}</td><td>{hl}</td><td>{notes}</td></tr>")
    h.append("</table><h2>Reference values used</h2><table><tr><th>Check</th><th>Value</th><th>Source</th></tr>")
    P7, B = STD["pms7003"], STD["bme688"]
    refs = [("PMS7003 effective / maximum range", f"0-{P7['effective_max_ugm3']} / >= {P7['maximum_ugm3']} ug/m3", P7["_source"]),
            ("PMS7003 consistency (smallest real PM change)", f"+/-{P7['consistency_abs_ugm3']} ug/m3 or +/-10%", P7["_source"]),
            ("BME688 smallest real response", f"|ln R/R0| >= {B['min_response_ln']}", B["_source"]),
            ("High humidity flag", f"RH > {STD['session_quality']['rh_high']}%", STD["session_quality"]["_rh_source"]),
            ("Clean-air comparison (24-h)", f"WHO PM2.5 {A['who_2021_pm25']}, PM10 {A['who_2021_pm10']}; India NAAQS PM2.5 {A['india_naaqs_pm25']}, PM10 {A['india_naaqs_pm10']} ug/m3", A["_source"])]
    for k, v in STD["signatures"].items():
        if k.startswith("_") or not v.get("pm_ratio"):
            continue
        refs.append((f"{k}: PM2.5/PM10 while ON", f"{v['pm_ratio'][0]}-{v['pm_ratio'][1]}", v["_source"]))
    for a, b_, c in refs:
        h.append(f"<tr><td>{esc(a)}</td><td>{esc(b_)}</td><td class='small'>{esc(c)}</td></tr>")
    h.append("</table><p class='small'>Signature ranges are broad, literature-based expectations for checking "
             "labels and setups, not exact physical constants.</p></body></html>")
    path = os.path.join(HERE, "report.html")
    open(path, "w", encoding="utf-8").write("\n".join(h))
    print(f"\n  Readiness {score:.0f}/100 ({grade}).  Report: {path}")
    if open_it:
        webbrowser.open("file:///" + path.replace("\\", "/"))


# ----------------------------------------------------------------------------
# 3 / 4
# ----------------------------------------------------------------------------
def show_next():
    sessions = all_sessions()
    cov = coverage(sessions)
    print("\n  Good sessions so far:")
    for c, v in cov.items():
        print(f"   {c:14s} {v['n']:2d}  ({v['level']}, {v['days']} day(s), {v['places']} place(s))")
    print("\n  Record next:")
    for i, s in enumerate(next_steps(sessions, cov), 1):
        print(f"   {i}. {s}")


def backup():
    if not os.path.isdir(DATA):
        print("\n  nothing to back up yet"); return
    name = os.path.join(HERE, f"polso_data_backup_{dt.datetime.now():%Y%m%d_%H%M}")
    shutil.make_archive(name, "zip", DATA)
    print(f"\n  Backup written: {name}.zip  - copy it to Google Drive or a pen drive.")


def open_dashboard(open_it=True):
    """New dashboard (needs numpy). Falls back to the old report if numpy is missing."""
    try:
        import polso_dashboard
    except ImportError as e:
        print(f"\n  Dashboard needs numpy ({e}). Install it with:  python -m pip install numpy")
        print("  Building the old simple report instead ...")
        return make_report(open_it)
    polso_dashboard.build(open_it)


_BOARD = None


def get_board(port, quiet=False):
    """One serial connection for the whole time Studio is open (Windows can't cut the USB power then)."""
    global _BOARD
    if _BOARD is not None and not _BOARD.stop and _BOARD.port == port:
        return _BOARD
    close_board()
    try:
        _BOARD = Board(port)
    except Exception as e:
        if not quiet:
            print(f"\n  [!!] Cannot open {port}: {e}\n       Close PuTTY and check the cable.")
        _BOARD = None
    return _BOARD


def close_board():
    global _BOARD
    if _BOARD is not None:
        try:
            _BOARD.want_log = False
            _BOARD.close()
        except Exception:
            pass
    _BOARD = None


def board_status():
    b = _BOARD
    if b is None or b.stop:
        return "not connected (opens when you record)"
    if b.last is None or time.time() - b.last_t > 10:
        return f"{b.port} open, waiting for data"
    s = f"{b.port} connected, board on for {b.uptime_min():.0f} min"
    if b.restarts:
        s += f"  (restarted {len(b.restarts)}x - check power!)"
    return s


def main():
    os.makedirs(DATA, exist_ok=True)
    try:
        import serial  # noqa
        get_board(load_cfg().get("port", "COM4"), quiet=True)   # hold the port open from the start
    except ImportError:
        pass
    while True:
        print("\n==============  PolSo Studio  ==============")
        print("  Board: " + board_status())
        print("  1  Record a new session")
        print("  2  Dashboard: data quality + model training (opens in browser)")
        print("  3  What should I record next?")
        print("  4  Back up all data")
        print("  5  Quit")
        c = input("  choose: ").strip()
        try:
            if c == "1": record()
            elif c == "2": open_dashboard()
            elif c == "3": show_next()
            elif c == "4": backup()
            elif c == "5": close_board(); break
        except KeyboardInterrupt:
            print("\n  (cancelled)")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "report":
        open_dashboard(open_it=False)
    else:
        main()
