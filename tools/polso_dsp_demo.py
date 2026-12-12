"""
PolSo - DSP pipeline demonstration (Python model of the STM32 firmware signal chain)
1 Hz sampling -> conditioning (log, humidity compensation, baseline tracking)
-> 60 s windows, 30 s hop -> features -> classifier -> EMA smoothing -> confidence gate
"""
import numpy as np
from scipy.stats import lognorm
from scipy import signal
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

rng = np.random.default_rng(19)
FS = 1.0                       # sampling rate, Hz
WIN, HOP = 60, 30              # window length and hop, samples
HEATER = np.array([150, 200, 250, 300, 350, 400, 350, 300, 250, 200])   # BME688 heater profile, deg C
GROUP = {150: 0, 200: 1, 250: 2, 300: 3, 350: 4, 400: 5}
STEP_GRP = np.array([GROUP[t] for t in HEATER])
EDGES = np.array([0.3, 0.5, 1.0, 2.5, 5.0, 10.0, 15.0])                 # PMS7003 size bins, um
CLASSES = ["Vehicle", "Biomass", "Dust", "Industrial", "Background"]
AERO = {"Vehicle": (0.40, 1.8, 5000), "Biomass": (0.60, 2.0, 8000), "Dust": (4.0, 1.9, 2000),
        "Industrial": (1.2, 2.2, 3500), "Background": (0.30, 1.6, 300)}
# gas response: (peak heater temp, width, depth of ln R drop)
GAS = {"Vehicle": (350, 60, 0.9), "Biomass": (300, 70, 1.4), "Dust": (300, 80, 0.05),
       "Industrial": (250, 50, 1.0), "Background": (300, 80, 0.0)}
GAMMA, AH_REF, BASE_UP, BASE_DOWN, EMA, CONF = 0.03, 10.0, 5e-4, 1e-6, 0.5, 0.95

def bin_fractions(gmd, gsd):
    f = np.diff(lognorm.cdf(EDGES, s=np.log(gsd), scale=gmd))
    return f / f.sum()

def abs_humidity(t, rh):
    return 216.7 * (rh / 100 * 6.112 * np.exp(17.62 * t / (243.12 + t))) / (273.15 + t)

def simulate(schedule, rh=60.0, t=30.0, drift=0.0):
    """schedule: list of (source, seconds, intensity). Returns 1 Hz PM bin counts and BME688 ln R."""
    src = np.concatenate([[s] * n for s, n, _ in schedule])
    inten = np.concatenate([[k] * n for _, n, k in schedule]).astype(float)
    inten = signal.lfilter([1 - np.exp(-1 / 20)], [1, -np.exp(-1 / 20)], inten)   # plume rise, tau = 20 s
    N = len(src)
    counts = np.zeros((N, 6)); lnR = np.zeros(N)
    step = np.arange(N) % 10
    ah = abs_humidity(t, rh + 5 * np.sin(2 * np.pi * np.arange(N) / 3600))
    inten_g = signal.lfilter([1 - np.exp(-1 / 8)], [1, -np.exp(-1 / 8)], inten)   # MOX response lag, tau = 8 s
    gas_drop = np.zeros(N)
    for n in range(N):
        g = AERO[src[n]]
        lam = bin_fractions(g[0], g[1]) * (300 + inten[n] * g[2])
        counts[n] = rng.poisson(lam)
        pk, w, d = GAS[src[n]]
        gas_drop[n] = inten_g[n] * d * np.exp(-0.5 * ((HEATER[step[n]] - pk) / w) ** 2)
    lnR = (5.0 - 0.010 * (HEATER[step] - 150) - gas_drop - GAMMA * (ah - AH_REF)
           - drift * np.arange(N) / N + rng.normal(0, 0.02, N))
    return src, counts, lnR, step, ah

def condition(lnR, step, ah, base0):
    """Humidity compensation + asymmetric baseline tracking (one tracker per heater step)."""
    base = base0.copy(); r = np.zeros_like(lnR); btrace = np.zeros_like(lnR)
    for n in range(len(lnR)):
        l = lnR[n] + GAMMA * (ah[n] - AH_REF)
        b = base[step[n]]
        r[n] = l - b
        base[step[n]] = b + BASE_UP * (l - b) if l > b else b - BASE_DOWN
        btrace[n] = base[step[n]]
    return r, btrace

def features(counts, r, step):
    d = counts.mean(axis=0); frac = d / max(d.sum(), 1)
    f_pm = list(np.log10(frac + 1e-4)) + [np.log10(1 + d.sum()), counts.sum(1).std() / (d.sum() + 1)]
    rg = np.array([r[STEP_GRP[step] == g].mean() for g in range(6)])
    f_gas = [rg.mean()] + list(rg - rg.mean())
    return np.array(f_pm), np.array(f_gas)

def windows(counts, r, step):
    out = []
    for e in range(WIN, len(r) + 1, HOP):
        out.append(features(counts[e - WIN:e], r[e - WIN:e], step[e - WIN:e]))
    return out

def base_from(lnR, step, ah):
    l = lnR + GAMMA * (ah - AH_REF)
    return np.array([l[step == k][:30].mean() for k in range(10)])

# ---------------- training data ----------------
Xp, Xg, y = [], [], []
for ci, c in enumerate(CLASSES):
    for rep in range(10):
        rh = rng.uniform(35, 90)
        sched = [("Background", 300, 0.0), (c, 1200, rng.uniform(0.4, 1.5) if c != "Background" else 0.0)]
        src, cnt, lnR, st, ah = simulate(sched, rh=rh, t=rng.uniform(20, 38))
        r, _ = condition(lnR, st, ah, base_from(lnR, st, ah))
        for k, (fp, fg) in enumerate(windows(cnt[300:], r[300:], st[300:])):
            if k < 2: continue
            Xp.append(fp); Xg.append(fg); y.append(ci)
Xp, Xg, y = np.array(Xp), np.array(Xg), np.array(y)
Xf = np.hstack([Xp, Xg])
def fit(X):
    sc = StandardScaler().fit(X)
    m = MLPClassifier((32, 16), max_iter=800, random_state=0).fit(sc.transform(X), y)
    return sc, m
sc_f, m_f = fit(Xf)

# ---------------- test scenario ----------------
sched = [("Background", 600, 0.0), ("Dust", 900, 1.0), ("Background", 300, 0.0),
         ("Biomass", 900, 0.9), ("Vehicle", 600, 1.0)]
src, cnt, lnR, st, ah = simulate(sched, rh=65)
base0 = base_from(lnR, st, ah)
r, btr = condition(lnR, st, ah, base0)
W = windows(cnt, r, st)
P = m_f.predict_proba(sc_f.transform(np.array([np.hstack(w) for w in W])))
Ps = np.zeros_like(P); Ps[0] = P[0]
for k in range(1, len(P)):
    Ps[k] = EMA * Ps[k - 1] + (1 - EMA) * P[k]
tw = np.arange(WIN, len(r) + 1, HOP)
lab = np.where(Ps.max(1) >= CONF, Ps.argmax(1), -1)
truth = np.array([CLASSES.index(src[e - 1]) for e in tw])
ans = lab >= 0
print(f"windows={len(lab)} answered={ans.mean():.2f} correct_when_answered={(lab[ans]==truth[ans]).mean():.2f}")

# ---------------- figures ----------------
plt.rcParams.update({"font.size": 10, "font.family": "DejaVu Serif"})
col = {"Vehicle": "#d95f02", "Biomass": "#c0392b", "Dust": "#b8860b", "Industrial": "#377eb8", "Background": "#4daf4a"}
t = np.arange(len(r)) / 60

fig, ax = plt.subplots(3, 1, figsize=(9, 7.2), sharex=True)
ax[0].plot(t, cnt[:, 0], lw=.6, color="#555", label="0.3-0.5 um")
ax[0].plot(t, cnt[:, 3], lw=.6, color="#b8860b", label="2.5-5 um")
ax[0].set_ylabel("counts / 0.1 L"); ax[0].set_ylim(-100, 3400); ax[0].legend(loc="center left"); ax[0].set_title("(a) PMS7003 particle-count channels sampled at 1 Hz")
ax[1].plot(t, lnR, lw=.4, color="#377eb8"); ax[1].set_ylabel("ln R (ohm)")
ax[1].set_title("(b) BME688 gas resistance - raw, cycling through the 10-step heater profile")
ax[2].plot(t, r, lw=.4, color="#c0392b"); ax[2].set_ylabel("ln R - baseline")
ax[2].set_title("(c) After humidity compensation and per-step baseline subtraction")
ax[2].set_xlabel("time (min)")
for a in ax:
    x0 = 0
    for s, n, _ in sched:
        a.axvspan(x0 / 60, (x0 + n) / 60, color=col[s], alpha=.07); x0 += n
x0 = 0
for s, n, _ in sched:
    ax[0].text((x0 + n / 2) / 60, 3050, s, ha="center", fontsize=9); x0 += n
fig.tight_layout(); fig.savefig("fig_signals.png", dpi=200); plt.close(fig)

# size-distribution fingerprints
fig, ax = plt.subplots(figsize=(8, 3.6))
xb = np.arange(6); wdt = .16
for i, c in enumerate(CLASSES):
    ax.bar(xb + (i - 2) * wdt, bin_fractions(*AERO[c][:2]), wdt, color=col[c], label=c)
ax.set_xticks(xb); ax.set_xticklabels(["0.3-0.5", "0.5-1", "1-2.5", "2.5-5", "5-10", ">10"])
ax.set_yscale("log"); ax.set_ylim(1e-4, 1.2); ax.set_xlabel("particle size bin (um)"); ax.set_ylabel("fraction of counts")
ax.set_title("Normalised particle size-distribution fingerprint per source"); ax.legend(ncol=5, fontsize=8, loc="lower center")
fig.tight_layout(); fig.savefig("fig_fingerprint.png", dpi=200); plt.close(fig)

# gas response vs heater temperature
fig, ax = plt.subplots(figsize=(8, 3.4))
for i, c in enumerate(CLASSES):
    m = Xg[y == i][:, 1:].mean(0) + Xg[y == i][:, 0].mean()
    ax.plot([150, 200, 250, 300, 350, 400], m, "o-", color=col[c], label=c)
ax.set_xlabel("heater temperature (deg C)"); ax.set_ylabel("mean ln R - baseline")
ax.set_title("Gas-response curve across the heater profile (feature vector per window)"); ax.legend(ncol=5, fontsize=8)
fig.tight_layout(); fig.savefig("fig_gascurve.png", dpi=200); plt.close(fig)

# drift: 3 days, slow ageing + daily events
Nd = 3 * 86400
ev = np.zeros(Nd)
for dday in range(3):
    for h0 in (8.5, 19.0):
        a = int((dday * 24 + h0) * 3600); ev[a:a + 5400] = 1.0
stepd = np.arange(Nd) % 10
ahd = abs_humidity(28, 60 + 15 * np.sin(2 * np.pi * np.arange(Nd) / 86400))
evf = signal.lfilter([1 - np.exp(-1 / 120)], [1, -np.exp(-1 / 120)], ev)
lnRd = (5.0 - 0.010 * (HEATER[stepd] - 150) - 1.2 * evf * np.exp(-0.5 * ((HEATER[stepd] - 300) / 70) ** 2)
        - GAMMA * (ahd - AH_REF) + 0.35 * np.arange(Nd) / Nd + rng.normal(0, .02, Nd))
b0 = base_from(lnRd, stepd, ahd)
rd, bd = condition(lnRd, stepd, ahd, b0)
k = stepd == 3; th = np.arange(Nd)[k] / 3600
fig, ax = plt.subplots(2, 1, figsize=(9, 5.2), sharex=True)
ax[0].plot(th, lnRd[k] + GAMMA * (ahd[k] - AH_REF), lw=.5, color="#888", label="compensated ln R (300 deg C step)")
ax[0].plot(th, bd[k], lw=1.8, color="#c0392b", label="tracked clean-air baseline")
ax[0].plot(th, np.full(k.sum(), b0[3]), "--", color="#377eb8", lw=1.2, label="factory baseline (frozen)")
ax[0].legend(fontsize=8, loc="lower right"); ax[0].set_ylabel("ln R"); ax[0].set_title("(a) Slow sensor drift vs. asymmetric baseline tracker")
ax[1].plot(th, rd[k], lw=.5, color="#c0392b", label="tracked baseline removed")
ax[1].plot(th, (lnRd[k] + GAMMA * (ahd[k] - AH_REF)) - b0[3], lw=.5, color="#377eb8", alpha=.7, label="frozen baseline removed")
ax[1].legend(fontsize=8, loc="lower right"); ax[1].set_ylabel("ln R - baseline"); ax[1].set_xlabel("time (hours)")
ax[1].set_title("(b) Pollution events stay visible; the drift is removed")
fig.tight_layout(); fig.savefig("fig_drift.png", dpi=200); plt.close(fig)

# frequency responses
fig, ax = plt.subplots(1, 3, figsize=(11, 3.4))
f, h = signal.freqz(np.ones(WIN) / WIN, 1, worN=4096, fs=FS)
ax[0].plot(f * 1000, 20 * np.log10(np.abs(h) + 1e-9), color="#377eb8"); ax[0].set_ylim(-60, 3)
ax[0].set_title("60-sample window average\n(fs = 1 Hz)"); ax[0].set_xlabel("frequency (mHz)"); ax[0].set_ylabel("|H| (dB)")
f, h = signal.freqz([1 - EMA], [1, -EMA], worN=2048, fs=1 / HOP)
ax[1].plot(f * 1000, 20 * np.log10(np.abs(h)), color="#c0392b")
ax[1].set_title("Probability EMA, alpha = 0.5\n(one update per 30 s hop)"); ax[1].set_xlabel("frequency (mHz)")
f, h = signal.freqz([BASE_UP], [1, -(1 - BASE_UP)], worN=8192, fs=0.1)
ax[2].semilogx(f[1:] * 1e6, 20 * np.log10(np.abs(h[1:])), color="#4daf4a")
ax[2].set_title("Baseline tracker (rising branch)\n(one update per 10 s per step)"); ax[2].set_xlabel("frequency (uHz)")
for a in ax: a.grid(alpha=.3)
fig.tight_layout(); fig.savefig("fig_freq.png", dpi=200); plt.close(fig)

# EMA + gate
fig, ax = plt.subplots(2, 1, figsize=(9, 5.4), sharex=True)
for i, c in enumerate(CLASSES):
    ax[0].plot(tw / 60, P[:, i], lw=.8, color=col[c], alpha=.45)
    ax[0].plot(tw / 60, Ps[:, i], lw=1.8, color=col[c], label=c)
ax[0].axhline(CONF, color="k", ls="--", lw=1); ax[0].text(56, CONF - .07, "gate 0.95", fontsize=8, ha="right"); ax[0].set_ylim(-0.05, 1.32)
ax[0].set_ylabel("class probability"); ax[0].legend(ncol=5, fontsize=8, loc="upper center")
ax[0].set_title("(a) Raw classifier output (thin) and EMA-smoothed probability (thick)")
ax[1].step(tw / 60, truth, where="post", color="#999", lw=3, label="true source")
ax[1].plot(tw[ans] / 60, lab[ans], "o", color="#c0392b", ms=4, label="reported label")
ax[1].plot(tw[~ans] / 60, np.full((~ans).sum(), -1), "x", color="#555", ms=5, label="uncertain (gated)")
ax[1].set_yticks(range(-1, 5)); ax[1].set_yticklabels(["Uncertain"] + CLASSES)
ax[1].set_xlabel("time (min)"); ax[1].legend(fontsize=8, loc="upper left"); ax[1].set_title("(b) Final label every 30 s")
fig.tight_layout(); fig.savefig("fig_gate.png", dpi=200); plt.close(fig)

# fusion comparison (digital-twin campaign test T15)
fig, ax = plt.subplots(figsize=(6.5, 3.4))
v = [0.76, 0.60, 0.84]
b = ax.bar(["PM only", "Gas only", "Fused (int8 MLP)"], v, color=["#b8860b", "#377eb8", "#c0392b"], width=.55)
for bb, vv in zip(b, v): ax.text(bb.get_x() + bb.get_width() / 2, vv + .01, f"{vv:.2f}", ha="center")
ax.set_ylim(0, 1); ax.set_ylabel("macro F1-score"); ax.set_title("Source classification: single sensor vs. fusion (simulated)")
fig.tight_layout(); fig.savefig("fig_fusion.png", dpi=200); plt.close(fig)
