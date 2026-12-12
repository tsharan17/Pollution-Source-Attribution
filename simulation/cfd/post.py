"""
Post-processing for the PolSo-19 CFD campaign -> results/summary.json + results/fig_*.png
  * aspiration efficiency tables (plan view), direction statistics with mirror symmetry
  * Lagrangian cross-check for 10 um / 2.5 um particles in the mean flow
  * raindrop trajectories (side view)
  * BME688 gas-exchange delays, exhaust re-ingestion
"""
import glob
import json
import os
import numpy as np
from numba import njit
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
import run as R

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
CASES = os.path.join(RES, "cases")

INK, MUTED, GRID = "#0E1A2B", "#5B6B7F", "#E3E8EE"
COL = {"exposed": "#9AA6B2", "hooded": "#EFA100", "multihole": "#2E7DD7",
       "D16P50": "#F4C766", "D40P50": "#B87400", "D28open": "#7A5AC8"}
LABEL = {"exposed": "Baseline exposed inlet", "hooded": "Hooded inlet (PolSo-19, 28 mm, 50 % louvers)",
         "multihole": "Multi-hole inlet", "D16P50": "Hood 16 mm deep", "D40P50": "Hood 40 mm deep",
         "D28open": "Hood 28 mm, no louvers"}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": "#B9C3CE",
                     "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
                     "axes.spines.top": False, "axes.spines.right": False})


def load():
    out = {}
    for p in glob.glob(os.path.join(CASES, "*.json")):
        r = json.load(open(p))
        out[r["id"]] = r
    return out


def fields(cid):
    return np.load(os.path.join(CASES, cid + ".npz"))


# --------------------------------------------------------------------- direction stats
DIRW = {0: 1, 45: 2, 90: 2, 135: 2, 180: 1}       # mirror symmetry: 45 = 315, 90 = 270, ...


def dir_stats(C, prefix, U, sp):
    vals = {}
    for th in DIRW:
        cid = f"{prefix}_U{U:g}_d{th}"
        if cid in C and "aspiration" in C[cid]:
            vals[th] = C[cid]["aspiration"][sp]
    if len(vals) < len(DIRW):
        return None
    a = np.array([vals[t] for t in DIRW]); w = np.array([DIRW[t] for t in DIRW], float)
    return dict(by_dir=vals, mean=float((a * w).sum() / w.sum()), min=float(a.min()), max=float(a.max()),
                spread=float(a.max() - a.min()), worst_bias=float(np.abs(a - 1).max()),
                rms_bias=float(np.sqrt(((a - 1) ** 2 * w).sum() / w.sum())))


def exchange_tau(r):
    """Exchange time constant of the BME688 chamber (s): fit C_cav = 1 - exp(-(t - t0)/tau)
    against the outside concentration arrival t0 (first time outside > 0.6)."""
    if "ts_cav" not in r:
        return None
    c = np.array(r["ts_cav"]); o = np.array(r["ts_out"]); t = np.arange(len(c)) * r["ts_dt"]
    k0 = int(np.argmax(o > 0.6))
    if o.max() <= 0.6 or len(c) - k0 < 5:
        return None
    tt = t[k0:] - t[k0]; y = -np.log(np.clip(1 - c[k0:], 1e-6, 1))
    m = tt > 0
    slope = (tt[m] * y[m]).sum() / (tt[m] ** 2).sum()
    return float(1 / slope) if slope > 0 else None


# --------------------------------------------------------------------- Lagrangian check
@njit(cache=True)
def _track(ux, uy, nu, solid, probe, taul, n, x0, y0span, seed, maxstep, sct):
    np.random.seed(seed)
    nx, ny = ux.shape
    hits = 0.0
    for p in range(n):
        x = x0
        y = y0span[0] + (y0span[1] - y0span[0]) * np.random.random()
        vx = ux[int(x), int(y)]; vy = uy[int(x), int(y)]
        for k in range(maxstep):
            i = int(x); j = int(y)
            if i < 1 or i >= nx - 2 or j < 1 or j >= ny - 2:
                break
            fx = x - i; fy = y - j
            u = (ux[i, j] * (1 - fx) * (1 - fy) + ux[i + 1, j] * fx * (1 - fy) + ux[i, j + 1] * (1 - fx) * fy + ux[i + 1, j + 1] * fx * fy)
            v = (uy[i, j] * (1 - fx) * (1 - fy) + uy[i + 1, j] * fx * (1 - fy) + uy[i, j + 1] * (1 - fx) * fy + uy[i + 1, j + 1] * fx * fy)
            if taul > 0:
                e = np.exp(-1.0 / taul)
                vx = u + (vx - u) * e
                vy = v + (vy - v) * e
            else:
                vx = u; vy = v
            dturb = max(nu[i, j], 0.0) / sct + 0.002
            s = np.sqrt(2 * dturb)
            if taul > 0 and solid[int(x + vx), int(y + vy)]:
                break                # ballistic (inertial) impact on a wall: deposits
            xn = x + vx + s * np.random.normal()
            yn = y + vy + s * np.random.normal()
            if solid[int(xn), int(yn)]:
                continue             # turbulent jitter into a wall: reject the step
            x = xn; y = yn
            if probe[int(x), int(y)]:
                hits += 1.0
    return hits


def lagrangian_check(C, cid, n=40000):
    """Residence-time count inside the inlet duct, particle vs tracer -> aspiration estimate."""
    r = C[cid]; F = fields(cid)
    ct = F["ct"]; ux = F["ux"].astype(np.float64); uy = F["uy"].astype(np.float64)
    nu = F["nu"].astype(np.float64)
    solid = (ct == 1) | (ct == 2) | (ct == 3)
    # region around the inlet mouth: fluid cells within 16 cells (32 mm) of the sink centre,
    # i.e. the duct plus ~5 cells of air in front of the opening
    xs, ys = np.where(ct == 2)
    X, Y = np.meshgrid(np.arange(ct.shape[0]), np.arange(ct.shape[1]), indexing="ij")
    probe = (np.hypot(X - xs.mean(), Y - ys.mean()) <= 16) & ~solid
    span = (ys.mean() - 100, ys.mean() + 100)
    out = {}
    tr = _track(ux, uy, nu, solid, probe, 0.0, n, 2.0, span, 1, 12000, 0.7)
    for d in (2.5, 10.0):
        tl = R.taup(d) / r["dt"]
        hp = _track(ux, uy, nu, solid, probe, tl, n, 2.0, span, 1, 12000, 0.7)
        out[f"pm{d:g}"] = float(hp / max(tr, 1))
    out["tracer_hits"] = tr
    return out


# --------------------------------------------------------------------- rain
def rain_check(C, cid, drops_mm=(0.5, 1.0, 2.0), n=4000):
    """Drops released upstream across the box height; count those reaching the inlet mouth."""
    r = C[cid]; F = fields(cid)
    ct = F["ct"]; dx = r["dx_mm"] * 1e-3; U = r["U"]
    ux = F["ux"] * (U / R.PHYS["u_lb"]); uy = F["uy"] * (U / R.PHYS["u_lb"])
    solid = ct != 0
    sink = np.argwhere(ct == 2)
    mouth_x = sink[:, 0].min() - 11          # duct entry ~22 mm upstream of the sink
    mz0, mz1 = sink[:, 1].min(), sink[:, 1].max()
    nx, ny = ct.shape
    res = {}
    rng = np.random.default_rng(3)
    for dmm in drops_mm:
        d = dmm * 1e-3
        vt = {0.5: 2.0, 1.0: 4.0, 2.0: 6.5}[dmm]
        hit = 0
        for _ in range(n):
            x = 20 * dx
            z = rng.uniform(0.1, ny * dx - 0.02)
            vx, vz = U, -vt
            for k in range(4000):
                i, j = int(x / dx), int(z / dx)
                if i < 0 or i >= nx - 1 or j < 0 or j >= ny - 1:
                    break
                if solid[i, j]:
                    if mouth_x - 2 <= i <= mouth_x + 6 and mz0 - 1 <= j <= mz1 + 1:
                        hit += 1
                    break
                if mouth_x - 1 <= i <= mouth_x + 3 and mz0 <= j <= mz1:
                    hit += 1
                    break
                u, w = ux[i, j], uy[i, j]
                rel = np.hypot(vx - u, vz - w) + 1e-9
                Re = 1.2 * rel * d / 1.81e-5
                cd = 24 / Re * (1 + 0.15 * Re ** 0.687) + 0.42 / (1 + 4.25e4 * Re ** -1.16)
                a = 0.75 * cd * 1.2 / (1000 * d) * rel
                h = 2e-4
                vx += -a * (vx - u) * h
                vz += (-a * (vz - w) - 9.81) * h
                x += vx * h; z += vz * h
        res[f"{dmm:g}mm"] = hit / n
    return res


# --------------------------------------------------------------------- figures
def outline(ax, ct, x0, x1, y0, y1, ext):
    m = np.ma.masked_where(ct[x0:x1, y0:y1].T == 0, np.ones((y1 - y0, x1 - x0)))
    ax.imshow(m, origin="lower", extent=ext, cmap=ListedColormap(["#2B3A4F"]), zorder=3, interpolation="nearest")


def field_panel(ax, cid, C, species="pm10", title="", win=110, vmin=0.0, vmax=2.0, stream=True):
    F = fields(cid); r = C[cid]
    ct = F["ct"]; dx = r["dx_mm"]
    names = list(F["names"])
    sx, sy = np.where(ct == 2)
    cx, cy = int(np.where(ct == 1)[0].mean()), int(np.where(ct == 1)[1].mean())
    w = int(win / dx)
    x0, x1, y0, y1 = cx - w, cx + w, cy - w, cy + w
    ext = [-win, win, -win, win]
    c = F["c"][names.index(species)].astype(float)[x0:x1, y0:y1].T
    c = np.ma.masked_where(ct[x0:x1, y0:y1].T != 0, c)
    im = ax.imshow(c, origin="lower", extent=ext, cmap="RdBu_r", vmin=vmin, vmax=vmax, interpolation="bilinear")
    if stream:
        X = np.linspace(-win, win, x1 - x0); Y = np.linspace(-win, win, y1 - y0)
        ux = F["ux"][x0:x1, y0:y1].T.copy(); uy = F["uy"][x0:x1, y0:y1].T.copy()
        ux[ct[x0:x1, y0:y1].T != 0] = 0; uy[ct[x0:x1, y0:y1].T != 0] = 0
        ax.streamplot(X, Y, ux, uy, density=1.3, color="#1B2B42", linewidth=0.5, arrowsize=0.6)
    outline(ax, ct, x0, x1, y0, y1, ext)
    if len(sx):
        ax.plot((sx.mean() - cx) * dx, (sy.mean() - cy) * dx, "o", ms=5, mfc="#EFA100", mec=INK, zorder=4)
    ax.set_xticks([]); ax.set_yticks([])
    ax.set_title(title, fontsize=10, color=INK)
    return im


def main():
    C = load()
    S = dict(n_cases=len(C), seconds=sum(c.get("seconds", 0) for c in C.values()),
             errors=[k for k, v in C.items() if "error" in v])
    # ---- plan aspiration
    S["plan"] = {}
    for d in ("exposed", "hooded", "multihole"):
        S["plan"][d] = {sp: dir_stats(C, f"plan_{d}", 4.0, sp) for sp in ("pm2.5", "pm10")}
        S["plan"][d]["U1"] = {th: C.get(f"plan_{d}_U1_d{th}", {}).get("aspiration") for th in (0, 180)}
    S["hood_opt"] = {}
    for v in ("D16P50", "D40P50", "D28open"):
        S["hood_opt"][v] = {sp: dir_stats(C, f"hood_{v}", 4.0, sp) for sp in ("pm2.5", "pm10")}
    S["hood_opt"]["D28P50"] = {sp: S["plan"]["hooded"][sp] for sp in ("pm2.5", "pm10")}
    # ---- Lagrangian cross-check
    S["lagrangian"] = {}
    for d in ("exposed", "hooded", "multihole"):
        for th in (0, 90, 180):
            cid = f"plan_{d}_U4_d{th}"
            if cid in C and "error" not in C[cid]:
                S["lagrangian"][cid] = dict(lagr=lagrangian_check(C, cid), euler=C[cid]["aspiration"])
    # ---- BME688 exchange
    S["bme"] = {}
    for opt in ("left", "side", "cross"):
        rows = {k: v for k, v in C.items() if k.startswith(f"bme_{opt}_")}
        S["bme"][opt] = {int(k.split("_d")[-1]): exchange_tau(v) for k, v in rows.items()}
    # ---- side view
    S["side"] = {}
    for k, v in C.items():
        if k.startswith("side_") and "error" not in v:
            S["side"][k] = {kk: v.get(kk) for kk in ("aspiration", "reingest_probe", "reingest_cavity")}
            S["side"][k]["bme_tau_s"] = exchange_tau(v)
    S["rain"] = {}
    for d in ("exposed", "visor", "hooded"):
        cid = f"side_{d}_U4_front"
        if cid in C and "error" not in C[cid]:
            S["rain"][d] = rain_check(C, cid)
    json.dump(S, open(os.path.join(RES, "summary.json"), "w"), indent=1, default=float)
    figures(C, S)
    return S


def _intkeys(o):
    if isinstance(o, dict):
        return {(int(k) if isinstance(k, str) and k.lstrip("-").isdigit() else k): _intkeys(v) for k, v in o.items()}
    return o


def figures(C, S):
    S = _intkeys(S)
    # 1. flow + 10 um maps, 3 designs x (0, 90, 180)
    fig, axs = plt.subplots(3, 3, figsize=(11, 11))
    for i, d in enumerate(("exposed", "hooded", "multihole")):
        for j, th in enumerate((0, 90, 180)):
            cid = f"plan_{d}_U4_d{th}"
            if cid in C and "error" not in C[cid]:
                im = field_panel(axs[i, j], cid, C, "pm10", f"{ {'exposed': 'Exposed', 'hooded': 'Louvered hood', 'multihole': 'Multi-hole'}[d]}, {th}°  ·  A10 = {C[cid]['aspiration']['pm10']:.2f}")
    cb = fig.colorbar(im, ax=axs, shrink=0.5, location="bottom", pad=0.03)
    cb.set_label("10 µm particle concentration / free-stream (wind 4 m/s, left → right; orange dot = PMS7003 inlet)")
    fig.savefig(os.path.join(RES, "fig_plan_fields.png"), dpi=110, bbox_inches="tight"); plt.close(fig)

    # 2. aspiration vs direction (polar-like line chart, mirrored to 360)
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    ang = [0, 45, 90, 135, 180, 225, 270, 315, 360]
    mir = {0: 0, 45: 45, 90: 90, 135: 135, 180: 180, 225: 135, 270: 90, 315: 45, 360: 0}
    for ax, sp in zip(axs, ("pm2.5", "pm10")):
        for d in ("exposed", "multihole", "hooded"):
            st = S["plan"][d][sp]
            if st:
                ax.plot(ang, [st["by_dir"][mir[a]] for a in ang], "-o", color=COL[d], lw=2.2 if d == "hooded" else 1.6, ms=4, label=LABEL[d])
        ax.axhline(1, color=MUTED, lw=0.8, ls="--")
        ax.set_xticks(ang[:-1] + [360]); ax.set_xlabel("wind direction relative to the inlet (°)")
        ax.set_title(f"{'PM2.5 (2.5 µm)' if sp == 'pm2.5' else 'PM10 (10 µm)'} aspiration efficiency at 4 m/s", color=INK)
        ax.grid(axis="y", color=GRID)
    axs[0].set_ylabel("sampled / ambient concentration")
    h, l = axs[1].get_legend_handles_labels()
    fig.legend(h, l, frameon=False, fontsize=9, loc="lower center", ncol=3)
    fig.tight_layout(rect=(0, 0.08, 1, 1)); fig.savefig(os.path.join(RES, "fig_aspiration_dirs.png"), dpi=120); plt.close(fig)

    # 3. hood optimisation bars
    fig, ax = plt.subplots(figsize=(8, 3.6))
    vs = ["D16P50", "D28P50", "D40P50", "D28open"]
    lab = ["16 mm, 50 % louvers", "28 mm, 50 % louvers\n(PolSo-19)", "40 mm, 50 % louvers", "28 mm, no louvers"]
    xs = np.arange(len(vs))
    for k, sp in enumerate(("pm2.5", "pm10")):
        vals = [S["hood_opt"][v][sp]["rms_bias"] * 100 if S["hood_opt"][v][sp] else np.nan for v in vs]
        b = ax.bar(xs + (k - 0.5) * 0.36, vals, 0.34, color=["#F4C766", "#EFA100"][k], label=f"{'PM2.5' if k == 0 else 'PM10'} RMS bias over all directions")
        ax.bar_label(b, fmt="%.0f%%", fontsize=8, color=INK)
    ax.set_xticks(xs); ax.set_xticklabels(lab, fontsize=9)
    ax.set_ylim(0, 100); ax.set_ylabel("RMS sampling bias (%)"); ax.legend(frameon=False, fontsize=9, loc="upper left", ncol=2); ax.grid(axis="y", color=GRID)
    ax.set_title("Hood geometry sweep, 4 m/s wind (lower is better)", color=INK)
    fig.tight_layout(); fig.savefig(os.path.join(RES, "fig_hood_opt.png"), dpi=120); plt.close(fig)

    # 4. BME exchange
    fig, ax = plt.subplots(figsize=(7, 3.4))
    for k, (opt, lab_) in enumerate([("left", "Left-face slot (as drawn)"), ("side", "Side-face slot"), ("cross", "Two slots (cross-vented)")]):
        d = S["bme"].get(opt, {})
        th = sorted(d)
        if th:
            ax.plot(th, [d[t] if d[t] is not None else np.nan for t in th], "-o",
                    color=["#9AA6B2", "#2E7DD7", "#1BAF7A"][k], label=lab_)
    ax.set_xticks([0, 90, 180, 270]); ax.set_xlabel("wind direction (°)"); ax.set_ylabel("exchange time constant at 1 m/s (s)")
    ax.set_title("BME688 chamber: how fast outside air replaces chamber air", color=INK)
    ax.grid(axis="y", color=GRID); ax.legend(frameon=False, fontsize=9)
    fig.tight_layout(); fig.savefig(os.path.join(RES, "fig_bme.png"), dpi=120); plt.close(fig)

    # 5. side view: flow + exhaust tag
    fig, axs = plt.subplots(2, 2, figsize=(11, 10))
    for i, d in enumerate(("exposed", "hooded")):
        for j, side in enumerate(("front", "behind")):
            cid = f"side_{d}_U4_{side}"
            if cid in C and "error" not in C[cid]:
                im = field_panel(axs[i, j], cid, C, "exh_tag", f"{'Exposed' if d == 'exposed' else 'Proposed hood + deflector'}, wind from {'inlet side' if side == 'front' else 'behind'}",
                                 win=130, vmin=0, vmax=0.05)
    cb = fig.colorbar(im, ax=axs, shrink=0.5, location="bottom", pad=0.03)
    cb.set_label("PMS7003 exhaust air fraction (side section, wind 4 m/s left → right)")
    fig.savefig(os.path.join(RES, "fig_side_fields.png"), dpi=110, bbox_inches="tight"); plt.close(fig)


if __name__ == "__main__":
    S = main()
    print(json.dumps({k: S[k] for k in ("n_cases", "errors")}, indent=1))
