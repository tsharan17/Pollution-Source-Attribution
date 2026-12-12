"""
PolSo session logger  (run on the laptop, Windows)
==================================================
Records one "session" of PolSo data to a folder, with the PC clock time on
every line and your ON / OFF marks for when the pollution source started and
stopped.

  pip install pyserial          (once)
  python polso_logger.py        (it asks you the questions)

Close PuTTY first - only one program can use COM4 at a time.

Keys while recording (just press them, no Enter):
  o   source ON   (you lit the incense / started sweeping / scooter started)
  f   source OFF  (you put it out / stopped / moved away)
  #   type a note, then Enter (e.g. "window opened", "fan on")
  q   stop recording and save
  any other key is sent to the board as usual (h, p, 1, 2 ...)
"""
import csv
import datetime as dt
import json
import os
import sys
import threading
import time

try:
    import serial  # pyserial
except ImportError:
    sys.exit("pyserial missing: run   pip install pyserial")

try:
    import msvcrt  # Windows keyboard
except ImportError:
    msvcrt = None

CLASSES = ["clean", "traffic", "biomass", "dust", "industrial",
           "incense", "cooking", "sanitiser", "mosquito_coil", "other"]

D_COLS = ["board_ms", "step", "heat_c", "gas_r_ohm", "gas_valid", "t_c", "rh_pct",
          "p_hpa", "pm1_atm", "pm25_atm", "pm10_atm", "pm1_cf1", "pm25_cf1",
          "pm10_cf1", "n03", "n05", "n10", "n25", "n50", "n100",
          "pms_age_ms", "pms_good", "pms_bad", "mq_raw", "mq_mv", "mq_ok"]
OUT_COLS = ["pc_time", "session_id", "cls", "state"] + D_COLS


def ask(prompt, default=""):
    s = input(f"{prompt}" + (f" [{default}]" if default else "") + ": ").strip()
    return s or default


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


def main():
    print(__doc__.split("Keys while")[0])
    port = ask("COM port", "COM4")
    print("Classes:", ", ".join(CLASSES))
    cls = ask("What is this session (class)", "clean")
    if cls not in CLASSES:
        print(f"  (not in the list - saved as 'other:{cls}')")
        cls = f"other:{cls}"
    place = ask("Where (e.g. bedroom, terrace, roadside_main_gate)", "room")
    env = ask("indoor / outdoor", "indoor")
    dist = ask("Distance from source to sensor in metres (0 if none)", "1")
    detail = ask("What exactly (e.g. 2 incense sticks, dry neem leaves, scooter idling)", "")
    window = ask("Windows/door/fan (e.g. window open, fan off)", "")
    who = ask("Your name/initials", "ST")

    start = dt.datetime.now()
    sid = start.strftime("%Y%m%d_%H%M%S") + "_" + cls.replace(":", "-") + "_" + place.replace(" ", "-")
    folder = os.path.join("polso_data", sid)
    os.makedirs(folder, exist_ok=True)
    meta = dict(session_id=sid, cls=cls, place=place, env=env, distance_m=dist,
                detail=detail, ventilation=window, recorded_by=who,
                start_pc=start.isoformat(timespec="seconds"), port=port,
                firmware="PolSo v1.1 D-line", events=[])

    ser = serial.Serial(port, 115200, timeout=0.2)
    raw_f = open(os.path.join(folder, "raw.txt"), "w", encoding="utf-8", newline="")
    csv_f = open(os.path.join(folder, "data.csv"), "w", encoding="utf-8", newline="")
    w = csv.DictWriter(csv_f, fieldnames=OUT_COLS)
    w.writeheader()

    state = {"s": "before", "rows": 0, "last": None, "stop": False,
             "last_d": time.time(), "invalid": 0}
    lock = threading.Lock()

    def mark(kind, text=""):
        now = dt.datetime.now().isoformat(timespec="seconds")
        meta["events"].append({"pc_time": now, "event": kind, "text": text})
        raw_f.write(f"{now} # EVENT {kind} {text}\r\n")
        print(f"\n*** {now}  {kind.upper()} {text}")

    def reader():
        buf = b""
        while not state["stop"]:
            try:
                chunk = ser.read(512)
            except serial.SerialException as e:
                print("\nSERIAL ERROR:", e, "- is the board unplugged?")
                state["stop"] = True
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
                with lock:
                    raw_f.write(f"{now} {line}\r\n")
                    row = parse_d(line)
                    if row:
                        row.update(pc_time=now, session_id=sid, cls=cls, state=state["s"])
                        w.writerow(row)
                        state["rows"] += 1
                        state["last"] = row
                        state["last_d"] = time.time()
                        if not row["gas_valid"]:
                            state["invalid"] += 1
                    elif not line.startswith("D,"):
                        print("  board:", line)

    th = threading.Thread(target=reader, daemon=True)
    th.start()

    # make sure the D lines are switched on (key 'g' toggles them)
    time.sleep(3)
    if state["rows"] == 0:
        ser.write(b"g")
        time.sleep(3)
    if state["rows"] == 0:
        print("\n!! No data lines yet. Is the board running PolSo v1.1 firmware? "
              "Press g to toggle, or q to quit.")

    print(f"\nRecording to {folder}\nKeys: o=source ON  f=source OFF  #=note  q=stop\n")
    t0 = time.time()
    last_status = 0
    try:
        while not state["stop"]:
            if msvcrt and msvcrt.kbhit():
                k = msvcrt.getwch()
                if k == "q":
                    break
                elif k == "o":
                    with lock:
                        state["s"] = "on"; mark("source_on")
                elif k == "f":
                    with lock:
                        state["s"] = "after"; mark("source_off")
                elif k == "#":
                    note = input("\nnote: ")
                    with lock:
                        mark("note", note)
                else:
                    ser.write(k.encode("ascii", "ignore"))
            if time.time() - last_status > 10:
                last_status = time.time()
                r = state["last"]
                mins = (time.time() - t0) / 60
                if r:
                    warn = ""
                    if r["pms_age_ms"] > 3000: warn += "  !PMS NO DATA"
                    if time.time() - state["last_d"] > 5: warn += "  !NO LINES"
                    if not r["mq_ok"]: warn += "  !MQ"
                    print(f"[{mins:5.1f} min] {state['s']:6s} rows={state['rows']:5d} "
                          f"PM2.5={r['pm25_atm']:3d} step{r['step']} R={r['gas_r_ohm']/1000:.1f}k "
                          f"MQ={r['mq_mv']}mV T={r['t_c']:.1f} RH={r['rh_pct']:.0f}{warn}")
                else:
                    print(f"[{mins:5.1f} min] waiting for data lines...")
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        state["stop"] = True
        th.join(timeout=2)
        meta["end_pc"] = dt.datetime.now().isoformat(timespec="seconds")
        meta["rows"] = state["rows"]
        meta["invalid_gas_steps"] = state["invalid"]
        with open(os.path.join(folder, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)
        raw_f.close(); csv_f.close(); ser.close()
        print(f"\nSaved {state['rows']} rows ({state['rows']/60:.1f} min) to {folder}")
        if not any(e["event"] == "source_on" for e in meta["events"]) and cls != "clean":
            print("!! You never pressed 'o' (source ON). Write the times in meta.json by hand.")


if __name__ == "__main__":
    main()
