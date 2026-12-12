"""PC model comparison on the recorded windows. Leave-one-session-out. Analysis only."""
import json, math, time, warnings
import numpy as np
import polso_studio as ps
import polso_ml as ml
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.neighbors import KNeighborsClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import f1_score, balanced_accuracy_score, confusion_matrix
warnings.filterwarnings("ignore")
OUT = "/home/claude/an/out"
SELF = 6.5   # APP_EXTRA_SELF_HEAT_C on the board


def es(t):
    return 6.112 * np.exp(17.62 * t / (243.12 + t))


# ---- board-exact replay: polso_app.c corrects T/RH before fw_tick and starts fw after the baseline
def replay_board(d):
    n = d["n"]; step = d["step"].astype(int); R = d["gas_r_ohm"]
    t = d["t_c"] - SELF
    rh = np.clip(d["rh_pct"] * es(d["t_c"]) / es(t), 0, 100)
    d["t_c_corr"], d["rh_corr"] = t, rh
    ok = (d["gas_valid"] > 0) & (R >= ml.R_MIN) & (R <= ml.R_MAX)
    gam = np.array(ml.GAMMA)[np.clip(step, 0, 9)]
    l = np.full(n, np.nan)
    l[ok] = np.log(R[ok]) + gam[ok] * (ml.ah_calc(t[ok], rh[ok]) - ml.AH_REF) + ml.AMB_COEF * ((t[ok] - ml.SELF_HEAT) - 25)
    idx = np.where(ok[:ml.B0_S])[0]          # board: first 200 heater steps = baseline
    base = np.array([l[idx][step[idx] == s].mean() if (step[idx] == s).any() else np.nanmean(l[idx]) for s in range(10)])
    r = np.full(n, np.nan)
    for i in range(n):          # board: fw.sec starts at WARMUP-60, so the baseline adapts after ~60 s
        if not ok[i]: continue
        s = step[i]; b = base[s]; r[i] = l[i] - b
        if i >= 60: base[s] = b + ml.BASE_UP * (l[i] - b) if l[i] > b else b - ml.BASE_DOWN
    pm_ok = np.r_[True, np.diff(d["pms_good"]) > 0]   # board: a NEW frame arrived this second
    mq = d["mq_mv"]; mok = (d["mq_ok"] > 0) & (mq > 0)
    mq0 = mq[:ml.B0_S][mok[:ml.B0_S]].mean()
    mq_ln = np.where(mok, np.log(np.maximum(mq, 1) / mq0), 0.0)
    return r, ok, pm_ok, mq_ln


def win_extra(d, mq_ln, a):
    x = mq_ln[a:a + 60]; k = np.arange(60)
    slope = ((k - k.mean()) * (x - x.mean())).sum() / ((k - k.mean()) ** 2).sum() * 60
    cum = np.stack([d[c][a:a + 60] for c in ("n03", "n05", "n10", "n25", "n50", "n100")], 1)
    dd = np.zeros(6)
    for b in range(5): dd[b] = np.clip(cum[:, b] - cum[:, b + 1], 0, None).mean()
    dd[5] = cum[:, 5].mean()
    return [x.mean(), slope], dd / max(dd.sum(), 1e-9)


def build():
    S = ps.all_sessions(); T = ml.load_twin()
    X, P6, MQ, y, sid, state, cls, start = [], [], [], [], [], [], [], []
    for s in S:
        if not s["ok"]: continue
        d = ml.load_rows(s["folder"]); r, gok, pok, mq_ln = replay_board(d)
        dd = dict(d); dd["t_c"] = d["t_c_corr"]; dd["rh_pct"] = d["rh_corr"]
        on = np.where(d["state"] == "on")[0]; on0 = on[0] if len(on) else None
        grp = np.array(ml.GROUP)[np.clip(d["step"].astype(int), 0, 9)]
        for a in range(0, d["n"] - 59, 30):
            sl = slice(a, a + 60); sts = set(d["state"][sl])
            if len(sts) != 1: continue
            stt = sts.pop()
            if stt == "on" and a < on0 + 60: continue
            lab = ml.window_label(s["meta"]["cls"], stt, s.get("pm25_before"))
            if lab is None: continue
            if pok[sl].mean() < .8 or gok[sl].mean() < .7 or len(set(grp[sl][gok[sl]])) < 6: continue
            f = ml.window_features(dd, r, gok, pok, a)
            if not np.all(np.isfinite(f)): continue
            m2, p6 = win_extra(d, mq_ln, a)
            X.append(f); MQ.append(m2); P6.append(p6); y.append(lab); sid.append(s["meta"]["session_id"]); state.append(stt)
            cls.append(s["meta"]["cls"]); start.append(a)
    X = np.array(X); MQ = np.array(MQ); P6 = np.array(P6)
    xs = (X - T["mu"]) * T["isd"] * T["s0"]
    q0 = np.clip(np.sign(xs) * np.floor(np.abs(xs) + .5), -127, 127).astype(np.int64)
    rq = lambda acc, m, sh: np.minimum((np.maximum(acc, 0) * int(m) + (1 << (sh - 1))) >> sh, 127)
    h1 = rq(q0 @ T["W1"].T.astype(np.int64) + T["B1"].astype(np.int64), T["m1"], T["sh1"])
    H2 = rq(h1 @ T["W2"].T.astype(np.int64) + T["B2"].astype(np.int64), T["m2"], T["sh2"]).astype(float)
    return dict(X=X, MQ=MQ, P6=P6, H2=H2, y=np.array(y), sid=np.array(sid), state=np.array(state), cls=np.array(cls),
                start=np.array(start), twinP=ml.twin_forward(T, X))


def nmf(P6, E):
    m = E.mean(0); w = 1 / (m + 1e-3); A = E * w; Y = P6 * w
    L = (A ** 2).sum(); a = np.full((len(P6), 3), 1 / 3)
    for _ in range(80):
        r = a @ A - Y; a = np.maximum(a - (r @ A.T) / L, 0)
    s = a.sum(1, keepdims=True); return np.where(s > 0, a / np.maximum(s, 1e-12), 1 / 3)


CLASSES = ["background", "vehicle", "biomass", "dust", "others"]


def featset(D, name, tr):
    X, MQ, P6, H2 = D["X"], D["MQ"], D["P6"], D["H2"]
    y = D["y"]
    def nm():
        E = np.array([P6[tr & (y == c)].mean(0) if (tr & (y == c)).any() else np.full(6, 1 / 6) for c in ("dust", "biomass", "vehicle")])
        return nmf(P6, E)
    return {"PM only (f0-f11)": lambda: X[:, :12], "Gas only (f12-f22)": lambda: X[:, 12:23],
            "MQ only (2)": lambda: MQ, "PM + gas (25 STM32)": lambda: X,
            "25 STM32 + MQ": lambda: np.hstack([X, MQ]), "25 STM32 + MQ + NMF": lambda: np.hstack([X, MQ, nm()]),
            "Twin trunk16 + MQ + NMF (board head)": lambda: np.hstack([H2, MQ, nm()])}[name]()


def mk(model):
    if model == "LogReg": return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=3000, class_weight="balanced"))
    if model == "kNN-5": return make_pipeline(StandardScaler(), KNeighborsClassifier(5))
    if model == "RandomForest": return RandomForestClassifier(100, max_depth=8, class_weight="balanced", random_state=0, n_jobs=2)
    if model == "MLP 16": return "mlp"


def loso(D, fs, model, temporal=0, ema=False):
    y, sid = D["y"], D["sid"]; pred = np.empty(len(y), object); prob = np.zeros((len(y), len(CLASSES)))
    for s in np.unique(sid):
        te = sid == s; tr = ~te
        F = featset(D, fs, tr)
        if temporal:          # stack previous windows of the same session/state (lightweight temporal context)
            Fs = [F]
            for k in range(1, temporal + 1):
                prev = np.roll(F, k, 0); same = (np.roll(sid, k) == sid) & (np.roll(D["state"], k) == D["state"]) & (np.roll(D["start"], k) == D["start"] - 30 * k)
                prev[~same] = F[~same]; Fs.append(prev)
            F = np.hstack(Fs)
        cls_tr = [c for c in CLASSES if (y[tr] == c).any()]
        m = mk(model)
        if m == "mlp":
            m = ml.MLP(hidden=16, seed=1).fit(F[tr], y[tr], cls_tr); P = m.proba(F[te])
        else:
            m.fit(F[tr], y[tr]); P = m.predict_proba(F[te]); cls_tr = list(m.classes_)
        Pf = np.zeros((te.sum(), len(CLASSES)))
        for j, c in enumerate(cls_tr): Pf[:, CLASSES.index(c)] = P[:, j]
        if ema:             # firmware's probability smoothing (FW_PROB_EMA = 0.5) along time
            idx = np.where(te)[0]
            for k in range(1, len(idx)):
                if D["state"][idx[k]] == D["state"][idx[k - 1]] and D["start"][idx[k]] == D["start"][idx[k - 1]] + 30:
                    Pf[k] = .5 * Pf[k - 1] + .5 * Pf[k]
        prob[te] = Pf; pred[te] = np.array(CLASSES)[Pf.argmax(1)]
    return pred, prob


def score(D, pred):
    y = D["y"]; sid = D["sid"]
    out = dict(acc=float((pred == y).mean()), macro_f1=float(f1_score(y, pred, labels=CLASSES, average="macro", zero_division=0)),
               bal_acc=float(balanced_accuracy_score(y, pred)),
               per_class={c: float(f1_score(y, pred, labels=[c], average="macro", zero_division=0)) for c in CLASSES},
               recall={c: float(((pred == c) & (y == c)).sum() / max((y == c).sum(), 1)) for c in CLASSES})
    # session-level: majority vote over the source-on windows of each source session
    votes = []
    for s in np.unique(sid):
        m = (sid == s) & (D["state"] == "on")
        if m.any():
            vals, cnt = np.unique(pred[m], return_counts=True); votes.append(vals[cnt.argmax()] == y[m][0])
    out["session_vote_acc"] = float(np.mean(votes)); out["n_source_sessions"] = len(votes)
    # bootstrap CI over sessions
    rng = np.random.default_rng(0); us = np.unique(sid); bs = []
    for _ in range(300):
        pick = rng.choice(us, len(us)); idx = np.concatenate([np.where(sid == u)[0] for u in pick])
        bs.append(f1_score(y[idx], pred[idx], labels=CLASSES, average="macro", zero_division=0))
    out["macro_f1_ci"] = [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]
    out["conf"] = confusion_matrix(y, pred, labels=CLASSES).tolist()
    return out


if __name__ == "__main__":
    t0 = time.time(); D = build()
    print("windows", len(D["y"]), {c: int((D["y"] == c).sum()) for c in CLASSES}, "sessions", len(set(D["sid"])), f"{time.time()-t0:.1f}s")
    res = {}
    tw = np.array(ml.TWIN_CLASSES)[D["twinP"].argmax(1)]
    res["Simulation model now on STM32 (no retraining)"] = score(D, np.where(np.isin(tw, CLASSES), tw, "background"))
    runs = [("PM only (f0-f11)", "LogReg", 0, False), ("Gas only (f12-f22)", "LogReg", 0, False), ("MQ only (2)", "LogReg", 0, False),
            ("PM + gas (25 STM32)", "LogReg", 0, False), ("25 STM32 + MQ", "LogReg", 0, False), ("25 STM32 + MQ + NMF", "LogReg", 0, False),
            ("Twin trunk16 + MQ + NMF (board head)", "LogReg", 0, False),
            ("25 STM32 + MQ", "kNN-5", 0, False), ("25 STM32 + MQ", "RandomForest", 0, False), ("25 STM32 + MQ", "MLP 16", 0, False),
            ("25 STM32 + MQ", "LogReg", 2, False), ("25 STM32 + MQ", "LogReg", 0, True), ("25 STM32 + MQ", "MLP 16", 0, True),
            ("25 STM32 + MQ", "RandomForest", 0, True)]
    for fs, mdl, tmp, ema in runs:
        key = f"{fs} | {mdl}" + (f" | +{tmp} prev windows" if tmp else "") + (" | EMA smoothing" if ema else "")
        pred, prob = loso(D, fs, mdl, tmp, ema); res[key] = score(D, pred)
        r = res[key]; print(f"{key:70s} acc {r['acc']:.3f} mF1 {r['macro_f1']:.3f} [{r['macro_f1_ci'][0]:.2f},{r['macro_f1_ci'][1]:.2f}] bal {r['bal_acc']:.3f} vote {r['session_vote_acc']:.2f} | " + " ".join(f"{c[:4]} {v:.2f}" for c, v in r["per_class"].items()))
    json.dump(res, open(OUT + "/models.json", "w"), indent=1)
    np.savez(OUT + "/windows.npz", **{k: v for k, v in D.items()})
