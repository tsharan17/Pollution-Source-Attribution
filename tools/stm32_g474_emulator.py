#!/usr/bin/env python3
"""
stm32_g474_emulator.py
Emulates the pollution-source-attribution pipeline as it would run on an
STM32 NUCLEO-G474RE (ARM Cortex-M4F @170 MHz) and reports computing
characteristics: cycles, latency, CPU load, memory, energy, battery life,
int8-vs-float accuracy and real-time jitter.

IMPORTANT: this is a *model-based estimate*, not a measurement. Every hardware
constant is in the HW / COST tables below; replace them with datasheet values
(DS12288) or with real DWT->CYCCNT measurements from your board.

Pipeline emulated:  PMS7003 + BME688 samples (1 Hz) -> 30 s window ->
12 features -> standardize -> PCA(8) -> int8 MLP (CMSIS-NN style) ->
softmax + confidence threshold -> log.

Usage:  python stm32_g474_emulator.py [--window 30] [--hop 5] [--out .]
Needs:  numpy scipy scikit-learn matplotlib
"""
import argparse, json, math, os
import numpy as np
from scipy.stats import norm
from scipy.optimize import curve_fit
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler
from sklearn.neural_network import MLPClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# --------------------------------------------------------------------------
# 1. HARDWARE + COST MODEL (edit these)
# --------------------------------------------------------------------------
HW = dict(
    f_cpu=170e6, flash=512 * 1024, sram1=80 * 1024, sram2=16 * 1024, ccm=32 * 1024,
    flash_ws=4,            # wait states at 170 MHz (Range 1 boost)
    art_hit=0.98,          # ART accelerator instruction-cache hit rate (assumed)
    vdd=3.3,
    i_run_ma_per_mhz=0.12,  # ASSUMPTION ~20 mA @170 MHz, verify in DS12288
    i_sleep_ma=8.0,         # ASSUMPTION: Sleep (WFI), peripherals/DMA running
    # external parts (assumed typical values, verify with datasheets)
    pms_ma_5v=100.0, pms_standby_ma=0.2, pms_warmup_s=30,
    bme_heater_ma=12.0, bme_heater_ms=150, gps_ma=35.0,
    sd_write_ma=25.0, sd_write_ms=6.0, sd_idle_ma=1.0, stlink_ma=8.0, charger_iq_ma=0.1,
    boost_eff=0.88, batt_v=3.7, batt_mah=2000, usable=0.85)
# Cortex-M4F cycle costs. fma/add/mul are single-cycle (VFMA/VADD/VMUL);
# VDIV/VSQRT 14; logf/expf = software math-lib estimates.
COST = dict(ld=2, add=1, mul=1, fma=1, div=14, sqrt=14, logf=150, expf=130,
            mac_s8=1.15,     # CMSIS-NN arm_fully_connected_s8 (SMLAD dual-MAC + unpack)
            requant=35, layer_oh=80, irq=24)  # irq = entry+exit latency (12+12)
CLASSES = ["vehicle exhaust", "biomass burning", "dust", "industrial", "background"]
EDGES = np.array([0.3, 0.5, 1.0, 2.5, 5.0, 10.0, 15.0])
LOGMID = np.log(np.sqrt(EDGES[:-1] * EDGES[1:])).astype(np.float32)
FEAT = ["0.3-0.5", "0.5-1.0", "1.0-2.5", "2.5-5.0", "5.0-10", "10-15",
        "total_count", "GMD_hat", "GSD_hat", "tau_hat", "Rss_hat", "gas_slope"]
N_FEAT = 12
PARAM = {  # per-class aerosol + gas-relaxation parameters (match your simulation plots)
    "vehicle exhaust": dict(gmd=0.30, gsd=1.9, cnt=1500, tau=7.8, rss=40),
    "biomass burning": dict(gmd=0.42, gsd=2.1, cnt=1400, tau=15.9, rss=20),
    "dust":            dict(gmd=2.80, gsd=2.2, cnt=700, tau=3.1, rss=90),
    "industrial":      dict(gmd=0.65, gsd=2.4, cnt=1000, tau=25.3, rss=55),
    "background":      dict(gmd=0.25, gsd=1.6, cnt=900, tau=4.4, rss=95)}


# --------------------------------------------------------------------------
# 2. SENSOR SIMULATION (what PMS7003 + BME688 would deliver each second)
# --------------------------------------------------------------------------
def gen_window(cls, rng, T):
    p = PARAM[cls]
    gmd = p["gmd"] * rng.lognormal(0, .15); gsd = p["gsd"] * rng.uniform(.92, 1.08)
    cnt = p["cnt"] * rng.lognormal(0, .30)
    frac = np.diff(norm.cdf((np.log(EDGES) - np.log(gmd)) / np.log(gsd)))
    counts = rng.poisson(cnt * frac, size=(T, 6)).astype(np.uint16)  # PMS size bins/s
    tau = p["tau"] * rng.lognormal(0, .20); rss = p["rss"] + rng.normal(0, 3)
    t = np.arange(T)
    R = rss + (100 - rss) * np.exp(-t / tau) + rng.normal(0, 1.5, T)  # BME688 kOhm
    return counts, R.astype(np.float32)


# --------------------------------------------------------------------------
# 3. CYCLE COUNTER (emulates DWT->CYCCNT, a 32-bit free-running counter)
# --------------------------------------------------------------------------
class Cycles:
    def __init__(s): s.d = {}
    def add(s, stage, c): s.d[stage] = s.d.get(stage, 0.0) + float(c)
    def total(s): return sum(s.d.values())
    @staticmethod
    def dwt(c): return int(c) & 0xFFFFFFFF   # CYCCNT wraps at 2^32 (~25 s @170 MHz)


def lin_reg(x, y, cy, stage):
    n = len(x)
    cy.add(stage, n * (2 * COST["ld"] + 4 * COST["fma"]) + 2 * COST["div"] + 20)
    sx, sy, sxx, sxy = x.sum(), y.sum(), (x * x).sum(), (x * y).sum()
    return (n * sxy - sx * sy) / (n * sxx - sx * sx + 1e-9)


def extract_features(counts, R, cy):
    """On-MCU feature extraction in float32 with cycle accounting."""
    T = len(R); f = np.float32
    mb = counts.astype(f).mean(0)                                   # 6 bin means
    cy.add("F1 PM bin averaging", T * 6 * (COST["ld"] + COST["add"]) + 6 * COST["div"])
    tot = mb.sum(); w = mb / max(tot, 1.0)
    m1 = float((w * LOGMID).sum()); m2 = float((w * LOGMID ** 2).sum())
    gmd = math.exp(m1); gsd = math.exp(math.sqrt(max(m2 - m1 * m1, 1e-6)))
    cy.add("F2 PM total + GMD/GSD (log-moments)",
           6 * 2 + 6 * 5 + COST["div"] * 2 + COST["sqrt"] + 2 * COST["expf"] + 20)
    Rss = float(R[-3:].mean()); nfit = min(T, 15); t = np.arange(nfit, dtype=f)
    y = np.log(np.maximum(R[:nfit] - Rss, 0.5))
    cy.add("F3 Gas Rss + tau (log-linear fit)", nfit * (COST["logf"] + 4) + 10)
    sl = lin_reg(t, y, cy, "F3 Gas Rss + tau (log-linear fit)")
    tau = float(np.clip(-1.0 / sl if sl < -1e-4 else 60.0, 0.5, 60.0))
    cy.add("F3 Gas Rss + tau (log-linear fit)", COST["div"] + 6)
    gslope = lin_reg(np.arange(10, dtype=f), R[:10], cy, "F4 Gas slope (regression)")
    return np.array([*mb, tot, gmd, gsd, tau, Rss, gslope], dtype=f)


# --------------------------------------------------------------------------
# 4. int8 NETWORK (CMSIS-NN style: int8 weights, int32 acc, fixed-point requant)
# --------------------------------------------------------------------------
def qmult(real):
    f, e = math.frexp(real); m = int(round(f * 2 ** 31))
    if m == 2 ** 31: m //= 2; e += 1
    return m, 31 - e                                   # (multiplier, right shift)

def requant(acc, m, sh):
    return (acc.astype(np.int64) * m + (1 << (sh - 1))) >> sh


class QNet:
    def __init__(s, mlp, calib):
        W, B = mlp.coefs_, mlp.intercepts_
        s.s0 = np.percentile(np.abs(calib), 99.9) / 127
        a, s_in, s.layers = calib, s.s0, []
        for i, (w, b) in enumerate(zip(W, B)):
            last = i == len(W) - 1
            sw = np.abs(w).max() / 127; Wq = np.round(w.T / sw).astype(np.int8)
            bq = np.round(b / (s_in * sw)).astype(np.int64)
            z = a @ w + b; a = z if last else np.maximum(z, 0)
            L = dict(Wq=Wq, bq=bq, s_acc=s_in * sw, last=last, n_in=w.shape[0], n_out=w.shape[1])
            if not last:
                s_out = np.percentile(a, 99.9) / 127
                L["m"], L["sh"] = qmult(s_in * sw / s_out); s_in = s_out
            s.layers.append(L)

    def forward(s, z):
        x = np.clip(np.round(z / s.s0), -128, 127).astype(np.int64)
        for L in s.layers:
            acc = x @ L["Wq"].T.astype(np.int64) + L["bq"]
            if L["last"]: return acc * L["s_acc"]            # int32 -> logits
            x = np.clip(requant(acc, L["m"], L["sh"]), 0, 127)  # ReLU + int8 saturate

    def macs(s): return sum(L["n_in"] * L["n_out"] for L in s.layers)
    def weight_bytes(s): return sum(L["n_in"] * L["n_out"] + 4 * L["n_out"] for L in s.layers)
    def cycles(s, cy):
        for i, L in enumerate(s.layers):
            cy.add(f"N{i+1} dense {L['n_in']}x{L['n_out']} int8",
                   L["n_in"] * L["n_out"] * COST["mac_s8"] + L["n_out"] * COST["requant"] + COST["layer_oh"])


def softmax(z):
    e = np.exp(z - z.max(-1, keepdims=True)); return e / e.sum(-1, keepdims=True)

def sweep_cycles(hidden, n_in=8, n_out=5):
    dims = [n_in, *hidden, n_out]; c = 0; wb = 0
    for a, b in zip(dims[:-1], dims[1:]):
        c += a * b * COST["mac_s8"] + b * COST["requant"] + COST["layer_oh"]; wb += a * b + 4 * b
    return c, wb


# --------------------------------------------------------------------------
# 5. MAIN EMULATION
# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", type=int, default=30); ap.add_argument("--hop", type=int, default=5)
    ap.add_argument("--n", type=int, default=300); ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default="."); a = ap.parse_args()
    rng = np.random.default_rng(a.seed); T = a.window; fc = HW["f_cpu"]; os.makedirs(a.out, exist_ok=True)

    # ---- dataset + offline training (done on PC, not on MCU) ----
    X, y, wins = [], [], []
    scratch = Cycles()
    for k, c in enumerate(CLASSES):
        for _ in range(a.n):
            cn, R = gen_window(c, rng, T); X.append(extract_features(cn, R, scratch)); y.append(k); wins.append((cn, R))
    X, y = np.array(X), np.array(y)
    Xtr, Xte, ytr, yte, _, wte = train_test_split(X, y, wins, test_size=.3, stratify=y, random_state=a.seed)
    sc = StandardScaler().fit(Xtr); pca = PCA(8, random_state=0).fit(sc.transform(Xtr))
    Ztr, Zte = pca.transform(sc.transform(Xtr)), pca.transform(sc.transform(Xte))
    mlp = MLPClassifier((24, 12), max_iter=800, random_state=0).fit(Ztr, ytr)
    q = QNet(mlp, Ztr)

    # ---- accuracy: float vs int8 ----
    pf = mlp.predict_proba(Zte).argmax(1); lg = q.forward(Zte); pq = lg.argmax(1)
    conf = softmax(lg).max(1); rej = float((conf < .6).mean())
    cm = confusion_matrix(yte, pq); prf = precision_recall_fscore_support(yte, pq, zero_division=0)
    ref_lg = np.log(np.clip(mlp.predict_proba(Zte), 1e-9, 1))
    # on-device tau vs scipy curve_fit reference
    errs = []
    for cn, R in wte[:60]:
        try:
            tt = np.arange(T); p, _ = curve_fit(lambda t, r, tau: r + (100 - r) * np.exp(-t / tau), tt, R,
                                                p0=[50, 10], bounds=([0, .3], [100, 100]))
            errs.append(extract_features(cn, R, Cycles())[9] - p[1])
        except Exception: pass

    # ---- cycle accounting for ONE inference (ring buffer full, hop reached) ----
    cy = Cycles(); cn, R = wte[0]; f13 = extract_features(cn, R, cy)
    cy.add("P1 standardize (12)", N_FEAT * (2 * COST["ld"] + COST["add"] + COST["mul"]))
    cy.add("P2 PCA 12x8 float32 MAC", N_FEAT * 8 * (2 * COST["ld"] + COST["fma"]) + 8 * 4)
    cy.add("P3 quantize input to int8", 8 * 8)
    q.cycles(cy)
    cy.add("S softmax+argmax+threshold", 5 * (COST["expf"] + COST["div"]) + 30)
    core = cy.total()
    stall_w = math.ceil(q.weight_bytes() / 8) * HW["flash_ws"]          # weights streamed from flash
    art = core * (1 + (1 - HW["art_hit"]) * HW["flash_ws"] * .5)       # instruction-fetch penalty
    cy.add("Flash stalls (weights + ART misses)", stall_w + (art - core))
    total = cy.total(); t_us = total / fc * 1e6
    i_run = HW["i_run_ma_per_mhz"] * fc / 1e6; e_uj = i_run * HW["vdd"] * t_us / 1e3

    # ---- latency jitter Monte-Carlo (cache misses, DMA bus stealing, IRQ preemption, SD block) ----
    N = 5000; lat = []
    isr_rate = (1 + 1 + 1 + .2) / 1.0 / fc                  # ISRs per cycle (PMS,BME,GPS,ADC ~/s)
    for _ in range(N):
        c = total * rng.normal(1.0, .015) * (1 + rng.uniform(0, .02))   # cache + DMA contention
        c += rng.poisson(isr_rate * c) * (COST["irq"] + 450)            # preempting ISRs
        if rng.random() < HW["sd_write_ms"] / 10000: c += rng.uniform(0, HW["sd_write_ms"]) * 1e-3 * fc
        lat.append(c / fc * 1e6)
    lat = np.array(lat); pct = {k: float(np.percentile(lat, v)) for k, v in dict(p50=50, p95=95, p99=99, p999=99.9).items()}

    # ---- CPU load timeline (60 s) ----
    io = {"PMS UART frame": 450, "BME688 read+comp": 1500, "GPS NMEA parse": 7000, "Ring buffer": 300}
    tl = {k: np.zeros(60) for k in [*io, "Battery ADC", "SD write (FatFs)", "Inference"]}
    for s_ in range(60):
        for k, v in io.items(): tl[k][s_] = v + COST["irq"]
        if s_ % 5 == 0: tl["Battery ADC"][s_] = 1500
        if s_ % 10 == 9: tl["SD write (FatFs)"][s_] = 12000
        if s_ >= T - 1 and (s_ - (T - 1)) % a.hop == 0: tl["Inference"][s_] = total
    cyc_s = sum(tl.values()); load = cyc_s / fc * 100; avg_load = float(load.mean())

    # ---- memory map ----
    fw = {"HAL/LL drivers (est.)": 38e3, "FatFs (est.)": 12e3, "CMSIS-DSP/NN used (est.)": 14e3,
          "App + features (est.)": 10e3, "libc/startup (est.)": 8e3, "ML weights (exact)": q.weight_bytes(),
          "PCA+scaler consts (exact)": (N_FEAT * 8 + N_FEAT * 2) * 4, "bin consts": 64}
    flash_used = sum(fw.values()); act = max(L["n_out"] for L in q.layers) * 2 + 8 + N_FEAT * 4
    sram1 = {"data/bss (est.)": 3072, "window ring buf": T * 6 * 2 + T * 4, "FatFs+sector buf": 2200,
             "heap (est.)": 4096, "stack (est.)": 4096}
    sram2 = {"PMS DMA 2x32": 64, "GPS DMA 2x128": 256, "I2C DMA": 64}
    ccm = {"ML tensor arena": act + 512, "PCA/feature scratch": 1024}
    s1, s2, cc = sum(sram1.values()), sum(sram2.values()), sum(ccm.values())

    # ---- energy / battery ----
    cpu_duty = avg_load / 100
    i_mcu = i_run * cpu_duty + HW["i_sleep_ma"] * (1 - cpu_duty)
    def scenario(pms_duty, gps_duty, stlink):
        i_pms = HW["pms_ma_5v"] * pms_duty + HW["pms_standby_ma"] * (1 - pms_duty)
        comp = {"MCU (Sleep+Run)": i_mcu, "PMS7003 (5V)": i_pms,
                "BME688 heater": HW["bme_heater_ma"] * HW["bme_heater_ms"] / 1000,
                "GPS": HW["gps_ma"] * gps_duty,
                "microSD": HW["sd_idle_ma"] + HW["sd_write_ma"] * HW["sd_write_ms"] / 10000,
                "ST-LINK part": HW["stlink_ma"] if stlink else 0, "Charger Iq": HW["charger_iq_ma"]}
        p_mw = sum(v for v in comp.values()) * 5.0 / HW["boost_eff"]   # 5 V rail (boost + Nucleo LDO)
        hrs = HW["batt_mah"] * HW["batt_v"] * HW["usable"] / p_mw
        return comp, p_mw, hrs
    scen = {"Continuous (all on)": (1, 1, True), "PMS 50% duty": (.5, 1, True), "PMS 25% duty": (.25, 1, True),
            "+ GPS 10% duty": (.25, .1, True), "+ ST-LINK removed": (.25, .1, False)}
    S = {k: scenario(*v) for k, v in scen.items()}

    # ---- REPORT ----
    L = "=" * 78
    print(f"{L}\n STM32 NUCLEO-G474RE EMULATION  (Cortex-M4F @ {fc/1e6:.0f} MHz, window {T}s, hop {a.hop}s)\n{L}")
    print("\n[1] CYCLES PER INFERENCE (virtual DWT->CYCCNT)")
    print(f"{'stage':<42}{'cycles':>10}{'time us':>10}{'%':>7}")
    for k, v in cy.d.items(): print(f"{k:<42}{v:>10.0f}{v/fc*1e6:>10.2f}{v/total*100:>6.1f}%")
    print(f"{'TOTAL':<42}{total:>10.0f}{t_us:>10.2f}  DWT={Cycles.dwt(total)}")
    print(f"  model: {q.macs()} int8 MACs, weights {q.weight_bytes()} B | float32 PCA MACs: {N_FEAT*8}")
    print("\n[2] LATENCY JITTER (Monte-Carlo, N=5000)")
    print("  " + ", ".join(f"{k}={v:.1f} us" for k, v in pct.items()) + f", worst={lat.max():.1f} us")
    print(f"  hop deadline {a.hop*1000} ms -> margin {a.hop*1e6/pct['p999']:.0f}x at p99.9")
    print(f"\n[3] CPU LOAD  avg {avg_load:.4f}%  peak second {load.max():.4f}%  -> CPU idle (WFI) {100-avg_load:.3f}%")
    print("\n[4] MEMORY")
    for nm, d, cap in [("FLASH", fw, HW["flash"]), ("SRAM1", sram1, HW["sram1"]), ("SRAM2 (DMA)", sram2, HW["sram2"]),
                       ("CCM-SRAM (CPU only)", ccm, HW["ccm"])]:
        u = sum(d.values()); print(f"  {nm:<20}{u/1024:>8.1f} KB / {cap/1024:.0f} KB  = {u/cap*100:.1f}%")
        for k, v in d.items(): print(f"      {k:<30}{v:>9.0f} B")
    print(f"\n[5] ENERGY  run current {i_run:.1f} mA | {e_uj:.2f} uJ per inference | "
          f"MCU avg current {i_mcu:.2f} mA (Sleep dominates)")
    base = S["Continuous (all on)"]
    print("  average currents (continuous scenario):")
    for k, v in base[0].items(): print(f"      {k:<18}{v:>8.2f} mA  ({v/sum(base[0].values())*100:4.1f}%)")
    print("\n[6] BATTERY LIFE (2000 mAh Li-ion, 85% usable, 5V boost eff 88%)")
    for k, (_, p, h) in S.items(): print(f"  {k:<22}{p:>8.0f} mW  -> {h:>6.1f} h  ({h/24:.1f} days)")
    print("\n[7] ACCURACY (held-out windows)")
    print(f"  float32 {np.mean(pf==yte)*100:.2f}% | int8 {np.mean(pq==yte)*100:.2f}% | float/int8 agreement {np.mean(pf==pq)*100:.2f}%")
    print(f"  max |logit error| int8 vs float {np.abs(np.log(np.clip(softmax(lg),1e-9,1))-ref_lg).max():.3f} | rejected (<60% conf) {rej*100:.1f}%")
    for i, c in enumerate(CLASSES): print(f"  {c:<16} precision {prf[0][i]:.3f}  recall {prf[1][i]:.3f}")
    if errs: print(f"  on-device tau_hat vs scipy curve_fit: median |err| {np.median(np.abs(errs)):.2f} s over {len(errs)} windows")
    print("\n[8] ARM-SPECIFIC NOTES: SMLAD does 2 int16 MACs/cycle; FPU is single-precision only (use float32);")
    print("    CCM-SRAM is not DMA-accessible; DWT->CYCCNT wraps every 2^32/170e6 = 25.3 s; FMAC/CORDIC not used here")
    print("    (could offload the tau fit / log: potential further cycle savings).")
    print("    POWER TREE NOTE: PMS7003 needs 5 V -> a boost converter (not in your BOM) is assumed.")

    # ---- FIGURE ----
    fig, ax = plt.subplots(3, 3, figsize=(19, 13)); ax = ax.ravel()
    ks = list(cy.d); ax[0].barh(ks[::-1], [cy.d[k] for k in ks[::-1]], color="#00A3C4"); ax[0].set_title("A. Cycles per stage"); ax[0].tick_params(labelsize=7)
    ax[1].hist(lat, 60, color="#0B1F3A"); [ax[1].axvline(v, color=c, ls="--", label=f"{k} {v:.0f}us") for (k, v), c in zip(pct.items(), ["g", "orange", "r", "m"])]
    ax[1].set_title("B. Latency jitter (5000 runs)"); ax[1].set_xlabel("us"); ax[1].legend(fontsize=7)
    names = ["Flash", "SRAM1", "SRAM2", "CCM"]; us = [flash_used / HW["flash"], s1 / HW["sram1"], s2 / HW["sram2"], cc / HW["ccm"]]
    ax[2].bar(names, np.array(us) * 100, color="#F59E0B"); ax[2].set_ylabel("% used"); ax[2].set_title("C. Memory utilization")
    bot = np.zeros(60)
    for k, v in tl.items(): ax[3].bar(range(60), v / 1e3, bottom=bot, label=k); bot += v / 1e3
    ax[3].set_title(f"D. CPU cycles per second (avg load {avg_load:.4f}%)"); ax[3].set_ylabel("kcycles"); ax[3].legend(fontsize=6)
    cm_, v_ = list(base[0].keys()), list(base[0].values()); ax[4].pie(v_, labels=cm_, autopct="%1.0f%%", textprops={"fontsize": 7}); ax[4].set_title("E. Avg current share")
    ax[5].barh(list(S)[::-1], [S[k][2] for k in list(S)[::-1]], color="#00A3C4"); ax[5].set_xlabel("hours"); ax[5].set_title("F. Battery life (2000 mAh)")
    ax[6].imshow(cm, cmap="Greens"); [ax[6].text(j, i, cm[i, j], ha="center", va="center", fontsize=8) for i in range(5) for j in range(5)]
    ax[6].set_xticks(range(5)); ax[6].set_xticklabels([c[:7] for c in CLASSES], rotation=45, fontsize=7); ax[6].set_yticks(range(5)); ax[6].set_yticklabels([c[:7] for c in CLASSES], fontsize=7); ax[6].set_title("G. int8 confusion matrix")
    ax[7].scatter(ref_lg.ravel(), np.log(np.clip(softmax(lg), 1e-9, 1)).ravel(), s=4, alpha=.4); ax[7].set_title("H. float vs int8 log-probs"); ax[7].set_xlabel("float"); ax[7].set_ylabel("int8")
    hs = [(8,), (16,), (24, 12), (32, 16), (64, 32), (128, 64), (256, 128)]
    tt = [(sweep_cycles(h)[0] + core) / fc * 1e6 for h in hs]; wb = [sweep_cycles(h)[1] / 1024 for h in hs]
    ax[8].plot(wb, tt, "o-"); [ax[8].annotate(str(h), (w, t_), fontsize=7) for h, w, t_ in zip(hs, wb, tt)]
    ax[8].set_xscale("log"); ax[8].set_xlabel("weights (KB)"); ax[8].set_ylabel("inference us"); ax[8].set_title("I. Design space: model size vs latency")
    fig.suptitle("NUCLEO-G474RE (Cortex-M4F) emulation - model-based estimates", fontsize=15); fig.tight_layout()
    fig.savefig(os.path.join(a.out, "stm32_emulation_report.png"), dpi=110)
    json.dump(dict(cycles=cy.d, total_cycles=total, time_us=t_us, energy_uj=e_uj, latency_pct_us=pct,
                   avg_cpu_load_pct=avg_load, flash_kb=flash_used / 1024, battery_hours={k: v[2] for k, v in S.items()},
                   acc_float=float(np.mean(pf == yte)), acc_int8=float(np.mean(pq == yte))),
              open(os.path.join(a.out, "stm32_emulation_report.json"), "w"), indent=2)
    print(f"\nSaved: {a.out}/stm32_emulation_report.png and .json")


if __name__ == "__main__":
    main()
