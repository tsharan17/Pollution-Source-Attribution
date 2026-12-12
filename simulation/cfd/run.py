"""
PolSo-19 CFD campaign runner.  python run.py [quick]
Each case is written to results/cases/<id>.json (+ mean fields .npz) so the campaign is
resumable. Physical assumptions are all in PHYS below.
"""
import json
import os
import sys
import time
import numpy as np
import lbm
import geometry as G

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results", "cases")
os.makedirs(OUT, exist_ok=True)

PHYS = dict(
    nu_air=1.5e-5,            # m2/s
    mu_air=1.81e-5,           # Pa s
    rho_p=1000.0,             # kg/m3 (aerodynamic diameters)
    lam=0.068e-6,             # mean free path, m
    u_sample=0.06,            # m/s at the 8 mm PMS inlet duct: ~0.09 L/min fan flow (Ouimette et al. 2022 est.)
    u_exhaust=0.06,           # m/s PMS exhaust (same flow)
    re_eff=1500.0,            # simulated Reynolds number (box width); real: 1e4-4e4 (see report)
    u_lb=0.08,                # lattice wind speed
    cs=0.15,                  # Smagorinsky constant
    d0=0.002,                 # lattice molecular/numerical diffusivity for scalars
    sct=0.7,                  # turbulent Schmidt number
    dmax=0.02,                # clamp on particle drift velocity (lattice units)
)
SIZES_UM = [2.5, 10.0]          # 1 um behaves like gas (A > 0.97 in trial runs)


def taup(d_um):
    d = d_um * 1e-6
    lam = PHYS["lam"]
    cc = 1 + (2 * lam / d) * (1.257 + 0.4 * np.exp(-1.1 * d / (2 * lam)))
    return PHYS["rho_p"] * d * d * cc / (18 * PHYS["mu_air"])


def run_case(cid, view, design, kw, theta, U, mirror=False, steps=18000, avg_from=8000,
             switch_at=6000, dx_mm=2.0, nx=400, ny=300, centre=(260.0, 300.0), save_fields=True):
    path = os.path.join(OUT, cid + ".json")
    if os.path.exists(path):
        return json.load(open(path))
    prims = getattr(G, design)(**kw)
    bc = (G.BOX_W / 2, G.BOX_D / 2) if view == "plan" else (G.BOX_W / 2, G.BOX_H / 2)
    ct, tags, into, _ = G.rasterize(prims, theta, nx, ny, dx_mm, centre, bc, mirror=mirror)
    u_lb = PHYS["u_lb"]
    dt = dx_mm * 1e-3 * u_lb / U
    L_lb = G.BOX_W / dx_mm
    nu_lb = u_lb * L_lb / PHYS["re_eff"]
    tau0 = 0.5 + 3 * nu_lb
    nsp = 60                                    # outlet sponge: tau ramps up to 0.9
    taucol = np.full(nx, tau0)
    taucol[nx - nsp:] = tau0 + (0.9 - tau0) * np.linspace(0, 1, nsp) ** 2
    us = u_lb * PHYS["u_sample"] / U
    ue = u_lb * PHYS["u_exhaust"] / U
    bux = np.zeros((nx, ny)); buy = np.zeros((nx, ny))
    bux[ct == lbm.SINK] = us * into[0]; buy[ct == lbm.SINK] = us * into[1]
    up = np.array([-into[1], into[0]]) if not mirror else np.array([0.0, 1.0])
    if view == "side":
        up = np.array([0.0, 1.0])
    bux[ct == lbm.EXHAUST] = ue * up[0]; buy[ct == lbm.EXHAUST] = ue * up[1]

    # species: gas, 1, 2.5, 10 um, [exhaust tag], gas step
    names = ["gas"] + [f"pm{d:g}" for d in SIZES_UM]
    tp = [0.0] + [taup(d) / dt for d in SIZES_UM]
    cin = [1.0] * len(names)
    c0 = [1.0] * len(names)
    has_exh = bool((ct == lbm.EXHAUST).any())
    if has_exh:
        names.append("exh_tag"); tp.append(0.0); cin.append(0.0); c0.append(0.0)
    if view == "side":
        names.append("step"); tp.append(0.0); cin.append(0.0); c0.append(0.0)
    if design.startswith("plan_bme"):            # gas-exchange runs: carrier gas + step only
        names, tp, cin, c0 = ["gas", "step"], [0.0, 0.0], [1.0, 0.0], [1.0, 0.0]
    ns = len(names)
    tp = np.array(tp); cin = np.array(cin, float)
    cex = np.zeros(ns)
    gyl = -9.81 * dt * dt / (dx_mm * 1e-3) if view == "side" else 0.0

    f = lbm.init_flow(ct, (u_lb, 0.0)).astype(np.float32); fn = f.copy()
    rho = np.ones((nx, ny)); ux = np.zeros((nx, ny)); uy = np.zeros((nx, ny))
    ux[ct == 0] = u_lb
    nue = np.zeros((nx, ny)); uxp = ux.copy(); uyp = uy.copy()
    ax = np.zeros((nx, ny)); ay = np.zeros((nx, ny))
    g = lbm.init_scalar(ct, c0, u_lb, 0.0).astype(np.float32); gn = g.copy()
    conc = np.zeros((ns, nx, ny), np.float32)
    for s in range(ns):
        conc[s][ct == 0] = c0[s]

    probe = tags.get("probe", np.zeros((nx, ny), bool)) & (ct == 0)
    cav = tags.get("cavity", np.zeros((nx, ny), bool)) & (ct == 0)
    vout = tags.get("vent_out", np.zeros((nx, ny), bool)) & (ct == 0)
    i_step = names.index("step") if "step" in names else -1
    i_tag = names.index("exh_tag") if "exh_tag" in names else -1

    acc_c = np.zeros(ns); n_acc = 0
    mux = np.zeros((nx, ny)); muy = np.zeros((nx, ny)); mc = np.zeros((ns, nx, ny)); mnu = np.zeros((nx, ny))
    ts_cav, ts_out = [], []
    t0 = time.time()
    for n in range(steps):
        if n == switch_at and i_step >= 0:
            cin[i_step] = 1.0
        lbm.flow_step(f, fn, ct, bux, buy, rho, ux, uy, nue, u_lb, 0.0, taucol, PHYS["cs"])
        f, fn = fn, f
        lbm.accel(ct, ux, uy, uxp, uyp, ax, ay)
        uxp[:] = ux; uyp[:] = uy
        if has_exh and probe.any():
            for s in range(ns):
                cex[s] = conc[s][probe].mean()          # exhaust carries what was sampled
            if i_tag >= 0:
                cex[i_tag] = 1.0
        lbm.scalar_step(g, gn, ct, bux, buy, ux, uy, ax, ay, nue, conc, cin, cex, tp, 0.0, gyl,
                        PHYS["d0"], nu_lb, PHYS["sct"], PHYS["dmax"])
        g, gn = gn, g
        if cav.any() and n >= switch_at and n % 20 == 0:
            ts_cav.append(conc[i_step][cav].mean()); ts_out.append(conc[i_step][vout].mean())
        if n >= avg_from:
            if probe.any():
                acc_c += np.array([conc[s][probe].mean() for s in range(ns)])
            n_acc += 1
            if n % 10 == 0:
                mux += ux; muy += uy; mc += conc; mnu += nue
        if not np.isfinite(rho[nx // 2, ny // 2]):
            raise RuntimeError(f"{cid}: diverged at step {n}")
    el = time.time() - t0
    k = max(1, (steps - avg_from + 9) // 10)
    res = dict(id=cid, re_eff=PHYS["re_eff"], view=view, design=design, kw=kw, theta=theta, U=U, mirror=mirror,
               dt=dt, dx_mm=dx_mm, steps=steps, seconds=round(el, 1), species=names,
               taup_lb=[round(float(v), 4) for v in tp])
    if probe.any():
        a = acc_c / max(n_acc, 1)
        res["sampled"] = {nm: round(float(v), 4) for nm, v in zip(names, a)}
        # aspiration efficiency relative to the gas (removes any numerical bias in the duct)
        res["aspiration"] = {nm: round(float(a[s] / a[0]), 4) for s, nm in enumerate(names) if nm.startswith("pm")}
        if i_tag >= 0:
            res["reingest_probe"] = round(float(a[i_tag]), 5)
    if cav.any():
        tc = np.array(ts_cav); to = np.array(ts_out)
        tt = np.arange(len(tc)) * 20 * dt

        def t63(y):
            j = np.argmax(y >= 0.632)
            return float(tt[j]) if y.max() >= 0.632 else float("nan")
        res["t63_cavity_s"] = t63(tc); res["t63_outside_s"] = t63(to)
        res["exchange_delay_s"] = res["t63_cavity_s"] - res["t63_outside_s"]
        res["ts_cav"] = [round(float(v), 4) for v in tc[::5]]
        res["ts_out"] = [round(float(v), 4) for v in to[::5]]
        res["ts_dt"] = 100 * dt
        if i_tag >= 0:
            res["reingest_cavity"] = round(float((mc[i_tag] / k)[cav].mean()), 5)
    if save_fields:
        np.savez_compressed(os.path.join(OUT, cid + ".npz"), ct=ct, ux=(mux / k).astype(np.float32),
                            uy=(muy / k).astype(np.float32), nu=(mnu / k).astype(np.float32),
                            c=(mc / k).astype(np.float16), names=np.array(names))
    json.dump(res, open(path, "w"))
    return res


def campaign(quick=False):
    cases = []
    st = dict(steps=4000, avg_from=2000, switch_at=1000) if quick else {}
    dirs = [0, 45, 90, 135, 180]
    # 1) plan view: inlet design x wind direction x speed
    for U in (4.0, 1.0):
        for name, fn, kw in [("exposed", "plan_exposed", {}), ("hooded", "plan_hooded", {}),
                             ("multihole", "plan_multihole", {})]:
            for th in (dirs if U == 4.0 else [0, 180]):
                cases.append((f"plan_{name}_U{U:g}_d{th}", "plan", fn, kw, th, U, False))
    # 2) hood optimisation at 4 m/s
    for tag, kw in [("D16P50", dict(depth=16.0)), ("D40P50", dict(depth=40.0)),
                    ("D28open", dict(porosity=1.0))]:
        for th in dirs:
            cases.append((f"hood_{tag}_U4_d{th}", "plan", "plan_hooded", kw, th, 4.0, False))
    # 3) BME688 vent placement (gas exchange; Re-scaled so one speed suffices)
    for opt, ds in [("left", [0, 90, 180]), ("side", [0, 90, 180, 270]), ("cross", [0, 90, 180, 270])]:
        for th in ds:
            cases.append((f"bme_{opt}_d{th}", "plan", "plan_bme", dict(option=opt), th, 1.0, False))
    # 4) side view: hood + exhaust + BME, wind from the inlet side / from behind
    for U in (4.0, 0.3):
        for name, fn in [("exposed", "side_exposed"), ("hooded", "side_hooded")]:
            for mir in (False, True):
                cases.append((f"side_{name}_U{U:g}_{'behind' if mir else 'front'}", "side", fn, {}, 0, U, mir))
    out = []
    for cid, view, fn, kw, th, U, mir in cases:
        extra = dict(st)
        if view == "side":
            extra.update(nx=400, ny=320, centre=(260.0, 320.0))
        if fn == "plan_bme" and not quick:
            extra.update(steps=24000, avg_from=23500, switch_at=6000)
        t = time.time()
        try:
            r = run_case(cid, view, fn, kw, th, U, mirror=mir, **extra)
        except Exception as e:  # retry once at a lower simulated Reynolds number
            keep = PHYS["re_eff"]; PHYS["re_eff"] = 900.0
            try:
                r = run_case(cid, view, fn, kw, th, U, mirror=mir, **extra)
            except Exception as e2:
                r = dict(id=cid, error=str(e2))
                json.dump(r, open(os.path.join(OUT, cid + ".json"), "w"))
            PHYS["re_eff"] = keep
        print(f"{cid}: {time.time() - t:.0f}s {r.get('aspiration', '')} {r.get('exchange_delay_s', '')} "
              f"{r.get('reingest_probe', '')} {r.get('error', '')}", flush=True)
        out.append(r)
    return out


if __name__ == "__main__":
    q = len(sys.argv) > 1 and sys.argv[1] == "quick"
    if q:
        OUT = os.path.join(HERE, "results", "quick")
        os.makedirs(OUT, exist_ok=True)
    campaign(quick=q)
