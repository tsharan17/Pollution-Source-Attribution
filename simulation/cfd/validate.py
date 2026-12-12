"""Solver check: flow past a square cylinder at Re = 100 (and drag at Re = 1000 with LES).
Reference: Strouhal number St ~ 0.14-0.15 (Okajima 1982; Sohankar et al. 1998), confined
by ~8 % blockage here which raises St slightly."""
import json
import sys
import time
import numpy as np
import lbm


def run(re, steps, D=20, nx=600, ny=240, u=0.05, cs=0.0):
    ct = np.zeros((nx, ny), np.int8)
    x0, y0 = 150, ny // 2 - D // 2 + 1          # tiny offset breaks symmetry
    ct[x0:x0 + D, y0:y0 + D] = lbm.SOLID
    nu = u * D / re
    tau = 0.5 + 3 * nu
    f = lbm.init_flow(ct, (u, 0.0))
    fn = f.copy()
    rho = np.ones((nx, ny)); ux = np.full((nx, ny), u); uy = np.zeros((nx, ny)); nue = np.zeros((nx, ny))
    z = np.zeros((nx, ny))
    probe = []
    t0 = time.time()
    for n in range(steps):
        lbm.flow_step(f, fn, ct, z, z, rho, ux, uy, nue, u, 0.0, np.full(nx, tau), cs)
        f, fn = fn, f
        probe.append(uy[x0 + 4 * D, ny // 2])
    el = time.time() - t0
    p = np.array(probe[steps // 2:])
    p = p - p.mean()
    spec = np.abs(np.fft.rfft(p * np.hanning(len(p))))
    fr = np.fft.rfftfreq(len(p))
    k = np.argmax(spec[1:]) + 1
    st = fr[k] * D / u
    mlups = nx * ny * steps / el / 1e6
    return dict(re=re, St=round(float(st), 4), mlups=round(mlups, 1), seconds=round(el, 1))


if __name__ == "__main__":
    out = [run(100, 40000), run(1000, 40000, cs=0.15)]
    for o in out:
        print(o)
    json.dump(out, open(sys.argv[1] if len(sys.argv) > 1 else "validation.json", "w"), indent=1)
