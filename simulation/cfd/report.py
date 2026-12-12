"""Builds results/report.html (self-contained) from results/summary.json and the case files."""
import base64
import json
import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Polygon, FancyArrowPatch
import post
import run as R

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
INK, MUTED, GRID, AMBER, GREEN, BLUE, RED = "#0E1A2B", "#5B6B7F", "#E3E8EE", "#EFA100", "#1BAF7A", "#2E7DD7", "#D64545"


def b64(p):
    return "data:image/png;base64," + base64.b64encode(open(p, "rb").read()).decode()


def side_bars(C, S):
    designs = [("exposed", "Exposed inlet"), ("visor12", "Short visor\n(12 mm)"), ("visor", "Visor\n(28 mm)"), ("hooded", "Louvered hood\n(PolSo-19)")]
    designs = [d for d in designs if f"side_{d[0]}_U4_front" in C]
    fig, axs = plt.subplots(1, 2, figsize=(11, 3.8))
    x = np.arange(len(designs))
    for k, (side, col) in enumerate((("front", AMBER), ("behind", "#B87400"))):
        v = [C[f"side_{d}_U4_{side}"]["aspiration"]["pm10"] for d, _ in designs]
        b = axs[0].bar(x + (k - 0.5) * 0.38, v, 0.36, color=col, label=f"wind from {'inlet side' if side == 'front' else 'behind'}")
        axs[0].bar_label(b, fmt="%.2f", fontsize=8)
    axs[0].axhline(1, color=MUTED, ls="--", lw=0.8)
    axs[0].set_xticks(x); axs[0].set_xticklabels([l for _, l in designs], fontsize=9)
    axs[0].set_title("10 µm aspiration, side section, 4 m/s", color=INK); axs[0].legend(frameon=False, fontsize=8)
    rain = []
    for d, _ in designs:
        rr = post.rain_check(C, f"side_{d}_U4_front") if d not in S.get("rain", {}) else S["rain"][d]
        S.setdefault("rain", {})[d] = rr
        rain.append(rr)
    for k, dd in enumerate(("0.5mm", "1mm", "2mm")):
        b = axs[1].bar(x + (k - 1) * 0.27, [r[dd] * 100 for r in rain], 0.25, color=[BLUE, "#7FA8DD", "#BFD3EE"][k], label=f"{dd} drops")
        axs[1].bar_label(b, fmt="%.1f", fontsize=7)
    axs[1].set_xticks(x); axs[1].set_xticklabels([l for _, l in designs], fontsize=9)
    axs[1].set_ylabel("% of drops reaching the inlet"); axs[1].legend(frameon=False, fontsize=8)
    axs[1].set_title("Wind-driven rain reaching the inlet, 4 m/s", color=INK)
    for a in axs:
        a.grid(axis="y", color=GRID)
    fig.tight_layout(); fig.savefig(os.path.join(RES, "fig_side_compare.png"), dpi=120); plt.close(fig)


def design_drawing(visor_depth):
    """Dimensioned sketch of the recommended PolSo-19 rev B (side + top views)."""
    fig, axs = plt.subplots(1, 2, figsize=(12, 5.2))
    # side view
    ax = axs[0]
    ax.add_patch(Rectangle((0, 0), 150, 120, fc="#E9EDF2", ec=INK, lw=1.5))
    ax.add_patch(Rectangle((-visor_depth - 4, 104), visor_depth + 4, 3, fc=INK))          # visor
    ax.add_patch(Rectangle((-visor_depth - 4, 98), 3, 6, fc=INK))                         # drip lip
    ax.add_patch(Rectangle((0, 78), 22, 8, fc="white", ec=AMBER, lw=1.5))                  # PM duct
    ax.add_patch(Rectangle((22, 72), 46, 22, fc="#FFF1CC", ec=AMBER))
    ax.text(45, 83, "PMS7003", ha="center", va="center", fontsize=8, color=INK)
    ax.add_patch(Rectangle((3, 18), 26, 22, fc="#DDF4EA", ec=GREEN))
    ax.text(16, 29, "BME688\nchamber", ha="center", va="center", fontsize=7, color=INK)
    ax.add_patch(Rectangle((0, 26), 3, 6, fc="white", ec=GREEN))
    ax.add_patch(Rectangle((112, 128), 38, 3, fc=INK)); ax.add_patch(Rectangle((112, 120), 3, 11, fc=INK))
    ax.add_patch(Rectangle((126, 116), 8, 4, fc=RED))
    ax.annotate("", xy=(158, 125), xytext=(134, 123), arrowprops=dict(arrowstyle="->", color=RED))
    ax.text(150, 136, "PMS exhaust under deflector,\nblown away from the inlet", fontsize=7.5, color=RED, ha="right")
    ax.add_patch(Rectangle((60, 40), 60, 25, fc="#DCE4F2", ec=BLUE))
    ax.text(90, 52, "STM32 + power\n(own compartment)", ha="center", va="center", fontsize=7, color=INK)
    ax.add_patch(Rectangle((50, 0), 3, 120, fc="#B9C3CE"))
    ax.annotate("", xy=(-visor_depth - 4, 112), xytext=(0, 112), arrowprops=dict(arrowstyle="<->", color=MUTED))
    ax.text(-visor_depth / 2 - 2, 115, f"{visor_depth + 4:.0f} mm", ha="center", fontsize=8, color=MUTED)
    ax.annotate("", xy=(-6, 82), xytext=(-6, 104), arrowprops=dict(arrowstyle="<->", color=MUTED))
    ax.text(-8, 93, "22 mm", ha="right", fontsize=8, color=MUTED, va="center")
    ax.text(-4, 72, "PM inlet\nflush, 8 mm,\nno mesh", ha="right", fontsize=7.5, color=AMBER)
    ax.text(-4, 22, "BME slot 1\n6 mm", ha="right", fontsize=7.5, color=GREEN)
    ax.set_xlim(-60, 165); ax.set_ylim(-10, 145); ax.set_aspect("equal"); ax.axis("off")
    ax.set_title("Side view (front)  ·  ~150 × 120 × 80 mm", color=INK, fontsize=11)
    # top view
    ax = axs[1]
    ax.add_patch(Rectangle((0, 0), 150, 80, fc="#E9EDF2", ec=INK, lw=1.5))
    ax.add_patch(Rectangle((-visor_depth - 4, 10), visor_depth + 4, 60, fc="none", ec=INK, ls="--"))
    ax.text(-visor_depth / 2 - 2, 74, "visor (above)", ha="center", fontsize=7.5, color=MUTED)
    ax.add_patch(Rectangle((0, 36), 22, 8, fc="white", ec=AMBER, lw=1.5))
    ax.add_patch(Rectangle((3, 3), 26, 20, fc="#DDF4EA", ec=GREEN))
    ax.add_patch(Rectangle((0, 9), 3, 6, fc="white", ec=GREEN)); ax.add_patch(Rectangle((14, 0), 6, 3, fc="white", ec=GREEN))
    ax.text(32, 12, "BME688 chamber,\ncross-vented: slot on the\nleft face + slot on the front face", fontsize=7.5, color=GREEN, va="center")
    ax.add_patch(Rectangle((126, 36), 8, 8, fc=RED))
    ax.text(124, 48, "exhaust", fontsize=7.5, color=RED, ha="right")
    for ang, lab in ((0, "0°"), (90, "90°"), (180, "180°")):
        th = np.radians(ang)
        cx, cy = 75 - 105 * np.cos(th), 40 - 70 * np.sin(th)
        ax.annotate("", xy=(cx + 14 * np.cos(th), cy + 14 * np.sin(th)), xytext=(cx, cy), arrowprops=dict(arrowstyle="->", color=BLUE, lw=1.5))
        ax.text(cx - 6 * np.cos(th), cy - 8 * np.sin(th) - 3, lab, color=BLUE, fontsize=8, ha="center")
    ax.text(75, -58, "Mount with the inlet face pointing AWAY from the prevailing wind (180°)", ha="center", fontsize=8, color=BLUE)
    ax.set_xlim(-60, 190); ax.set_ylim(-64, 115); ax.set_aspect("equal"); ax.axis("off")
    ax.set_title("Top view  ·  wind directions relative to the inlet", color=INK, fontsize=11)
    fig.tight_layout(); fig.savefig(os.path.join(RES, "fig_design.png"), dpi=130); plt.close(fig)


def pct(v):
    return "–" if v is None else f"{v * 100:.1f}%"


def build():
    C = post.load()
    S = json.load(open(os.path.join(RES, "summary.json")))
    side_bars(C, S)
    vd = 28.0
    design_drawing(vd)
    json.dump(S, open(os.path.join(RES, "summary.json"), "w"), indent=1)
    val = json.load(open(os.path.join(HERE, "validation.json")))
    P = R.PHYS

    def row(name, st):
        a, b = st["pm2.5"], st["pm10"]
        return (f"<tr><td>{name}</td><td>{a['mean']:.2f}</td><td>{a['min']:.2f}–{a['max']:.2f}</td><td>{a['rms_bias'] * 100:.0f}%</td>"
                f"<td>{b['mean']:.2f}</td><td>{b['min']:.2f}–{b['max']:.2f}</td><td>{b['rms_bias'] * 100:.0f}%</td></tr>")
    plan_rows = "".join(row(post.LABEL[d], S["plan"][d]) for d in ("exposed", "multihole", "hooded"))
    hood_rows = "".join(row(n, S["hood_opt"][k]) for k, n in (("D16P50", "Hood 16 mm deep, 50 % louvers"), ("D28P50", "Hood 28 mm, 50 % louvers (PolSo-19)"),
                                                            ("D40P50", "Hood 40 mm, 50 % louvers"), ("D28open", "Hood 28 mm, no louvers (open bay)")))
    u1 = "".join(f"<tr><td>{post.LABEL[d]}</td><td>{S['plan'][d]['U1']['0']['pm2.5']:.2f} / {S['plan'][d]['U1']['0']['pm10']:.2f}</td>"
                 f"<td>{S['plan'][d]['U1']['180']['pm2.5']:.2f} / {S['plan'][d]['U1']['180']['pm10']:.2f}</td></tr>" for d in ("exposed", "multihole", "hooded"))
    lag = "".join(f"<tr><td>{k.replace('plan_', '').replace('_U4_d', ', ')}°</td><td>{v['euler']['pm2.5']:.2f}</td><td>{v['lagr']['pm2.5']:.2f}</td>"
                  f"<td>{v['euler']['pm10']:.2f}</td><td>{v['lagr']['pm10']:.2f}</td><td>{int(v['lagr']['tracer_hits']):,}</td></tr>"
                  for k, v in S["lagrangian"].items())

    def bme(opt):
        d = {int(k): v for k, v in S["bme"][opt].items() if v is not None}
        return f"{min(d.values()):.1f}–{max(d.values()):.1f} s" if d else "–"
    sd = S["side"]

    def sv(k, f):
        return sd.get(k, {}).get(f)
    side_rows = ""
    for d, n in (("exposed", "Exposed inlet, exhaust straight up mid-lid"), ("visor12", "Short visor 12 mm + rear exhaust deflector"),
                 ("visor", "Visor 28 mm + rear exhaust deflector"), ("hooded", "Louvered hood 28 mm + rear exhaust deflector (PolSo-19)")):
        if f"side_{d}_U4_front" not in sd:
            continue
        r_ = S["rain"].get(d, {})
        side_rows += (f"<tr><td>{n}</td><td>{sd[f'side_{d}_U4_front']['aspiration']['pm10']:.2f} / {sd[f'side_{d}_U4_behind']['aspiration']['pm10']:.2f}</td>"
                      f"<td>{sd[f'side_{d}_U4_front']['aspiration']['pm2.5']:.2f} / {sd[f'side_{d}_U4_behind']['aspiration']['pm2.5']:.2f}</td>"
                      f"<td>{pct(sv(f'side_{d}_U0.3_behind', 'reingest_probe')) if f'side_{d}_U0.3_behind' in sd else '–'}</td>"
                      f"<td>{r_.get('0.5mm', 0) * 100:.1f}% / {r_.get('1mm', 0) * 100:.1f}% / {r_.get('2mm', 0) * 100:.1f}%</td></tr>")
    figs = {k: b64(os.path.join(RES, f"fig_{k}.png")) for k in ("design", "aspiration_dirs", "plan_fields", "hood_opt", "bme", "side_compare", "side_fields")}
    hrs = S["seconds"] / 3600
    vtag = f"{vd + 4:.0f} mm"
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>PolSo-19 CFD design study</title>
<style>
body{{font-family:Segoe UI,Arial,sans-serif;color:{INK};max-width:1080px;margin:32px auto;padding:0 20px;line-height:1.5;background:#fff}}
h1{{font-size:28px;margin:0 0 4px}} h2{{font-size:20px;margin:36px 0 8px}} h3{{font-size:16px;margin:20px 0 6px}}
.sub{{color:{MUTED};margin:0 0 18px}} .box{{background:#FFF4DB;border-radius:8px;padding:12px 16px;margin:14px 0}}
.ok{{background:#E6F6EF}} table{{border-collapse:collapse;width:100%;font-size:13.5px;margin:8px 0 14px}}
th,td{{border:1px solid #D3DAE3;padding:5px 8px;text-align:left;vertical-align:top}} th{{background:{INK};color:#fff;font-weight:600}}
tr:nth-child(even) td{{background:#F6F8FA}} img{{max-width:100%;border:1px solid #E3E8EE;border-radius:6px;margin:6px 0}}
.kpi{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:14px 0}} .kpi div{{background:#EEF2F6;border-radius:8px;padding:12px}}
.kpi b{{display:block;font-size:24px}} .small{{font-size:12.5px;color:{MUTED}}} code{{background:#EEF2F6;padding:1px 4px;border-radius:3px}}
@media(max-width:700px){{.kpi{{grid-template-columns:1fr 1fr}}}}
</style></head><body>
<h1>PolSo-19 enclosure: CFD-assisted mechanical design study</h1>
<p class="sub">2-D lattice-Boltzmann LES of the PM inlet, BME688 vent and PMS7003 exhaust · {S['n_cases']} CFD cases, {hrs:.1f} CPU-hours · builds on <i>PolSo-19 Simulation Results and Proposed Design Report</i></p>

<div class="box"><b>Evidence status.</b> This replaces the hand-chosen coefficients of the earlier toy model with a solved flow field, but it is still a
<b>2-D, reduced-Reynolds-number</b> simulation (Re ≈ {P['re_eff']:.0f} instead of 10<sup>4</sup>–4·10<sup>4</sup>), with an assumed PMS7003 fan flow. Treat
<b>rankings and trends</b> as the result and absolute percentages as indicative. Every recommendation below must be confirmed with the fan / wind tests in section 7.</div>

<div class="kpi">
<div><b>{S['plan']['hooded']['pm10']['mean']:.2f}</b>mean 10 µm aspiration of the louvered hood at 4 m/s (exposed inlet: {S['plan']['exposed']['pm10']['mean']:.2f})</div>
<div><b>{bme('cross')}</b>BME688 exchange time with a cross-vented chamber at 1 m/s (single slot: {bme('left')})</div>
<div><b>{pct(sv('side_exposed_U0.3_behind','reingest_probe'))} → {pct(sv('side_hooded_U0.3_behind','reingest_probe'))}</b>exhaust re-ingested by the PM inlet in light wind from behind, mid-lid exhaust → rear deflector</div>
<div><b>{S['rain'].get('exposed', {}).get('1mm', 0) * 100:.1f}% → {S['rain'].get('visor', {}).get('1mm', 0) * 100:.1f}%</b>1 mm rain drops reaching the inlet at 4 m/s: no visor → {vtag} visor</div>
</div>

<h2>1. Recommended design: PolSo-19 rev B</h2>
<img src="{figs['design']}">
<table><tr><th>Element</th><th>PolSo-19 (as proposed)</th><th>Rev B (CFD recommendation)</th><th>Why (section)</th></tr>
<tr><td>PM inlet shelter</td><td>Louvered hood 28 mm deep, side cheeks, louvers in front of the inlet</td><td><b>Flush 8 mm inlet with a {vtag} rain visor + 4 mm drip lip above it; no louvers, no side cheeks, no mesh</b></td><td>Louvers and recesses strip coarse particles (§3, §4); the visor keeps 1–2 mm rain out (§6). A 12 mm visor samples 10 µm better (A 0.55–0.63 vs 0.44–0.53) but lets ~1.5 % of 1 mm drops through, so it suits dry-season or covered sites only.</td></tr>
<tr><td>Hood depth (if a hood is kept)</td><td>28 mm</td><td>As shallow as possible: 16 mm beat 28 and 40 mm</td><td>§4</td></tr>
<tr><td>BME688 chamber</td><td>One side-facing vent</td><td><b>Two 6 mm slots on adjacent faces (cross-ventilation), chamber ≈ 26 × 20 mm</b></td><td>Exchange time drops ~15× (§5)</td></tr>
<tr><td>PMS7003 exhaust</td><td>Upward, top</td><td><b>Rear of the lid (≥ 110 mm from the inlet face), under a deflector that opens away from the inlet</b></td><td>Re-ingestion in light wind from behind {pct(sv('side_exposed_U0.3_behind','reingest_probe'))} → {pct(sv('side_hooded_U0.3_behind','reingest_probe'))} (§6)</td></tr>
<tr><td>Mounting</td><td>Not specified</td><td><b>Inlet face pointing away from the prevailing wind</b> (e.g. NE-facing for Mumbai's SW monsoon winds)</td><td>Exposed inlet samples closest to ambient at 135–180° (§3)</td></tr>
<tr><td>Multi-hole inlet</td><td>Alternative</td><td>Not recommended</td><td>Worst-direction loss of PM2.5 (0° wind) (§3)</td></tr>
</table>

<h2>2. Method</h2>
<table><tr><th>Item</th><th>Setting</th></tr>
<tr><td>Solver</td><td>Own 2-D lattice-Boltzmann code (D2Q9, BGK + Smagorinsky LES, C<sub>s</sub> = {P['cs']}), numba-compiled; halfway bounce-back walls, velocity inlet, outflow with sponge layer, free-slip far field.</td></tr>
<tr><td>Validation</td><td>Square cylinder, Re = 100: Strouhal number <b>{val[0]['St']:.2f}</b> (literature 0.14–0.15). At Re = 1000 with LES: {val[1]['St']:.2f} (literature ≈ 0.13), so shedding frequency is over-predicted at higher Re on this grid.</td></tr>
<tr><td>Sections</td><td><b>Plan</b> (top view through the PM inlet), 2 mm grid, 400 × 300 cells, wind at 0/45/90/135/180° (mirror symmetry covers 225–315°). <b>Side</b> (front view through inlet, BME vent and exhaust), 2 mm grid, wind from the inlet side and from behind, with gravity.</td></tr>
<tr><td>Wind</td><td>4 m/s (main), 1 m/s and 0.3 m/s (light wind). Simulated at Re ≈ {P['re_eff']:.0f} (a few broadside cases at 900 for stability); speed enters through the fan-suction ratio and particle Stokes number.</td></tr>
<tr><td>PMS7003 fan</td><td>Suction and exhaust {P['u_sample']} m/s in an 8 mm duct, from a measured ~0.09 L/min Plantower flow (Ouimette et al. 2022, est. ±30 %). <b>Measure this on the real unit.</b></td></tr>
<tr><td>Particles</td><td>2.5 µm and 10 µm aerodynamic diameter (1 µm behaved like gas, A > 0.97). Eulerian drift-flux transport with wall deposition; cross-checked by Lagrangian tracking (section 3.3).</td></tr>
<tr><td>Metrics</td><td><b>Aspiration efficiency A</b> = concentration entering the PMS duct ÷ ambient (1.00 = perfect); RMS bias over all wind directions; BME688 chamber exchange time constant; exhaust re-ingestion fraction; share of rain drops reaching the inlet.</td></tr>
</table>

<h2>3. Inlet designs compared (plan section)</h2>
<img src="{figs['aspiration_dirs']}">
<table><tr><th rowspan=2>Design (4 m/s)</th><th colspan=3>PM2.5 (2.5 µm)</th><th colspan=3>PM10 (10 µm)</th></tr>
<tr><th>mean A</th><th>range over directions</th><th>RMS bias</th><th>mean A</th><th>range</th><th>RMS bias</th></tr>{plan_rows}</table>
<p>The louvered hood was meant to make sampling independent of wind direction. In the CFD it does the opposite for coarse dust: the 4–6 mm louver gaps
force sharp turns that throw 10 µm particles onto the slats, and the sheltered pocket behind them is slow air that coarse particles cannot follow into.
The exposed inlet varies with direction but loses far less. PM2.5 is sampled within ~12 % by the exposed inlet in every direction.</p>
<img src="{figs['plan_fields']}">
<h3>3.2 Light wind (1 m/s): sampled / ambient, PM2.5 / PM10</h3>
<table><tr><th>Design</th><th>wind 0°</th><th>wind 180°</th></tr>{u1}</table>
<p>At 1 m/s all designs except the multi-hole inlet are within ~17 %: the coarse-particle problem is a <b>windy-day</b> problem, when Stokes numbers grow.</p>
<h3>3.3 Cross-check: Eulerian vs Lagrangian particles (4 m/s)</h3>
<table><tr><th>Case</th><th>PM2.5 Euler</th><th>PM2.5 Lagr.</th><th>PM10 Euler</th><th>PM10 Lagr.</th><th>tracer samples</th></tr>{lag}</table>
<p class="small">The two methods disagree on absolute values (the Eulerian method clamps particle drift near sharp corners; the Lagrangian one uses the time-averaged flow and
has few samples inside sheltered pockets, e.g. hood at 180°). They agree on the ranking (exposed best, louvered hood worst) and on the severe 10 µm loss of the hood in cross-wind (90°).</p>

<h2>4. Hood geometry sweep (if a hood is kept)</h2>
<img src="{figs['hood_opt']}">
<table><tr><th rowspan=2>Variant (4 m/s)</th><th colspan=3>PM2.5</th><th colspan=3>PM10</th></tr>
<tr><th>mean A</th><th>range</th><th>RMS bias</th><th>mean A</th><th>range</th><th>RMS bias</th></tr>{hood_rows}</table>
<p>Removing the louvers helps most; making the hood shallower helps next. Both point the same way: <b>the less the inlet is recessed, the more representative the sample.</b></p>

<h2>5. BME688 chamber ventilation</h2>
<img src="{figs['bme']}">
<p>Single-slot chamber on the left face: <b>{bme('left')}</b>; single slot on the side face: <b>{bme('side')}</b>; <b>two slots on adjacent faces: {bme('cross')}</b>
(time constants at 1 m/s; they scale roughly as 1/wind speed). A dead-end chamber only exchanges air through eddies at its mouth; a second opening lets the
wind pressure difference drive air straight through. Fast exchange matters because the classifier uses 60 s windows and the BME688 heater profile cycles in seconds.
In the side section at 0.3 m/s the single-slot chamber needs ~1 minute (§6).</p>

<h2>6. Side section: rain, exhaust re-ingestion, inlet</h2>
<img src="{figs['side_compare']}">
<table><tr><th>Design</th><th>PM10 A at 4 m/s (front / behind)</th><th>PM2.5 A (front / behind)</th><th>Exhaust re-ingested, 0.3 m/s from behind</th><th>Rain reaching inlet, 4 m/s (0.5 / 1 / 2 mm)</th></tr>{side_rows}</table>
<img src="{figs['side_fields']}">
<p>With the exhaust in the middle of the lid blowing straight up, light wind from behind folds the plume over the box and into the PM inlet. Moving it to the rear
under a deflector cuts that by ~7×. Rain: without any shelter ~2–3 % of drops released across the box height reach the inlet; the visor stops the 1–2 mm drops entirely.</p>

<h2>7. Limitations and validation plan</h2>
<ul>
<li>2-D sections of a 3-D box: real flow goes over, under and around; side and plan cuts are run separately.</li>
<li>Reduced Reynolds number and a 2 mm grid (inlet = 4 cells). Separation at sharp corners is captured; fine wall-layer details are not.</li>
<li>PMS7003 flow assumed from literature (±30 %); inlet internal path and laser-chamber losses are not modelled. 10 µm results are method-dependent (§3.3).</li>
<li>No thermal model: heat from the STM32 / regulator could bias BME688 temperature and RH. Keep the electronics in their own compartment.</li>
</ul>
<p><b>Bench tests to confirm before freezing the design</b> (cheap, ~1 day each):</p>
<ol>
<li>Measure the PMS7003 inlet velocity (hot-wire or smoke timing) and update <code>PHYS['u_sample']</code>.</li>
<li>Pedestal fan at ~4 m/s, two PolSo units side by side (exposed vs visor vs hood) in road dust and incense smoke, rotate 0/90/180°; compare PM10 and PM2.5 with each other and a reference.</li>
<li>BME688 chamber: puff of alcohol vapour at 1 m/s, log the resistance step response for one- and two-slot chambers.</li>
<li>Spray test (garden hose mist + fan) for rain entry with the chosen visor.</li>
<li>Exhaust: smoke pellet at the exhaust in still air and light fan wind from behind; watch whether it reaches the inlet.</li>
</ol>
<p class="small">Reproduce: <code>python validate.py</code>, <code>python run.py</code> (≈ {hrs:.1f} h on 2 cores, resumable), <code>python post.py</code>, <code>python report.py</code>. All assumptions are in <code>PHYS</code> in run.py; geometries in geometry.py.</p>
</body></html>"""
    open(os.path.join(RES, "report.html"), "w").write(html)
    print("report written")


if __name__ == "__main__":
    build()
