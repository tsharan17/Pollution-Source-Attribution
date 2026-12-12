import numpy as np, json, polso_studio as ps, polso_ml as ml
from sklearn.linear_model import LogisticRegression
# firmware class slots: 0 VEH 1 BIO 2 DUST 3 OTHERS (was industrial) 4 CLEAN
SLOT = {"vehicle": 0, "biomass": 1, "dust": 2, "others": 3, "background": 4}
NAMES = ["VEHICLE", "BIOMASS", "DUST", "OTHERS", "CLEAN"]
rows = []
for s in ps.all_sessions():
    if not s["ok"]: continue
    sid = s["meta"]["session_id"]; d = ml.load_rows(s["folder"])
    C = np.loadtxt(f"/home/claude/fw/par/{sid}.txt.out", ndmin=2)
    on = np.where(d["state"] == "on")[0]; on0 = on[0] if len(on) else None
    for r in C:
        a = int(r[0]) - 59
        if a < 0: continue
        st = set(d["state"][a:a + 60])
        if len(st) != 1: continue
        st = st.pop()
        if st == "on" and a < on0 + 60: continue
        lab = ml.window_label(s["meta"]["cls"], st, s.get("pm25_before"))
        if lab is None: continue
        rows.append(dict(sid=sid, a=a, y=SLOT[lab], emb=r[26:42], mq=r[42:44], p6=r[44:50]))
sid = np.array([r["sid"] for r in rows]); y = np.array([r["y"] for r in rows])
EMB = np.array([r["emb"] for r in rows]); MQF = np.array([r["mq"] for r in rows]); P6 = np.array([r["p6"] for r in rows]); A = np.array([r["a"] for r in rows])
print("windows", len(y), np.bincount(y))

def nmf(P, E):                                   # same steps as nmf_shares() in polso_app.c
    m = E.mean(0); w = 1 / (m + 1e-3); Aw = E * w; Y = P * w; L = (Aw ** 2).sum(); a = np.full((len(P), 3), 1 / 3)
    for _ in range(80):
        r = a @ Aw - Y; a = np.maximum(a - (r @ Aw.T) / L, 0)
    s = a.sum(1, keepdims=True); return np.where(s > 0, a / np.where(s > 0, s, 1), 1 / 3)

def fit(tr, Cr=0.5):
    E = np.array([P6[tr & (y == c)].mean(0) for c in (2, 1, 0)])          # dust, combustion, diesel = NMF_CLASS
    H = np.hstack([EMB, MQF, nmf(P6, E)])
    mu = H[tr].mean(0); sd = H[tr].std(0); floor = np.r_[np.full(16, 2.0), np.full(5, 0.05)]; sd = np.maximum(sd, floor)
    Z = (H - mu) / sd
    m = LogisticRegression(C=Cr, max_iter=5000, class_weight="balanced").fit(Z[tr], y[tr])
    W = np.zeros((5, 21)); b = np.full(5, -30.0)                           # an absent class can never win
    for j, c in enumerate(m.classes_): W[c] = m.coef_[j]; b[c] = m.intercept_[j]
    cn = np.array([(tr & (y == c)).sum() for c in range(5)])
    cmean = np.array([Z[tr & (y == c)].mean(0) if cn[c] else np.zeros(21) for c in range(5)])
    cvar = np.array([Z[tr & (y == c)].var(0) if cn[c] else np.ones(21) for c in range(5)])
    dist = lambda z, c: np.sqrt(((z - cmean[c]) ** 2 / (cvar[c] + 0.05)).sum(-1) / 21)
    dself = np.array([dist(Z[i], y[i]) for i in np.where(tr)[0]])
    p95 = np.sort(dself)[int(0.95 * (len(dself) - 1))]
    return dict(E=E, mu=mu, sd=sd, W=W, b=b, cn=cn, cmean=cmean, cvar=cvar, p95=p95, dist=dist, H=H, Z=Z)

def decide(M, idx, thr, tau_mult):
    """the board's on_window(): softmax -> EMA 0.5 -> confidence threshold -> novelty gate"""
    out = []; prev = None
    for k, i in enumerate(idx):
        z = M["Z"][i]; lg = M["W"] @ z + M["b"]; p = np.exp(lg - lg.max()); p /= p.sum()
        cont = k > 0 and sid[i] == sid[idx[k - 1]] and A[i] == A[idx[k - 1]] + 30
        p = 0.5 * prev + 0.5 * p if (cont and prev is not None) else p; prev = p
        best = int(p.argmax()); lab = best if p[best] >= thr else -1        # -1 = UNCERTAIN
        tau = max(1.5, tau_mult * M["p95"])
        dmin = min(M["dist"](z, c) for c in range(5) if M["cn"][c])
        if dmin > tau: lab = -2                                             # -2 = UNKNOWN
        out.append(lab)
    return np.array(out)

res = {}
for thr in (0.95, 0.8, 0.6, 0.0):
    for tm in (1.5, 2.0, 99):
        pred = np.empty(len(y), int)
        for s_ in np.unique(sid):
            te = sid == s_; M = fit(~te); idx = np.where(te)[0]; pred[idx] = decide(M, idx, thr, tm)
        ans = pred >= 0; right = (pred == y)
        f1 = []
        for c in range(5):
            tp = ((pred == c) & (y == c)).sum(); fp = ((pred == c) & (y != c)).sum(); fn = ((pred != c) & (y == c)).sum()
            f1.append(2 * tp / max(2 * tp + fp + fn, 1))
        votes = []
        for s_ in np.unique(sid):
            m = (sid == s_) & (y != 4)
            if m.any():
                v = pred[m]; v = v[v >= 0]; votes.append(len(v) > 0 and np.bincount(v, minlength=5).argmax() == y[m][0])
        res[(thr, tm)] = dict(answered=ans.mean(), acc_all=right.mean(), acc_answered=right[ans].mean(), macro_f1=np.mean(f1),
                             f1=[round(x, 2) for x in f1], unknown=(pred == -2).mean(), uncertain=(pred == -1).mean(), vote=np.mean(votes), nvote=len(votes))
        r = res[(thr, tm)]
        print(f"thr {thr:4.2f} tau x{tm:<4} answered {r['answered']:.2f}  right(all) {r['acc_all']:.3f}  right(when answered) {r['acc_answered']:.3f}  macroF1 {r['macro_f1']:.3f}  UNK {r['unknown']:.2f} UNC {r['uncertain']:.2f}  sessions {r['vote']*r['nvote']:.0f}/{r['nvote']}  F1 {r['f1']}", flush=True)
np.savez("/home/claude/an/out/final_data.npz", EMB=EMB, MQF=MQF, P6=P6, y=y, sid=sid, A=A)

print("--- threshold choice")
for thr in (0.5, 0.4):
    pred = np.empty(len(y), int)
    for s_ in np.unique(sid):
        te = sid == s_; M = fit(~te); idx = np.where(te)[0]; pred[idx] = decide(M, idx, thr, 2.0)
    ans = pred >= 0
    f1 = [2*((pred==c)&(y==c)).sum()/max(2*((pred==c)&(y==c)).sum()+((pred==c)&(y!=c)).sum()+((pred!=c)&(y==c)).sum(),1) for c in range(5)]
    print(f"thr {thr} answered {ans.mean():.2f} right(all) {(pred==y).mean():.3f} right(answered) {(pred==y)[ans].mean():.3f} macroF1 {np.mean(f1):.3f}")
print("--- does the UNKNOWN gate catch a class it never saw? (leave one class out)")
for hold in range(4):
    for tm in (1.5, 2.0):
        tr = y != hold; M = fit(tr); idx = np.where(y == hold)[0]; idx2 = np.where(y != hold)[0]
        ph = decide(M, idx, 0.5, tm); pk = decide(M, idx2, 0.5, tm)
        print(f"unseen {NAMES[hold]:8s} tau x{tm}: flagged UNKNOWN {np.mean(ph==-2):.2f} | false UNKNOWN on known classes {np.mean(pk==-2):.2f}")
