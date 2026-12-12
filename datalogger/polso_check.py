"""
PolSo session checker  -  python polso_check.py
Looks at every folder in polso_data/, tells you which sessions are good,
which need redoing, and how many good sessions you have per class.
Also writes polso_data/all_sessions.csv (all good sessions in one file).
"""
import csv
import glob
import json
import os
from collections import defaultdict

MIN_BEFORE, MIN_ON, MIN_AFTER = 5, 5, 5      # minutes needed in each part


def check(folder):
    meta = json.load(open(os.path.join(folder, "meta.json"), encoding="utf-8"))
    rows = list(csv.DictReader(open(os.path.join(folder, "data.csv"), encoding="utf-8")))
    probs = []
    if not rows:
        return meta, rows, ["no data rows"], {}
    secs = defaultdict(int)
    for r in rows:
        secs[r["state"]] += 1
    mins = {k: v / 60 for k, v in secs.items()}
    gaps = 0
    prev = None
    for r in rows:
        ms = int(r["board_ms"])
        if prev is not None and (ms - prev > 3000 or ms < prev):
            gaps += 1
        prev = ms
    valid = sum(int(r["gas_valid"]) for r in rows) / len(rows)
    pms_bad = sum(1 for r in rows if int(r["pms_age_ms"]) > 3000) / len(rows)
    mq_bad = sum(1 for r in rows if r["mq_ok"] == "0") / len(rows)

    if meta["cls"] == "clean":
        if len(rows) < 15 * 60: probs.append("clean session shorter than 15 min")
    else:
        if mins.get("before", 0) < MIN_BEFORE: probs.append(f"'before' only {mins.get('before',0):.1f} min")
        if mins.get("on", 0) < MIN_ON: probs.append(f"'on' only {mins.get('on',0):.1f} min")
        if mins.get("after", 0) < MIN_AFTER: probs.append(f"'after' only {mins.get('after',0):.1f} min")
    if gaps: probs.append(f"{gaps} gaps/resets in the data")
    if valid < 0.9: probs.append(f"gas valid only {valid:.0%}")
    if pms_bad > 0.05: probs.append(f"PMS missing {pms_bad:.0%} of the time")
    if mq_bad > 0.05: probs.append(f"MQ not ready {mq_bad:.0%} of the time")
    stats = dict(total=len(rows) / 60, valid=valid, **{f"m_{k}": v for k, v in mins.items()})
    return meta, rows, probs, stats


def main():
    folders = sorted(f for f in glob.glob("polso_data/*") if os.path.isdir(f)
                     and os.path.exists(os.path.join(f, "meta.json")))
    if not folders:
        print("No sessions found in polso_data/"); return
    good = defaultdict(list)
    all_rows = []
    print(f"{'session':45s} {'min':>5s} {'bef':>4s} {'on':>4s} {'aft':>4s}  result")
    for f in folders:
        meta, rows, probs, st = check(f)
        ok = not probs
        print(f"{meta['session_id'][:45]:45s} {st.get('total',0):5.1f} "
              f"{st.get('m_before',0):4.1f} {st.get('m_on',0):4.1f} {st.get('m_after',0):4.1f}  "
              + ("GOOD" if ok else "REDO: " + "; ".join(probs)))
        if ok:
            good[meta["cls"]].append(meta["session_id"])
            for r in rows:
                r["place"] = meta["place"]; r["env"] = meta["env"]
            all_rows += rows
    print("\nGood sessions per class (target: at least 3 each, on different days/places):")
    for c, s in sorted(good.items()):
        days = {x[:8] for x in s}
        print(f"  {c:15s} {len(s):3d} sessions on {len(days)} day(s)")
    if all_rows:
        out = "polso_data/all_sessions.csv"
        with open(out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(all_rows[0].keys()))
            w.writeheader(); w.writerows(all_rows)
        print(f"\nWrote {len(all_rows)} rows to {out}")


if __name__ == "__main__":
    main()
