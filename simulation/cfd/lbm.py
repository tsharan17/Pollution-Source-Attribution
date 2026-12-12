"""
2-D lattice-Boltzmann CFD solver for the PolSo-19 enclosure study.

Flow : D2Q9, BGK + Smagorinsky LES sub-grid model, halfway bounce-back walls,
       equilibrium velocity inlet (x = 0), zero-gradient outlet, free-slip top/bottom.
       Cell type 2 = outflow boundary at a prescribed velocity (PMS7003 fan suction),
       cell type 3 = inflow boundary at a prescribed velocity (PMS7003 exhaust).
Scalars: D2Q5 advection-diffusion, one field per species. Particle species move with
       the "equilibrium Eulerian" velocity v = u + tau_p (g - Du/Dt) (Ferry & Balachandar),
       valid for small Stokes numbers; large particles are cross-checked with
       Lagrangian tracking in post-processing.
All quantities inside the kernels are in lattice units.
"""
import numpy as np
from numba import njit, prange

EX = np.array([0, 1, 0, -1, 0, 1, -1, -1, 1], np.int64)
EY = np.array([0, 0, 1, 0, -1, 1, 1, -1, -1], np.int64)
W = np.array([4 / 9, 1 / 9, 1 / 9, 1 / 9, 1 / 9, 1 / 36, 1 / 36, 1 / 36, 1 / 36])
OPP = np.array([0, 3, 4, 1, 2, 7, 8, 5, 6], np.int64)
# specular partner (flip y component) for free-slip walls
SPY = np.array([0, 1, 4, 3, 2, 8, 7, 6, 5], np.int64)

GX = np.array([0, 1, 0, -1, 0], np.int64)
GY = np.array([0, 0, 1, 0, -1], np.int64)
GW = np.array([1 / 3, 1 / 6, 1 / 6, 1 / 6, 1 / 6])
GOPP = np.array([0, 3, 4, 1, 2], np.int64)

FLUID, SOLID, SINK, EXHAUST = 0, 1, 2, 3


@njit(inline="always")
def feq_i(i, rho, ux, uy):
    eu = EX[i] * ux + EY[i] * uy
    return W[i] * rho * (1.0 + 3.0 * eu + 4.5 * eu * eu - 1.5 * (ux * ux + uy * uy))


@njit(parallel=True, cache=True)
def flow_step(f, fn, ct, bux, buy, rho, ux, uy, nueff, uin_x, uin_y, taucol, cs):
    nx, ny = ct.shape
    for x in prange(nx):
        fl = np.empty(9)
        for y in range(ny):
            if ct[x, y] != FLUID:
                continue
            for i in range(9):
                xs = x - EX[i]
                ys = y - EY[i]
                if xs < 0:
                    fl[i] = feq_i(i, 1.0, uin_x, uin_y)
                    continue
                if xs >= nx:
                    xs = nx - 1
                if ys < 0 or ys >= ny:          # free slip: specular reflection
                    j = SPY[i]
                    xr = x - EX[i]
                    if xr < 0:
                        xr = 0
                    if xr >= nx:
                        xr = nx - 1
                    fl[i] = f[j, xr, y]
                    continue
                t = ct[xs, ys]
                if t == FLUID:
                    fl[i] = f[i, xs, ys]
                elif t == SOLID:
                    fl[i] = f[OPP[i], x, y]
                else:                            # prescribed-velocity boundary node
                    fl[i] = feq_i(i, rho[x, y], bux[xs, ys], buy[xs, ys])
            r = 0.0
            mx = 0.0
            my = 0.0
            for i in range(9):
                r += fl[i]
                mx += fl[i] * EX[i]
                my += fl[i] * EY[i]
            vx = mx / r
            vy = my / r
            pxx = 0.0
            pyy = 0.0
            pxy = 0.0
            for i in range(9):
                d = fl[i] - feq_i(i, r, vx, vy)
                pxx += EX[i] * EX[i] * d
                pyy += EY[i] * EY[i] * d
                pxy += EX[i] * EY[i] * d
            q = np.sqrt(pxx * pxx + pyy * pyy + 2.0 * pxy * pxy)
            tau0 = taucol[x]                    # sponge layer near the outlet raises tau
            te = 0.5 * (tau0 + np.sqrt(tau0 * tau0 + 18.0 * 1.41421356 * cs * cs * q / r))
            om = 1.0 / te
            for i in range(9):
                fe = feq_i(i, r, vx, vy)
                fn[i, x, y] = fl[i] - om * (fl[i] - fe)
            rho[x, y] = r
            ux[x, y] = vx
            uy[x, y] = vy
            nueff[x, y] = (te - 0.5) / 3.0


@njit(parallel=True, cache=True)
def accel(ct, ux, uy, uxp, uyp, ax, ay):
    """Fluid acceleration Du/Dt = du/dt + u.grad(u) (lattice units)."""
    nx, ny = ct.shape
    for x in prange(1, nx - 1):
        for y in range(1, ny - 1):
            if ct[x, y] != FLUID:
                ax[x, y] = 0.0
                ay[x, y] = 0.0
                continue
            xm = x - 1 if ct[x - 1, y] == FLUID else x
            xp = x + 1 if ct[x + 1, y] == FLUID else x
            ym = y - 1 if ct[x, y - 1] == FLUID else y
            yp = y + 1 if ct[x, y + 1] == FLUID else y
            dxx = max(xp - xm, 1)
            dyy = max(yp - ym, 1)
            dudx = (ux[xp, y] - ux[xm, y]) / dxx
            dudy = (ux[x, yp] - ux[x, ym]) / dyy
            dvdx = (uy[xp, y] - uy[xm, y]) / dxx
            dvdy = (uy[x, yp] - uy[x, ym]) / dyy
            ax[x, y] = (ux[x, y] - uxp[x, y]) + ux[x, y] * dudx + uy[x, y] * dudy
            ay[x, y] = (uy[x, y] - uyp[x, y]) + ux[x, y] * dvdx + uy[x, y] * dvdy


@njit(inline="always")
def geq_i(i, c, vx, vy):
    return GW[i] * c * (1.0 + 3.0 * (GX[i] * vx + GY[i] * vy))


@njit(parallel=True, cache=True)
def scalar_step(g, gn, ct, bux, buy, ux, uy, ax, ay, nueff, conc, cin, cex, taup, gxl, gyl,
                d0, nu0, sct, dmax):
    """Advance every species one step. g[s, i, x, y]."""
    ns = g.shape[0]
    nx, ny = ct.shape
    for x in prange(nx):
        gl = np.empty(5)
        for y in range(ny):
            if ct[x, y] != FLUID:
                continue
            dturb = d0 + max(nueff[x, y] - nu0, 0.0) / sct
            tg = 0.5 + 3.0 * dturb
            for s in range(ns):
                # species velocity with inertial / settling drift (clamped)
                dvx = taup[s] * (gxl - ax[x, y])
                dvy = taup[s] * (gyl - ay[x, y])
                m = np.sqrt(dvx * dvx + dvy * dvy)
                if m > dmax:
                    dvx *= dmax / m
                    dvy *= dmax / m
                vx = ux[x, y] + dvx
                vy = uy[x, y] + dvy
                for i in range(5):
                    xs = x - GX[i]
                    ys = y - GY[i]
                    if xs < 0:
                        gl[i] = geq_i(i, cin[s], vx, vy)
                        continue
                    if xs >= nx:
                        xs = nx - 1
                    if ys < 0 or ys >= ny:
                        gl[i] = g[s, GOPP[i], x, y]
                        continue
                    t = ct[xs, ys]
                    if t == FLUID:
                        gl[i] = g[s, i, xs, ys]
                    elif t == SOLID:
                        # bounce-back; the inertial/settling drift towards the wall is
                        # removed (particles that hit a wall deposit and stay there)
                        dn = -(dvx * GX[i] + dvy * GY[i])       # drift along e_opp (towards wall)
                        gl[i] = g[s, GOPP[i], x, y]
                        if dn > 0.0:
                            gl[i] -= 6.0 * GW[i] * conc[s, x, y] * dn
                            if gl[i] < 0.0:
                                gl[i] = 0.0
                    elif t == SINK:              # outflow: zero gradient
                        gl[i] = geq_i(i, conc[s, x, y], bux[xs, ys] + dvx, buy[xs, ys] + dvy)
                    else:                        # exhaust: prescribed concentration
                        gl[i] = geq_i(i, cex[s], bux[xs, ys] + dvx, buy[xs, ys] + dvy)
                c = gl[0] + gl[1] + gl[2] + gl[3] + gl[4]
                om = 1.0 / tg
                for i in range(5):
                    gn[s, i, x, y] = gl[i] - om * (gl[i] - geq_i(i, c, vx, vy))
                conc[s, x, y] = c


def init_flow(ct, uin):
    nx, ny = ct.shape
    f = np.zeros((9, nx, ny))
    for i in range(9):
        eu = EX[i] * uin[0] + EY[i] * uin[1]
        f[i] = W[i] * (1 + 3 * eu + 4.5 * eu * eu - 1.5 * (uin[0] ** 2 + uin[1] ** 2))
    f[:, ct != FLUID] = 0.0
    return f


def init_scalar(ct, c0, vx=0.0, vy=0.0):
    nx, ny = ct.shape
    ns = len(c0)
    g = np.zeros((ns, 5, nx, ny))
    for s in range(ns):
        for i in range(5):
            g[s, i] = GW[i] * c0[s] * (1 + 3 * (GX[i] * vx + GY[i] * vy))
    g[:, :, ct != FLUID] = 0.0
    return g
