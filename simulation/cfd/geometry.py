"""
PolSo-19 enclosure geometries (2-D sections), dimensions in mm from the PolSo-19 design
image (~150 W x 80 D x 120 H mm). Every design is a list of primitives in the BODY frame,
applied in order and rasterised onto the CFD grid after rotating the body to the wind.

Plan section  (top view, cut through the PM inlet):  x = width 0..150, y = depth 0..80,
              PM inlet on the left face (x = 0) at y = 40.  Wind angle 0 deg = wind blowing
              straight into the inlet face, 180 deg = wind from behind.
Side section  (front view, cut through the PM inlet): x = width 0..150, z = height 0..120,
              PM inlet on the left face at z = 82, BME688 vent below it, PMS exhaust on top.

Primitive: (kind, cell_type, params, tag)
  rect : params = (x0, x1, y0, y1)
  seg  : params = (xa, ya, xb, yb, thickness)  - a thick line, used for slanted louvers
Cell types follow lbm.py: 0 fluid, 1 solid, 2 sink (fan suction), 3 exhaust.
Tags mark measurement regions: 'probe' (air entering the PMS7003), 'cavity' (BME688
chamber), 'vent_out' (air just outside the BME vent).
"""
import numpy as np

S, F, SINK, EXH = 1, 0, 2, 3
BOX_W, BOX_D, BOX_H = 150.0, 80.0, 120.0
INLET = 8.0                     # PMS inlet duct width (mm)


# ----------------------------------------------------------------------------- plan view
def plan_box():
    return [("rect", S, (0, BOX_W, 0, BOX_D), None)]


def plan_inlet_duct(y0=40.0):
    h = INLET / 2
    return [("rect", F, (0, 22, y0 - h, y0 + h), None),
            ("rect", F, (8, 22, y0 - h, y0 + h), "probe"),
            ("rect", SINK, (22, 26, y0 - h, y0 + h), "sink")]


def plan_exposed():
    return plan_box() + plan_inlet_duct()


def plan_hooded(depth=28.0, porosity=0.5, width=60.0, pitch=12.0, t=3.0):
    """Louvered hood in front of the inlet. porosity = open fraction of the outer face
    (1.0 = no louvers, i.e. an open recessed bay). A solid slat always sits on the inlet
    axis so there is no straight line of sight from the wind into the inlet."""
    g = plan_box() + plan_inlet_duct()
    yc = 40.0
    g += [("rect", S, (-depth, 0, yc + width / 2 - t, yc + width / 2), None),
          ("rect", S, (-depth, 0, yc - width / 2, yc - width / 2 + t), None)]
    if porosity < 0.999:
        solid = pitch * (1 - porosity)
        n = int(np.ceil(width / pitch)) + 1
        for k in range(-n, n + 1):
            y0 = yc + k * pitch - solid / 2
            y1 = y0 + solid
            y0, y1 = max(y0, yc - width / 2), min(y1, yc + width / 2)
            if y1 > y0:
                g.append(("rect", S, (-depth, -depth + t, y0, y1), None))
    return g


def plan_multihole(hole=4.0):
    g = plan_box()
    g += [("rect", F, (3, 11, 8, 72), None)]                               # internal manifold
    for yc in (16.0, 64.0):                                                 # two holes, left face
        g.append(("rect", F, (0, 3, yc - hole / 2, yc + hole / 2), None))
    g += [("rect", F, (7 - hole / 2, 7 + hole / 2, 0, 8), None),           # front-face hole
          ("rect", F, (7 - hole / 2, 7 + hole / 2, 72, 80), None)]         # back-face hole
    g += [("rect", F, (11, 22, 40 - INLET / 2, 40 + INLET / 2), None),
          ("rect", F, (12, 22, 40 - INLET / 2, 40 + INLET / 2), "probe"),
          ("rect", SINK, (22, 26, 40 - INLET / 2, 40 + INLET / 2), "sink")]
    return g


# BME688 vent options (plan cut at the BME height, no hood at this height)
def plan_bme(option):
    g = plan_box()
    if option == "left":            # as drawn in PolSo-19: slot on the left face
        g += [("rect", F, (0, 3, 37, 43), None), ("rect", F, (3, 23, 28, 52), "cavity"),
              ("rect", F, (-6, 0, 34, 46), "vent_out")]
    elif option == "side":          # slot on the front (side) face
        g += [("rect", F, (14, 20, 0, 3), None), ("rect", F, (5, 29, 3, 23), "cavity"),
              ("rect", F, (11, 23, -6, 0), "vent_out")]
    elif option == "cross":         # left slot + side slot -> cross-ventilated chamber
        g += [("rect", F, (0, 3, 9, 15), None), ("rect", F, (14, 20, 0, 3), None),
              ("rect", F, (3, 29, 3, 23), "cavity"), ("rect", F, (-6, 0, 6, 18), "vent_out")]
    return g


# ----------------------------------------------------------------------------- side view
def side_common(exposed_exhaust=True):
    g = [("rect", S, (0, BOX_W, 0, BOX_H), None)]
    zc, h = 82.0, INLET / 2
    g += [("rect", F, (0, 22, zc - h, zc + h), None),
          ("rect", F, (8, 22, zc - h, zc + h), "probe"),
          ("rect", SINK, (22, 26, zc - h, zc + h), "sink")]
    # BME688 vent + chamber (left face, low)
    g += [("rect", F, (0, 3, 30, 36), None), ("rect", F, (3, 25, 20, 48), "cavity"),
          ("rect", F, (-6, 0, 27, 39), "vent_out")]
    if exposed_exhaust:             # PMS exhaust straight up from the lid centre
        g += [("rect", EXH, (71, 79, 116, 120), "exhaust")]
    return g


def side_exposed():
    return side_common(True)


def side_hooded(depth=28.0, louver_deg=45.0, pitch=12.0, t=4.0, cover=True, drip=True):
    """Proposed PolSo-19: roof + louvered outer face sloping down-and-out, open bottom,
    drip lip; exhaust moved to the rear of the lid under a deflector that sends it
    away from the inlet side."""
    g = side_common(exposed_exhaust=not cover)
    z_top, z_bot = 104.0, 62.0
    g += [("rect", S, (-depth - 4, 0, z_top, z_top + t), None)]                # roof
    if drip:
        g += [("rect", S, (-depth - 4, -depth - 1, z_top - 6, z_top), None)]   # drip lip
    if louver_deg > 0:
        L = 12.0
        dx = L * np.cos(np.radians(louver_deg))
        dz = L * np.sin(np.radians(louver_deg))
        z = z_top - 4
        while z - dz > z_bot:
            g.append(("seg", S, (-depth + dx, z, -depth, z - dz, t), None))
            z -= pitch
    if cover:
        g += [("rect", EXH, (126, 134, 116, 120), "exhaust"),
              ("rect", S, (112, 150, 128, 131), None),                         # deflector lid
              ("rect", S, (112, 115, 120, 131), None)]                         # inlet-side wall
    return g


# ----------------------------------------------------------------------------- raster
def rasterize(prims, theta_deg, nx, ny, dx_mm, centre_mm, body_centre, mirror=False):
    """Return ct (int8), boundary unit-normal arrays (body direction rotated), tag masks."""
    xs = (np.arange(nx) + 0.5) * dx_mm
    ys = (np.arange(ny) + 0.5) * dx_mm
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    th = np.radians(theta_deg)
    c, s = np.cos(th), np.sin(th)
    # domain -> body (inverse rotation)
    Xd, Yd = X - centre_mm[0], Y - centre_mm[1]
    if mirror:
        Xd = -Xd
    bx = body_centre[0] + c * Xd + s * Yd
    by = body_centre[1] - s * Xd + c * Yd
    ct = np.zeros((nx, ny), np.int8)
    tags = {}
    for kind, typ, p, tag in prims:
        if kind == "rect":
            m = (bx >= p[0]) & (bx < p[1]) & (by >= p[2]) & (by < p[3])
        else:
            xa, ya, xb, yb, t = p
            vx, vy = xb - xa, yb - ya
            L2 = vx * vx + vy * vy
            u = np.clip(((bx - xa) * vx + (by - ya) * vy) / L2, 0, 1)
            m = np.hypot(bx - (xa + u * vx), by - (ya + u * vy)) <= t / 2
        ct[m] = typ
        if tag:
            tags[tag] = tags.get(tag, np.zeros_like(m)) | m
    # body-frame "into the box" direction (+x) rotated into the domain
    direction = np.array([-c if mirror else c, s])
    # exhaust blows +z in body frame for side view (handled by caller)
    return ct, tags, direction, (bx, by)
