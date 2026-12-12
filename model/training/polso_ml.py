"""
PolSo ML core - turns recorded sessions into the SAME 25 features the STM32 computes,
then trains and tests a model on them.

  * features()  is a line-by-line Python copy of features() in polso_fw.c, so a model
    trained here sees exactly what the board sees.
  * The gas baseline is learned like the board does (mean of the compensated ln R of the
    first ~200 s of clean air per heater step), then drifts with the firmware's update rule.
  * Testing is honest: a session is tested by a model that never saw that session.

Needs numpy only.
"""
import csv
import json
import math
import os
import re

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- firmware constants
W, HOP, WARMUP_S, B0_S = 60, 30, 300, 200
PM_VALID, GAS_VALID = 0.8, 0.7
BASE_UP, BASE_DOWN = 0.0005, 1e-6
AH_REF, AMB_COEF, SELF_HEAT = 10.0, 0.005, 1.5
R_MIN, R_MAX = 100.0, 5e7
GROUP = [0, 1, 2, 3, 4, 5, 4, 3, 2, 1]
GAMMA = [0.035, 0.03335, 0.0317, 0.03005, 0.0284, 0.02675, 0.0284, 0.03005, 0.0317, 0.03335]
HEAT_C = [150, 200, 250, 300, 350, 400]           # temperature of each heater group

FEATURE_NAMES = [
    "size 0.3-0.5 um share", "size 0.5-1 um share", "size 1-2.5 um share", "size 2.5-5 um share",
    "size 5-10 um share", "size >10 um share", "particle count (log)", "PM2.5 / PM10", "PM1 / PM2.5",
    "count variability", "count skew (puffs)", "fastest count rise (5 s)",
    "gas mean change", "gas shape 150 C", "gas shape 200 C", "gas shape 250 C", "gas shape 300 C",
    "gas shape 350 C", "gas shape 400 C", "gas trend 300 C", "gas trend 200 C",
    "particles vs gas move together", "gas per particle", "humidity", "temperature"]

# The five output classes of PolSo v1 (deck) + clean background
DECK = ["background", "vehicle", "biomass", "dust", "industrial", "others"]
DECK_NAME = {"background": "Clean / background", "vehicle": "Vehicle exhaust", "biomass": "Biomass burning",
             "dust": "Dust", "industrial": "Industrial", "others": "Others"}
REC_TO_DECK = {"clean": "background", "traffic": "vehicle", "vehicle": "vehicle", "biomass": "biomass",
               "dust": "dust", "industrial": "industrial"}            # everything else -> others
TWIN_CLASSES = ["vehicle", "biomass", "dust", "industrial", "background"]


def deck_of(cls):
    return REC_TO_DECK.get(cls.split(":")[0], "others")


# ---------------------------------------------------------------- loading
NUM = ["board_ms", "step", "heat_c", "gas_r_ohm", "gas_valid", "t_c", "rh_pct", "p_hpa",
       "pm1_atm", "pm25_atm", "pm10_atm", "pm1_cf1", "pm25_cf1", "pm10_cf1",
       "n03", "n05", "n10", "n25", "n50", "n100", "pms_age_ms", "pms_good", "pms_bad",
       "mq_raw", "mq_mv", "mq_ok"]


def load_rows(folder):
    path = os.path.join(folder, "data.csv")
    with open(path, encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        cols = {k: [] for k in NUM}
        state, tstr = [], []
        for r in rd:
            try:
                vals = [float(r[k]) for k in NUM]
            except (KeyError, ValueError, TypeError):
                continue
            for k, v in zip(NUM, vals):
                cols[k].append(v)
            state.append(r.get("state", ""))
            tstr.append(r.get("pc_time", ""))
    d = {k: np.array(v, dtype=float) for k, v in cols.items()}
    d["state"] = np.array(state)
    d["pc_time"] = tstr
    d["n"] = len(state)
    return d


# ---------------------------------------------------------------- firmware replay
def ah_calc(t, rh):
    return 216.7 * (rh / 100.0 * 6.112 * np.exp(17.62 * t / (243.12 + t))) / (273.15 + t)


def replay(d):
    """Per-row gas value r (= compensated ln R minus drifting baseline), like fw_tick()."""
    n = d["n"]
    step = d["step"].astype(int)
    R, t, rh = d["gas_r_ohm"], d["t_c"], d["rh_pct"]
    gas_ok = (d["gas_valid"] > 0) & (R >= R_MIN) & (R <= R_MAX) & (step >= 0) & (step < 10)
    l = np.full(n, np.nan)
    gam = np.array(GAMMA)[np.clip(step, 0, 9)]
    l[gas_ok] = (np.log(R[gas_ok]) + gam[gas_ok] * (ah_calc(t[gas_ok], rh[gas_ok]) - AH_REF)
                 + AMB_COEF * ((t[gas_ok] - SELF_HEAT) - 25.0))
    # baseline: like the board's B0 phase, from the first ~200 s of clean ('before') air
    clean = d["state"] == "before"
    idx = np.where(clean & gas_ok)[0][:B0_S]
    if len(idx) < 30:
        idx = np.where(gas_ok)[0][:B0_S]
    base = np.zeros(10)
    for s in range(10):
        v = l[idx][step[idx] == s]
        base[s] = v.mean() if len(v) else (np.nanmean(l[idx]) if len(idx) else 0.0)
    r = np.full(n, np.nan)
    for i in range(n):
        if not gas_ok[i]:
            continue
        s = step[i]
        b = base[s]
        r[i] = l[i] - b
        if i >= WARMUP_S:
            base[s] = b + BASE_UP * (l[i] - b) if l[i] > b else b - BASE_DOWN
    pm_ok = (d["pms_age_ms"] <= 2000) & (d["pms_good"] > 0)
    return r, gas_ok, pm_ok


def window_features(d, r, gas_ok, pm_ok, a):
    """25 features of rows a..a+59 - copy of features() in polso_fw.c."""
    sl = slice(a, a + W)
    ok = pm_ok[sl]
    cum = np.stack([d[k][sl] for k in ("n03", "n05", "n10", "n25", "n50", "n100")], 1)
    pm = np.stack([d[k][sl] for k in ("pm1_cf1", "pm25_cf1", "pm10_cf1")], 1)
    f = np.zeros(25)
    npm = ok.sum()
    c = cum[ok]
    dsum = np.zeros(6)
    for b in range(5):
        dsum[b] = np.clip(c[:, b] - c[:, b + 1], 0, None).mean()
    dsum[5] = c[:, 5].mean()
    tot = dsum.sum()
    f[0:6] = np.log10(dsum / tot + 1e-4) if tot > 0 else -4.0
    m0 = c[:, 0].mean()
    pm1, pm25, pm10 = pm[ok].mean(0)
    f[6] = math.log10(1 + m0)
    f[7] = (pm25 + 1) / (pm10 + 1)
    f[8] = (pm1 + 1) / (pm25 + 1)
    dd = c[:, 0] - m0
    v2, v3 = (dd ** 2).mean(), (dd ** 3).mean()
    f[9] = math.sqrt(v2) / (m0 + 1)
    if v2 > 1e-6 * (m0 + 1) ** 2:
        f[10] = float(np.clip(v3 / (v2 * math.sqrt(v2)), -10, 10))
    lc0 = np.log10(1 + cum[:, 0])
    rises = [lc0[k] - lc0[k - 5] for k in range(5, W) if ok[k] and ok[k - 5]]
    f[11] = max(rises) if rises else 0.0
    # gas
    g_ok = gas_ok[sl]
    rr = r[sl]
    grp = np.array(GROUP)[np.clip(d["step"][sl].astype(int), 0, 9)]
    rg = np.array([rr[g_ok & (grp == g)].mean() for g in range(6)])
    M = rg.mean()
    f[12] = M
    f[13:19] = rg - M
    kk = np.arange(W) / 60.0
    for q, (g, col) in enumerate(((3, 19), (1, 20))):
        m = g_ok & (grp == g)
        if m.sum() >= 2:
            x, y = kk[m], rr[m]
            sxx = ((x - x.mean()) ** 2).sum()
            f[col] = ((x - x.mean()) * (y - y.mean())).sum() / sxx if sxx > 0 else 0.0
    m = g_ok & (grp == 3) & ok
    if m.sum() >= 3:
        x, y = lc0[m], -rr[m]
        sx, sy = x.std(), y.std()
        if sx > 1e-6 and sy > 1e-6:
            f[21] = ((x - x.mean()) * (y - y.mean())).mean() / (sx * sy)
    f[22] = -rg[3] / (0.5 + math.log10(1 + pm25))
    f[23] = d["rh_pct"][sl][g_ok].mean() / 100
    f[24] = d["t_c"][sl][g_ok].mean() / 50
    return f


def session_windows(folder, meta):
    """All 60 s windows (hop 30 s) of a session with the firmware's validity rules."""
    d = load_rows(folder)
    out = dict(X=[], start=[], state=[], valid=[], why=[])
    if d["n"] < W:
        return d, out, None
    r, gas_ok, pm_ok = replay(d)
    on_idx = np.where(d["state"] == "on")[0]
    on0 = on_idx[0] if len(on_idx) else None
    grp = np.array(GROUP)[np.clip(d["step"].astype(int), 0, 9)]
    for a in range(0, d["n"] - W + 1, HOP):
        sl = slice(a, a + W)
        sts = set(d["state"][sl])
        st_ = sts.pop() if len(sts) == 1 else "mixed"
        why = ""
        if pm_ok[sl].mean() < PM_VALID:
            why = "PMS frames missing"
        elif gas_ok[sl].mean() < GAS_VALID:
            why = "BME688 invalid"
        elif len(set(grp[sl][gas_ok[sl]])) < 6:
            why = "not all heater steps seen"
        f = window_features(d, r, gas_ok, pm_ok, a) if not why else np.full(25, np.nan)
        if not why and not np.all(np.isfinite(f)):
            why = "bad numbers"
        # first 60 s after the source is switched on are a transition
        if st_ == "on" and on0 is not None and a < on0 + 60:
            st_ = "on_start"
        out["X"].append(f); out["start"].append(a); out["state"].append(st_)
        out["valid"].append(not why); out["why"].append(why)
    out["X"] = np.array(out["X"]) if out["X"] else np.zeros((0, 25))
    return d, out, r


BG_MAX_PM25 = 150     # 'before' air dirtier than this is NOT taught as clean background
                      # (e.g. smoke left over from an earlier attempt)


def window_label(cls, state, pm25_before=None):
    """Training label of a window, or None if the window is not used for training."""
    dk = deck_of(cls)
    if state == "before":
        if dk != "background" and pm25_before is not None and pm25_before > BG_MAX_PM25:
            return None
        return "background"
    if state == "on":
        return dk
    return None            # on_start, after, mixed: transitions - not used


# ---------------------------------------------------------------- twin (simulation) model
def load_twin(path=None):
    for p in [path, os.path.join(HERE, "model_params_twin.h"),
              os.path.join(HERE, "..", "PolSo_v1_firmware", "Core", "Inc", "model_params.h")]:
        if p and os.path.exists(p):
            txt = open(p, encoding="utf-8").read()
            break
    else:
        return None

    def arr(name):
        m = re.search(name + r"\[\d+\]\s*=\s*\{([^}]*)\}", txt)
        return np.array([float(x.rstrip("f")) for x in m.group(1).replace("\n", "").split(",") if x.strip()])

    def num(name):
        return float(re.search(r"#define " + name + r"\s+([-\d.e+]+)f?", txt).group(1))
    T = dict(mu=arr("MP_MU"), isd=arr("MP_INV_SD"), W1=arr("MP_W1").reshape(32, 25), B1=arr("MP_B1"),
             W2=arr("MP_W2").reshape(16, 32), B2=arr("MP_B2"), W3=arr("MP_W3").reshape(5, 16), B3=arr("MP_B3"),
             s0=num("MP_INV_S0"), m1=num("MP_L1_M"), sh1=int(num("MP_L1_SH")), m2=num("MP_L2_M"),
             sh2=int(num("MP_L2_SH")), s3=num("MP_L3_SCALE"), thr=num("MP_CONF_THR"))
    return T


def twin_forward(T, X):
    """Bit-exact Python copy of fw_mlp_forward (int8 MLP)."""
    xs = (X - T["mu"]) * T["isd"] * T["s0"]
    q0 = np.clip(np.sign(xs) * np.floor(np.abs(xs) + 0.5), -127, 127).astype(np.int64)

    def req(acc, m, sh):
        acc = np.maximum(acc, 0)
        t = (acc * int(m) + (1 << (sh - 1))) >> sh
        return np.minimum(t, 127)
    h1 = req(q0 @ T["W1"].T.astype(np.int64) + T["B1"].astype(np.int64), T["m1"], T["sh1"])
    h2 = req(h1 @ T["W2"].T.astype(np.int64) + T["B2"].astype(np.int64), T["m2"], T["sh2"])
    lg = (h2 @ T["W3"].T.astype(np.int64) + T["B3"].astype(np.int64)) * T["s3"]
    e = np.exp(lg - lg.max(1, keepdims=True))
    return e / e.sum(1, keepdims=True)


# ---------------------------------------------------------------- small MLP (numpy)
class MLP:
    """25 -> 16 -> K network, same size class as what fits next to the twin on the STM32."""

    def __init__(self, hidden=16, l2=3e-3, epochs=600, lr=0.02, seed=0):
        self.h, self.l2, self.ep, self.lr, self.seed = hidden, l2, epochs, lr, seed

    def fit(self, X, y, classes):
        self.classes = list(classes)
        K = len(self.classes)
        yi = np.array([self.classes.index(v) for v in y])
        self.mu = X.mean(0)
        self.sd = X.std(0) + 1e-6
        Z = (X - self.mu) / self.sd
        rng = np.random.default_rng(self.seed)
        n, p = Z.shape
        self.W1 = rng.normal(0, math.sqrt(2 / p), (p, self.h)); self.b1 = np.zeros(self.h)
        self.W2 = rng.normal(0, math.sqrt(1 / self.h), (self.h, K)); self.b2 = np.zeros(K)
        Y = np.eye(K)[yi]
        cnt = np.bincount(yi, minlength=K).astype(float)
        sw = (n / (K * np.maximum(cnt, 1)))[yi]          # balance the classes
        sw /= sw.sum()
        params = [self.W1, self.b1, self.W2, self.b2]
        m = [np.zeros_like(q) for q in params]; v = [np.zeros_like(q) for q in params]
        for t in range(1, self.ep + 1):
            H = np.maximum(Z @ self.W1 + self.b1, 0)
            L = H @ self.W2 + self.b2
            P = np.exp(L - L.max(1, keepdims=True)); P /= P.sum(1, keepdims=True)
            G = (P - Y) * sw[:, None]
            gW2 = H.T @ G + self.l2 * self.W2; gb2 = G.sum(0)
            GH = (G @ self.W2.T) * (H > 0)
            gW1 = Z.T @ GH + self.l2 * self.W1; gb1 = GH.sum(0)
            for i, g in enumerate((gW1, gb1, gW2, gb2)):
                m[i] = 0.9 * m[i] + 0.1 * g; v[i] = 0.999 * v[i] + 0.001 * g * g
                params[i] -= self.lr * (m[i] / (1 - 0.9 ** t)) / (np.sqrt(v[i] / (1 - 0.999 ** t)) + 1e-8)
        return self

    def proba(self, X):
        Z = (X - self.mu) / self.sd
        H = np.maximum(Z @ self.W1 + self.b1, 0)
        L = H @ self.W2 + self.b2
        P = np.exp(L - L.max(1, keepdims=True))
        return P / P.sum(1, keepdims=True)

    def to_json(self):
        return dict(classes=self.classes, features=FEATURE_NAMES, mu=self.mu.tolist(), sd=self.sd.tolist(),
                    W1=self.W1.tolist(), b1=self.b1.tolist(), W2=self.W2.tolist(), b2=self.b2.tolist())


# ---------------------------------------------------------------- dataset + evaluation
def build_dataset(sessions):
    """sessions: list of dicts with folder, meta, ok. Returns window table."""
    rows = []
    for s in sessions:
        d, w, r = session_windows(s["folder"], s["meta"])
        s["_d"], s["_w"], s["_r"] = d, w, r
        for i in range(len(w["start"])):
            lab = window_label(s["meta"]["cls"], w["state"][i], s.get("pm25_before"))
            rows.append(dict(sid=s["meta"]["session_id"], i=i, x=w["X"][i], valid=w["valid"][i],
                             state=w["state"][i], label=lab, use=bool(w["valid"][i] and lab and s["ok"])))
    return rows


def metrics(y, p, classes):
    conf = [[int(((y == a) & (p == b)).sum()) for b in classes] for a in classes]
    per = {}
    for i, c in enumerate(classes):
        tp = conf[i][i]
        fn = sum(conf[i]) - tp
        fp = sum(conf[j][i] for j in range(len(classes))) - tp
        rec = tp / (tp + fn) if tp + fn else float("nan")
        pre = tp / (tp + fp) if tp + fp else float("nan")
        if tp == 0 and tp + fn > 0:
            f1 = 0.0                      # class present but never found: counts as 0, not skipped
        else:
            f1 = 2 * pre * rec / (pre + rec) if pre + rec and not math.isnan(pre + rec) else float("nan")
        per[c] = dict(recall=rec, precision=pre, f1=f1, n=int((y == c).sum()))
    acc = float((y == p).mean()) if len(y) else float("nan")
    f1s = [v["f1"] for v in per.values() if not math.isnan(v["f1"])]
    return dict(conf=conf, per=per, acc=acc, macro_f1=float(np.mean(f1s)) if f1s else float("nan"), n=int(len(y)))


def evaluate(rows, sessions):
    used = [r for r in rows if r["use"]]
    if not used:
        return None
    X = np.array([r["x"] for r in used]); y = np.array([r["label"] for r in used])
    sid = np.array([r["sid"] for r in used])
    classes = [c for c in DECK if c in set(y)]
    res = dict(classes=classes, n_windows=len(y),
               windows_per_class={c: int((y == c).sum()) for c in classes})
    # sessions per class: background counts sessions that contributed background windows
    sess_per = {c: len(set(sid[y == c])) for c in classes}
    res["sessions_per_class"] = sess_per
    testable = [c for c in classes if sess_per[c] >= 2]
    res["testable"] = testable
    res["untestable"] = [c for c in classes if c not in testable]

    # ---- honest test: leave one session out
    pred = np.empty(len(y), dtype=object); conf_ = np.zeros(len(y))
    for s_ in sorted(set(sid)):
        te = sid == s_; tr = ~te
        trc = [c for c in classes if c in set(y[tr])]
        if len(trc) < 2:
            pred[te] = "?"; continue
        m = MLP(seed=1).fit(X[tr], y[tr], trc)
        P = m.proba(X[te]); pred[te] = np.array(trc)[P.argmax(1)]; conf_[te] = P.max(1)
        unknown = te & ~np.isin(y, trc)      # class never seen in training -> can't be tested
        pred[unknown] = "n/a"
    mask = np.isin(y, testable)
    res["loso"] = metrics(y[mask], pred[mask], testable) if len(testable) >= 2 else None
    res["loso_all"] = dict(pred=pred.tolist(), conf=conf_.tolist())

    # ---- quick test: train on the early part of every phase, test on its later part (optimistic)
    order = {}
    for k, r in enumerate(used):
        order.setdefault((r["sid"], r["state"]), []).append(k)
    tr_i, te_i = [], []
    for ks in order.values():
        cut = int(len(ks) * 0.6)
        tr_i += ks[:cut]
        te_i += ks[cut + 1:]          # skip one window: windows overlap by 30 s
    tr_i, te_i = np.array(tr_i, dtype=int), np.array(te_i, dtype=int)
    if len(te_i) and len(set(y[tr_i])) >= 2:
        trc = [c for c in classes if c in set(y[tr_i])]
        m = MLP(seed=2).fit(X[tr_i], y[tr_i], trc)
        pq = np.array(trc)[m.proba(X[te_i]).argmax(1)]
        res["quick"] = metrics(y[te_i], pq, classes)
    else:
        res["quick"] = None

    # ---- final model on everything
    if len(classes) >= 2:
        final = MLP(seed=3).fit(X, y, classes)
        res["final"] = final
        P = final.proba(X)
        base_acc = float((np.array(classes)[P.argmax(1)] == y).mean())
        imp = []
        rng = np.random.default_rng(0)
        for j in range(X.shape[1]):
            Xp = X.copy(); Xp[:, j] = rng.permutation(Xp[:, j])
            imp.append(base_acc - float((np.array(classes)[final.proba(Xp).argmax(1)] == y).mean()))
        res["importance"] = imp
    else:
        res["final"] = None; res["importance"] = None

    # ---- the simulation-trained twin model (what is on the board now) on real data
    T = load_twin()
    if T is not None:
        P = twin_forward(T, X)
        tp = np.array(TWIN_CLASSES)[P.argmax(1)]
        tp = np.where(P.max(1) >= T["thr"], tp, "uncertain")
        tcls = [c for c in classes if c in TWIN_CLASSES]
        msk = np.isin(y, tcls)
        res["twin"] = dict(acc=float((tp[msk] == y[msk]).mean()) if msk.any() else float("nan"),
                           answered=float((tp[msk] != "uncertain").mean()) if msk.any() else float("nan"),
                           conf=[[int(((y == a) & (tp == b)).sum()) for b in TWIN_CLASSES + ["uncertain"]]
                                 for a in classes],
                           cols=TWIN_CLASSES + ["uncertain"])
    # ---- 2-D map (PCA on standardised features)
    Z = (X - X.mean(0)) / (X.std(0) + 1e-6)
    U, S, Vt = np.linalg.svd(Z, full_matrices=False)
    xy = Z @ Vt[:2].T
    res["map"] = dict(x=xy[:, 0].round(3).tolist(), y=xy[:, 1].round(3).tolist(), label=y.tolist(),
                      sid=sid.tolist(), var=(S[:2] ** 2 / (S ** 2).sum()).round(3).tolist())
    res["_idx"] = [(r["sid"], r["i"]) for r in used]
    return res
