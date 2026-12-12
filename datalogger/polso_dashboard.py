"""
PolSo Dashboard - one page that shows your recordings, what the sensors saw,
and how well a model trained on them works.

    python polso_dashboard.py          build dashboard.html and open it
    (or PolSo Studio menu 2)

Tabs: Overview | Sessions | Fingerprints | Model | Reference values
The model is trained on the SAME 25 features the STM32 computes (polso_ml.py).
"""
import datetime as dt
import json
import math
import os
import sys
import webbrowser
from collections import defaultdict

import numpy as np

import polso_ml as ml
import polso_studio as ps

HERE = ps.HERE
STD = ps.STD
TARGET_MIN, TARGET_GOOD = 3, 5
SOURCE_CLASSES = ["vehicle", "biomass", "dust", "others"]       # recordable at home
HOW = {
    "background": "Clean air: 10 min, no source, ventilated room / terrace (menu 1 -> clean)",
    "vehicle": "Idling car/bike 1-2 m behind the exhaust, open-air parking (menu 1 -> traffic)",
    "biomass": "Dry leaves / paper in a tin, outdoors, board 1.5-3 m downwind (menu 1 -> biomass)",
    "dust": "Sweeping / shaking a dusty mat, 1-2 m (menu 1 -> dust)",
    "others": "Cooking, mosquito coil, agarbatti, deo/sanitiser - mix several (menu 1 -> those)",
    "industrial": "Only near a real industrial area - not recordable at home",
}


def nan2none(o):
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    if isinstance(o, dict):
        return {k: nan2none(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [nan2none(v) for v in o]
    if isinstance(o, (np.floating,)):
        return nan2none(float(o))
    if isinstance(o, (np.integer,)):
        return int(o)
    return o


# ---------------------------------------------------------------- per-session view data
def session_view(s, pred_by_window):
    d, w, r = s.get("_d"), s.get("_w"), s.get("_r")
    meta = s["meta"]
    v = dict(id=meta["session_id"], cls=meta["cls"], deck=ml.deck_of(meta["cls"]), place=meta.get("place", ""),
             env=meta.get("env", ""), dist=meta.get("distance_m", ""), detail=meta.get("detail", ""),
             vent=meta.get("ventilation", ""), ok=s["ok"], problems=s["problems"], warnings=s["warnings"],
             info=s["info"], minutes=round(s["n"] / 60, 1), uptime=meta.get("board_uptime_min"),
             notes=[e.get("text", "") for e in meta.get("events", []) if e.get("event") == "note"])
    for k in ("pm25_before", "pm25_on", "d_pm25", "gas_resp", "mq_resp", "pm_ratio", "gas_valid", "pms_missing",
              "rh_high", "pm25_max", "baseline_vs_std"):
        if k in s:
            v[k] = s[k]
    if d is None or d["n"] == 0:
        return v
    step = 5
    idx = np.arange(0, d["n"], step)
    gas = np.full(d["n"], np.nan)
    g3 = np.isin(d["step"].astype(int), (3, 7))
    if r is not None:
        gas[g3] = r[g3]
        last = np.nan                                    # forward fill between 300 C steps
        for i in range(d["n"]):
            if np.isnan(gas[i]):
                gas[i] = last
            else:
                last = gas[i]
    v["series"] = dict(t=(idx / 60).round(2).tolist(), pm25=d["pm25_atm"][idx].tolist(),
                       pm10=d["pm10_atm"][idx].tolist(), gas=np.round(gas[idx], 3).tolist(),
                       mq=d["mq_mv"][idx].tolist(), rh=d["rh_pct"][idx].round(1).tolist())
    ph, cur, a = [], None, 0
    for i, stt in enumerate(d["state"]):
        if stt != cur:
            if cur is not None:
                ph.append([cur, a / 60, i / 60])
            cur, a = stt, i
    ph.append([cur, a / 60, d["n"] / 60])
    v["phases"] = ph
    wins = []
    for i in range(len(w["start"])):
        lab = ml.window_label(meta["cls"], w["state"][i], s.get("pm25_before"))
        p = pred_by_window.get((meta["session_id"], i))
        wins.append([round(w["start"][i] / 60, 2), round((w["start"][i] + ml.W) / 60, 2), w["state"][i],
                     lab if (w["valid"][i] and s["ok"]) else None, w["why"][i], p[0] if p else None,
                     round(p[1], 2) if p else None])
    v["windows"] = wins
    v["n_train"] = sum(1 for x in wins if x[3])
    v["bg_excluded"] = (v["deck"] != "background" and s.get("pm25_before") is not None
                        and s["pm25_before"] > ml.BG_MAX_PM25)
    return v


# ---------------------------------------------------------------- fingerprints
def fingerprints(sessions):
    """Average sensor 'signature' of each class, from training windows."""
    acc = defaultdict(list)
    for s in sessions:
        w = s.get("_w")
        if not w or not s["ok"]:
            continue
        for i in range(len(w["start"])):
            lab = ml.window_label(s["meta"]["cls"], w["state"][i], s.get("pm25_before"))
            if lab and w["valid"][i]:
                acc[lab].append(w["X"][i])
    out = {}
    for c, xs in acc.items():
        X = np.array(xs)
        size = (10 ** X[:, 0:6]).mean(0)
        gas = (X[:, 13:19] + X[:, 12:13])                     # ln R change vs clean baseline per heater group
        out[c] = dict(n=len(xs), size=(100 * size / size.sum()).round(1).tolist(),
                      gas=gas.mean(0).round(3).tolist(), gas_sd=gas.std(0).round(3).tolist(),
                      ratio=float(np.median(X[:, 7])), count=float(np.median(10 ** X[:, 6] - 1)),
                      rise=float(np.median(X[:, 11])))
    return out


# ---------------------------------------------------------------- readiness
def readiness(sessions, ev):
    good = [s for s in sessions if s["ok"]]
    n_by = defaultdict(int); days = defaultdict(set); places = defaultdict(set)
    for s in good:
        c = ml.deck_of(s["meta"]["cls"])
        n_by[c] += 1; days[c].add(s["meta"]["session_id"][:8]); places[c].add(s["meta"].get("place", ""))
    classes = ["background"] + SOURCE_CLASSES
    data = np.mean([min(n_by[c] / TARGET_GOOD, 1) for c in classes])
    qual = len(good) / len(sessions) if sessions else 0
    var = np.mean([0.5 * min(len(days[c]) / 2, 1) + 0.5 * min(len(places[c]) / 2, 1) for c in SOURCE_CLASSES])
    src = [s for s in good if ml.deck_of(s["meta"]["cls"]) != "background"]
    seen = np.mean([bool(s.get("pm_rise") or s.get("gas_rise") or s.get("mq_rise")) for s in src]) if src else 0
    model, model_note = 0.0, "needs 2+ good sessions of at least 2 source classes"
    if ev and ev.get("loso"):
        f1 = ev["loso"]["macro_f1"] if not math.isnan(ev["loso"]["macro_f1"]) else 0
        cover = len([c for c in ev["testable"] if c != "background"]) / len(SOURCE_CLASSES)
        model = f1 * cover
        model_note = f"honest macro-F1 {f1:.0%} x {cover:.0%} of source classes testable"
    parts = [("Recordings per class (target 5 good sessions each)", data, 35,
              ", ".join(f"{ml.DECK_NAME[c]} {n_by[c]}" for c in classes)),
             ("Sessions that passed the quality check", qual, 10, f"{len(good)} of {len(sessions)}"),
             ("Variety: 2+ days and 2+ places per source class", var, 10, ""),
             ("Source clearly seen by the sensors", seen, 10, f"{sum(1 for s in src if s.get('pm_rise') or s.get('gas_rise') or s.get('mq_rise'))} of {len(src)} source sessions"),
             ("Model accuracy on sessions it never saw", model, 35, model_note)]
    score = sum(v * w for _, v, w, _ in parts)
    why = []
    for c in classes:
        if n_by[c] < TARGET_MIN:
            why.append(f"{ml.DECK_NAME[c]}: {n_by[c]} good session(s), need at least {TARGET_MIN}. {HOW[c]}")
    bad = [s for s in sessions if not s["ok"]]
    if bad:
        why.append(f"{len(bad)} session(s) failed the check (mostly stopped early) - they are not used for training.")
    if not (ev and ev.get("loso")):
        why.append("The honest model test can't run yet: it needs 2+ good sessions of a class so one can be "
                   "held out. Until then the Model tab shows only the optimistic quick test.")
    for c in SOURCE_CLASSES:
        if n_by[c] >= 1 and (len(days[c]) < 2 or len(places[c]) < 2):
            why.append(f"{ml.DECK_NAME[c]}: record on another day / another place too.")
    if ev and ev.get("loso"):
        for c, pc in ev["loso"]["per"].items():
            f = pc.get("f1")
            if f is not None and not math.isnan(f) and f < 0.7:
                why.append(f"{ml.DECK_NAME[c]}: only {f:.0%} F1 on sessions the model never saw - see Model tab "
                           "for what it is confused with; more varied sessions of it will help.")
    model_ok = bool(ev and ev.get("loso") and ev["loso"]["macro_f1"] >= 0.8)
    grade = ("READY FOR THE STM32" if score >= 75 and model_ok else
             "DATA READY - MODEL NOT YET ACCURATE ENOUGH" if score >= 75 else
             "GETTING THERE" if score >= 45 else "EARLY STAGE")
    return dict(score=score, grade=grade, parts=[dict(name=a, v=b, w=c, note=d) for a, b, c, d in parts],
                why=why, n_by={c: n_by[c] for c in classes}, days={c: len(days[c]) for c in classes},
                places={c: len(places[c]) for c in classes})


def ship_checklist(r, ev):
    n = r["n_by"]
    items = [("At least 3 good sessions of every source class + clean",
              all(n[c] >= TARGET_MIN for c in ["background"] + SOURCE_CLASSES)),
             ("Each source class recorded on 2+ days and in 2+ places",
              all(r["days"][c] >= 2 and r["places"][c] >= 2 for c in SOURCE_CLASSES)),
             ("Honest test (unseen sessions) covers every source class",
              bool(ev and ev.get("loso") and all(c in ev["testable"] for c in SOURCE_CLASSES))),
             ("Honest macro-F1 at least 80 %",
              bool(ev and ev.get("loso") and ev["loso"]["macro_f1"] >= 0.8))]
    return [dict(text=a, ok=b) for a, b in items]


# ---------------------------------------------------------------- build
def build(open_it=True):
    sessions = ps.all_sessions()
    if not sessions:
        print("\n  No sessions yet - record one first."); return None
    print("  computing the STM32 features for every session ...")
    rows = ml.build_dataset(sessions)
    print("  training and testing the model ...")
    ev = ml.evaluate(rows, sessions)
    pred_by = {}
    if ev:
        for k, (sid, i) in enumerate(ev["_idx"]):
            p = ev["loso_all"]["pred"][k]
            if p and p not in ("?", "n/a"):
                pred_by[(sid, i)] = (p, ev["loso_all"]["conf"][k])
        if ev.get("final") is not None:
            json.dump(nan2none(dict(ev["final"].to_json(), trained=dt.datetime.now().isoformat(timespec="seconds"),
                                    sessions=[s["meta"]["session_id"] for s in sessions if s["ok"]])),
                      open(os.path.join(HERE, "polso_model.json"), "w"), indent=1)
    R = readiness(sessions, ev)
    model = None
    if ev:
        model = {k: ev[k] for k in ("classes", "n_windows", "windows_per_class", "sessions_per_class", "testable",
                                    "untestable", "loso", "quick", "importance", "map") if k in ev}
        model["twin"] = ev.get("twin")
        model["features"] = ml.FEATURE_NAMES
    refs = []
    P7, B, A = STD["pms7003"], STD["bme688"], STD["air_quality_24h"]
    refs += [("PMS7003 range", f"0-{P7['effective_max_ugm3']} ug/m3 accurate, max {P7['maximum_ugm3']}", P7["_source"]),
             ("PMS7003 smallest real change", f"+/-{P7['consistency_abs_ugm3']} ug/m3 or 10 %", P7["_source"]),
             ("BME688 smallest real response", f"|ln R/R0| >= {B['min_response_ln']}", B["_source"]),
             ("Humidity flag", f"RH > {STD['session_quality']['rh_high']} %", STD["session_quality"]["_rh_source"]),
             ("Clean air (24 h)", f"WHO PM2.5 {A['who_2021_pm25']}, India NAAQS PM2.5 {A['india_naaqs_pm25']} ug/m3", A["_source"])]
    for k, v in STD["signatures"].items():
        if not k.startswith("_") and v.get("pm_ratio"):
            refs.append((f"{k}: PM2.5/PM10 while ON", f"{v['pm_ratio'][0]}-{v['pm_ratio'][1]}", v["_source"]))
    data = dict(generated=dt.datetime.now().strftime("%d %b %Y %H:%M"), readiness=R, checklist=ship_checklist(R, ev),
                sessions=[session_view(s, pred_by) for s in sessions], fingerprints=fingerprints(sessions),
                model=model, refs=refs, deck=ml.DECK, deck_name=ml.DECK_NAME, how=HOW,
                protocol=STD["protocol_minutes"],
                sig={k: v.get("pm_ratio") for k, v in STD["signatures"].items() if not k.startswith("_")})
    html = TEMPLATE.replace("/*DATA*/", json.dumps(nan2none(data), separators=(",", ":")))
    path = os.path.join(HERE, "dashboard.html")
    open(path, "w", encoding="utf-8").write(html)
    print(f"\n  Readiness {R['score']:.0f}/100 ({R['grade']}).  Dashboard: {path}")
    if open_it:
        webbrowser.open("file:///" + path.replace("\\", "/"))
    return path


TEMPLATE = r"""<!doctype html><html><head><meta charset="utf-8"><title>PolSo Dashboard</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#f6f7f9;--card:#fff;--ink:#1b2430;--mute:#64707d;--line:#e3e7ec;--acc:#2563eb;
--good:#15803d;--warn:#b45309;--bad:#b91c1c;
--c-background:#64748b;--c-vehicle:#7c3aed;--c-biomass:#dc2626;--c-dust:#ca8a04;--c-industrial:#0f766e;--c-others:#2563eb}
*{box-sizing:border-box}body{margin:0;font-family:"Segoe UI",system-ui,Arial;background:var(--bg);color:var(--ink);font-size:14px}
header{background:#111827;color:#fff;padding:14px 24px;display:flex;align-items:baseline;gap:16px;flex-wrap:wrap}
header h1{font-size:19px;margin:0;font-weight:600}header .s{color:#9ca3af;font-size:12px}
nav{display:flex;gap:2px;background:#111827;padding:0 16px;flex-wrap:wrap}
nav button{background:none;border:0;color:#cbd5e1;padding:10px 14px;font-size:14px;cursor:pointer;border-bottom:3px solid transparent}
nav button.on{color:#fff;border-color:#60a5fa}
main{max-width:1180px;margin:0 auto;padding:20px}
.grid{display:grid;gap:14px}.g2{grid-template-columns:repeat(auto-fit,minmax(480px,1fr))}.full{grid-column:1/-1}.g3{grid-template-columns:repeat(auto-fit,minmax(250px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px}
.card h2{font-size:15px;margin:0 0 10px}.card h3{font-size:13px;margin:12px 0 6px;color:var(--mute);font-weight:600}
.big{font-size:46px;font-weight:700;line-height:1}.mute{color:var(--mute)}.small{font-size:12px}
.good{color:var(--good)}.warn{color:var(--warn)}.bad{color:var(--bad)}
.bar{background:#eef1f5;border-radius:6px;height:9px;overflow:hidden}.bar>i{display:block;height:100%;background:var(--acc)}
table{border-collapse:collapse;width:100%;font-size:13px}td,th{padding:6px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{color:var(--mute);font-weight:600;font-size:12px}
.pill{display:inline-block;padding:1px 8px;border-radius:10px;font-size:11px;font-weight:600;color:#fff}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:middle}
.cls-card{border-left:5px solid}.cls-card .n{font-size:28px;font-weight:700}
ul.clean{padding-left:18px;margin:6px 0}ul.clean li{margin:4px 0}
.sess{display:grid;grid-template-columns:300px 1fr;gap:14px}@media(max-width:850px){.sess{grid-template-columns:1fr}}
.slist{max-height:78vh;overflow:auto}.slist div{padding:8px 10px;border-radius:8px;cursor:pointer;margin-bottom:4px;border:1px solid transparent}
.slist div:hover{background:#eef2ff}.slist div.on{background:#e0e7ff;border-color:#c7d2fe}
svg text{font-family:"Segoe UI",Arial;font-size:11px;fill:#475569}
.tip{position:fixed;pointer-events:none;background:#111827;color:#fff;padding:6px 8px;border-radius:6px;font-size:12px;display:none;z-index:9}
.cm td{text-align:center;min-width:46px}.cm th{text-align:center}
.expl{background:#f1f5f9;border-radius:8px;padding:10px 12px;font-size:13px;color:#334155;margin:8px 0}
.chk li{list-style:none;margin:6px 0}.chk{padding-left:4px}
</style></head><body>
<header><h1>PolSo Dashboard</h1><span class="s" id="gen"></span></header>
<nav id="nav"></nav><main id="main"></main><div class="tip" id="tip"></div>
<script>
const D=/*DATA*/;
const $=s=>document.querySelector(s),fmt=(x,d=0)=>x==null?'-':(+x).toFixed(d),pct=x=>x==null?'-':Math.round(100*x)+'%';
const col=c=>getComputedStyle(document.documentElement).getPropertyValue('--c-'+c).trim()||'#888';
const nm=c=>D.deck_name[c]||c;const esc=s=>String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;');
const tip=$('#tip');function showTip(e,h){tip.innerHTML=h;tip.style.display='block';tip.style.left=(e.clientX+12)+'px';tip.style.top=(e.clientY+12)+'px'}
function hideTip(){tip.style.display='none'}
$('#gen').textContent='Built '+D.generated+' from '+D.sessions.length+' session(s)';
const TABS=[['Overview',overview],['Sessions',sessions],['Fingerprints',fprints],['Model',model],['Reference values',refs]];
let cur=0;function nav(){ $('#nav').innerHTML=TABS.map((t,i)=>`<button class="${i==cur?'on':''}" onclick="go(${i})">${t[0]}</button>`).join('')}
function go(i){cur=i;nav();$('#main').innerHTML='';TABS[i][1]($('#main'));window.scrollTo(0,0)}

/* ---------- tiny SVG chart helpers ---------- */
function svg(w,h,inner){return `<svg viewBox="0 0 ${w} ${h}" width="100%" style="max-width:${w}px">${inner}</svg>`}
function scale(a,b,c,d){return x=>c+(x-a)*(d-c)/((b-a)||1)}
function line(el,o){ // o: {t,series:[{y,color,name}],h,phases,ylabel,log}
 const W=820,H=o.h||170,L=48,R=10,T=10,B=26;const t=o.t;let ys=o.series.flatMap(s=>s.y).filter(v=>v!=null&&isFinite(v));
 if(!ys.length){el.innerHTML='<div class="mute small">no data</div>';return}
 let lo=Math.min(...ys),hi=Math.max(...ys);if(o.zero)lo=Math.min(lo,0);if(hi==lo){hi+=1;lo-=1}const pad=(hi-lo)*.08;lo-=o.zero&&lo>=0?0:pad;hi+=pad;
 const X=scale(t[0],t[t.length-1],L,W-R),Y=scale(lo,hi,H-B,T);let g='';
 (o.phases||[]).forEach(p=>{const c={before:'#f1f5f9',on:'#fee2e2',after:'#fef9c3'}[p[0]]||'#fff';g+=`<rect x="${X(p[1])}" y="${T}" width="${Math.max(0,X(p[2])-X(p[1]))}" height="${H-B-T}" fill="${c}"/>`;
  if(p[0]!='before'||o.phases.length>1)g+=`<text x="${X(p[1])+4}" y="${T+11}" style="font-size:10px">${p[0]=='on'?'SOURCE ON':p[0].toUpperCase()}</text>`});
 for(let k=0;k<=4;k++){const v=lo+(hi-lo)*k/4;g+=`<line x1="${L}" x2="${W-R}" y1="${Y(v)}" y2="${Y(v)}" stroke="#e5e7eb"/><text x="${L-6}" y="${Y(v)+4}" text-anchor="end">${Math.abs(hi-lo)<5?v.toFixed(2):Math.round(v)}</text>`}
 const tm=t[t.length-1];const st=tm>30?5:tm>12?2:1;for(let m=0;m<=tm;m+=st)g+=`<text x="${X(m)}" y="${H-8}" text-anchor="middle">${m}</text>`;
 g+=`<text x="${W-R}" y="${H-8}" text-anchor="end">min</text>`;
 if(o.ylabel)g+=`<text x="4" y="${T+4}" style="font-size:10px">${o.ylabel}</text>`;
 o.series.forEach(s=>{let d='',pen=false;s.y.forEach((v,i)=>{if(v==null||!isFinite(v)){pen=false;return}d+=(pen?'L':'M')+X(t[i]).toFixed(1)+','+Y(v).toFixed(1);pen=true});
  g+=`<path d="${d}" fill="none" stroke="${s.color}" stroke-width="1.6"/>`});
 (o.hl||[]).forEach(v=>{if(v>lo&&v<hi)g+=`<line x1="${L}" x2="${W-R}" y1="${Y(v)}" y2="${Y(v)}" stroke="#94a3b8" stroke-dasharray="4 3"/>`});
 el.innerHTML=svg(W,H,g);const sv=el.querySelector('svg');
 sv.onmousemove=e=>{const r=sv.getBoundingClientRect(),x=(e.clientX-r.left)*W/r.width;let i=0,b=1e9;t.forEach((v,k)=>{const dd=Math.abs(X(v)-x);if(dd<b){b=dd;i=k}});
  showTip(e,`${fmt(t[i],1)} min<br>`+o.series.map(s=>`<span class="dot" style="background:${s.color}"></span>${s.name}: ${s.y[i]==null?'-':(+s.y[i]).toFixed(Math.abs(s.y[i])<5?2:0)}`).join('<br>'))};sv.onmouseleave=hideTip}
function legend(items){return '<div class="small" style="margin:4px 0 0">'+items.map(i=>`<span style="margin-right:14px"><span class="dot" style="background:${i[1]}"></span>${i[0]}</span>`).join('')+'</div>'}
function bars(el,o){ // o:{labels,values,colors,max,fmt,h}
 const W=o.w||820,n=o.labels.length,bh=22,H=n*bh+10,L=o.left||220;const mx=o.max||Math.max(...o.values.map(Math.abs),1e-9);let g='';
 o.labels.forEach((lb,i)=>{const v=o.values[i]||0,w=(W-L-60)*Math.abs(v)/mx;g+=`<text x="${L-8}" y="${i*bh+16}" text-anchor="end">${esc(lb)}</text><rect x="${L}" y="${i*bh+5}" width="${Math.max(w,0)}" height="${bh-8}" rx="3" fill="${(o.colors&&o.colors[i])||'#2563eb'}"/><text x="${L+w+6}" y="${i*bh+16}">${o.fmt?o.fmt(v):v}</text>`});
 el.innerHTML=svg(W,H,g)}
function conf(m,rows,cols){let h='<table class="cm"><tr><th>true \\ predicted</th>'+cols.map(c=>`<th>${esc(nm(c))}</th>`).join('')+'</tr>';
 m.forEach((r,i)=>{const s=r.reduce((a,b)=>a+b,0)||1;h+=`<tr><th style="text-align:left">${esc(nm(rows[i]))}</th>`+r.map((v,j)=>{const a=v/s;const good=rows[i]==cols[j];
  return `<td style="background:${good?`rgba(21,128,61,${a*.75})`:`rgba(185,28,28,${a*.7})`};color:${a>.5?'#fff':'#111'}">${v}</td>`}).join('')+'</tr>'});return h+'</table>'}

/* ---------- Overview ---------- */
function overview(m){const R=D.readiness;
 const cls=['background','vehicle','biomass','dust','others','industrial'];
 m.innerHTML=`<div class="grid g2">
 <div class="card"><h2>Dataset readiness</h2><div style="display:flex;gap:18px;align-items:center"><div class="big">${fmt(R.score)}<span style="font-size:20px" class="mute">/100</span></div>
 <div><b class="${R.grade.startsWith('READY')?'good':R.score>=45?'warn':'bad'}">${R.grade}</b><div class="mute small">How close your recordings are to a model you can put on the STM32.</div></div></div>
 <table style="margin-top:10px"><tr><th>Part</th><th style="width:35%">Progress</th><th>Points</th></tr>${R.parts.map(p=>`<tr><td>${esc(p.name)}<div class="mute small">${esc(p.note)}</div></td><td><div class="bar"><i style="width:${100*p.v}%"></i></div></td><td>${fmt(p.v*p.w)} / ${p.w}</td></tr>`).join('')}</table></div>
 <div class="card"><h2>Why the score is not higher</h2><ul class="clean">${R.why.map(w=>`<li>${esc(w)}</li>`).join('')||'<li class="good">Nothing blocking - keep adding variety.</li>'}</ul>
 <h3>Ready to put the trained model on the STM32?</h3><ul class="chk">${D.checklist.map(c=>`<li>${c.ok?'<b class="good">&#10003;</b>':'<b class="bad">&#10007;</b>'} ${esc(c.text)}</li>`).join('')}</ul></div></div>
 <h2 style="margin:22px 0 10px;font-size:15px">Your five PolSo classes (+ clean air)</h2><div class="grid g3">${cls.map(c=>{const n=R.n_by[c]??0;const win=D.model&&D.model.windows_per_class?D.model.windows_per_class[c]||0:0;
  const lvl=c=='industrial'?['not recordable at home','mute']:n>=5?['good','good']:n>=3?['minimum reached','warn']:['too few','bad'];
  return `<div class="card cls-card" style="border-left-color:${col(c)}"><div style="display:flex;justify-content:space-between"><b>${esc(nm(c))}</b><span class="${lvl[1]} small"><b>${lvl[0]}</b></span></div>
  <div class="n">${c=='industrial'?'-':n}<span class="mute" style="font-size:13px;font-weight:400"> good sessions${c=='industrial'?'':' / target 5'}</span></div>
  <div class="bar" style="margin:6px 0"><i style="width:${c=='industrial'?0:Math.min(100,20*n)}%;background:${col(c)}"></i></div>
  <div class="small mute">${win} one-minute training samples${R.days[c]!=null&&c!='industrial'?` &middot; ${R.days[c]} day(s), ${R.places[c]} place(s)`:''}</div>
  <div class="small" style="margin-top:6px">${esc(D.how[c])}</div></div>`}).join('')}</div>
 <div class="expl" style="margin-top:16px"><b>How a session becomes training data:</b> every 30 s the STM32 looks at the last 60 s of sensor data and computes 25 numbers (particle sizes, PM ratios, gas response at each heater temperature, humidity...). This dashboard computes the <i>same 25 numbers</i> from your recordings. "Before" windows teach the model what clean air looks like; "source on" windows (after the first minute) teach it the source. Current recording times: before ${D.protocol.before} min, source ${D.protocol.on} min, after ${D.protocol.after} min, clean ${D.protocol.clean_total} min.</div>`}

/* ---------- Sessions ---------- */
let selS=0;
function sessions(m){m.innerHTML=`<div class="sess"><div class="card slist" id="sl"></div><div id="sd"></div></div>`;
 $('#sl').innerHTML='<h2>All sessions</h2>'+D.sessions.map((s,i)=>`<div class="${i==selS?'on':''}" onclick="selS=${i};sessions($('#main'))"><span class="dot" style="background:${col(s.deck)}"></span><b>${esc(s.cls)}</b> <span class="pill" style="background:${s.ok?'var(--good)':'var(--bad)'}">${s.ok?'GOOD':'REDO'}</span><div class="small mute">${esc(s.id.slice(0,8))} ${esc(s.id.slice(9,13))} &middot; ${esc(s.place)} &middot; ${s.minutes} min${s.ok?` &middot; ${s.n_train||0} samples`:''}</div></div>`).join('');
 const s=D.sessions[selS],d=$('#sd');
 const eff=s.d_pm25!=null?`<table><tr><th>PM2.5 before &rarr; source on</th><td>${fmt(s.pm25_before)} &rarr; ${fmt(s.pm25_on)} ug/m3 (rise ${fmt(s.d_pm25)})</td></tr>
  <tr><th>BME688 gas response |ln R/R0|</th><td>${fmt(s.gas_resp,2)} <span class="mute small">(real if &ge; 0.09)</span></td></tr><tr><th>MQ change</th><td>${s.mq_resp==null?'-':Math.round(100*s.mq_resp)+'%'} <span class="mute small">(real if &ge; 5 %)</span></td></tr>
  <tr><th>PM2.5/PM10 of added particles</th><td>${fmt(s.pm_ratio,2)} <span class="mute small">expected ${D.sig[s.cls.split(':')[0]]?D.sig[s.cls.split(':')[0]].join('-'):'-'}</span></td></tr></table>`:`<div class="mute small">Clean-air session: before-air PM2.5 ${fmt(s.pm25_before)} ug/m3 (${esc(s.baseline_vs_std||'')})</div>`;
 const wl=(s.windows||[]);const used=wl.filter(w=>w[3]);const pr=used.filter(w=>w[5]);const right=pr.filter(w=>w[5]==w[3]).length;
 d.innerHTML=`<div class="card"><h2>${esc(s.id)} <span class="pill" style="background:${s.ok?'var(--good)':'var(--bad)'}">${s.ok?'GOOD':'REDO'}</span></h2>
 <div class="small mute">${esc(s.cls)} &rarr; trains class <b style="color:${col(s.deck)}">${esc(nm(s.deck))}</b> &middot; ${esc(s.env)} &middot; ${esc(s.place)} &middot; distance ${esc(s.dist)} m ${s.detail?'&middot; '+esc(s.detail):''} ${s.vent?'&middot; '+esc(s.vent):''} &middot; board on ${fmt(s.uptime)} min</div>
 ${s.problems.map(p=>`<div class="bad small">&#10007; ${esc(p)}</div>`).join('')}${s.warnings.map(p=>`<div class="warn small">! ${esc(p)}</div>`).join('')}${s.info.map(p=>`<div class="good small">+ ${esc(p)}</div>`).join('')}
 ${s.notes.length?`<div class="small">Notes: ${s.notes.map(esc).join(' | ')}</div>`:''}
 ${s.bg_excluded?`<div class="expl">The "before" air here was very polluted (PM2.5 ${fmt(s.pm25_before)}), so those minutes are <b>not</b> taught as clean air. The source minutes are still used.</div>`:''}
 ${s.ok?'':`<div class="expl">This session is <b>not used for training</b> because it failed the check. ${s.problems.some(p=>p.includes("'on' part 0"))?'It was stopped before the source phase, so it has no source data.':''}</div>`}
 <h3>Particles (ug/m3)</h3><div id="c1"></div>${legend([['PM2.5','#dc2626'],['PM10','#f59e0b']])}
 <h3>BME688 gas at 300 C, change vs clean baseline (ln R; below 0 = gas present)</h3><div id="c2"></div>
 <h3>MQ sensor (mV) and humidity (%)</h3><div id="c3"></div>${legend([['MQ mV','#7c3aed']])}<div id="c4"></div>${legend([['RH %','#0891b2']])}
 <h3>What the model said for each one-minute window</h3><div id="c5"></div>
 <div class="small mute">Top row: the label this window trains (grey = not used: transition, after-phase, polluted before-air or invalid). Bottom row: the honest prediction from a model that never saw this session.${pr.length?` Correct on ${right} of ${pr.length} testable windows.`:''}${s.ok&&s.deck!='background'&&used.some(w=>w[3]==s.deck&&!w[5])?` <b>${esc(nm(s.deck))} minutes can't be tested yet</b> - this is its only good session, so a model that never saw it has never seen ${esc(nm(s.deck))} at all.`:''}</div>
 <h3>Source effect</h3>${eff}</div>`;
 if(!s.series){$('#c1').innerHTML='<div class="mute">no data</div>';return}
 const S=s.series;line($('#c1'),{t:S.t,series:[{y:S.pm25,color:'#dc2626',name:'PM2.5'},{y:S.pm10,color:'#f59e0b',name:'PM10'}],phases:s.phases,zero:true,hl:[60]});
 line($('#c2'),{t:S.t,series:[{y:S.gas,color:'#0f766e',name:'ln R/R0 300C'}],phases:s.phases,hl:[-0.09,0.09],h:140});
 line($('#c3'),{t:S.t,series:[{y:S.mq,color:'#7c3aed',name:'MQ mV'}],phases:s.phases,h:120});
 line($('#c4'),{t:S.t,series:[{y:S.rh,color:'#0891b2',name:'RH %'}],phases:s.phases,h:110,hl:[80]});
 const W=820,L=48,R=10,tm=S.t[S.t.length-1]||1,X=scale(0,tm,L,W-R);let g='';
 wl.forEach(w=>{const x=X(w[0]+0.25),wd=Math.max(2,X(w[0]+0.75)-X(w[0]+0.25));g+=`<rect x="${x}" y="4" width="${wd}" height="16" fill="${w[3]?col(w[3]):'#e5e7eb'}"><title>${w[0]}-${w[1]} min: ${w[3]?'trains '+nm(w[3]):'not used'+(w[4]?' ('+w[4]+')':'')}</title></rect>`;
  if(w[5])g+=`<rect x="${x}" y="24" width="${wd}" height="16" fill="${col(w[5])}" opacity="${0.35+0.65*(w[6]||0)}"><title>predicted ${nm(w[5])} (${pct(w[6])})</title></rect>`});
 g+=`<text x="${L-6}" y="16" text-anchor="end">label</text><text x="${L-6}" y="36" text-anchor="end">model</text>`;$('#c5').innerHTML=svg(W,46,g)}

/* ---------- Fingerprints ---------- */
function fprints(m){const F=D.fingerprints,cs=D.deck.filter(c=>F[c]);
 if(!cs.length){m.innerHTML='<div class="card">No good sessions yet.</div>';return}
 m.innerHTML=`<div class="expl">A fingerprint is the average sensor pattern of a class, from all its training samples. If two classes have very similar fingerprints, the model will mix them up - record more variety for those.</div>
 <div class="grid g2"><div class="card full"><h2>Gas response at each heater temperature</h2><div id="f1"></div>${legend(cs.map(c=>[nm(c)+' ('+F[c].n+')',col(c)]))}
 <div class="small mute">ln R/R0 vs clean-air baseline. Below 0 = sensor resistance dropped = reducing gases (smoke, exhaust, VOCs). The <i>shape</i> across temperatures is what separates sources.</div></div>
 <div class="card full"><h2>Particle sizes (share of counted particles)</h2><div id="f2"></div><div class="small mute">Smoke and exhaust are mostly the smallest bins; dust pushes particles into the bigger bins.</div></div>
 <div class="card"><h2>PM2.5 / PM10 (median per class)</h2><div id="f3"></div><div class="small mute">Published: dust 0-0.55, biomass 0.7-1.0, traffic 0.5-1.0 (Reference values tab). This is total air, not only the added particles.</div></div>
 <div class="card"><h2>All samples on one map</h2><div id="f4"></div>${legend(cs.map(c=>[nm(c),col(c)]))}<div class="small mute">Every dot is one minute of data, squeezed from 25 numbers to 2 (PCA). Separate clouds = easy to tell apart; overlapping clouds = confusable.</div></div></div>`;
 const W=820,H=260,L=48,R=10,T=10,B=26,xs=[150,200,250,300,350,400];let all=cs.flatMap(c=>F[c].gas);let lo=Math.min(0,...all)-.05,hi=Math.max(0,...all)+.05;
 const X=scale(150,400,L+10,W-R-10),Y=scale(lo,hi,H-B,T);let g='';for(let k=0;k<=4;k++){const v=lo+(hi-lo)*k/4;g+=`<line x1="${L}" x2="${W-R}" y1="${Y(v)}" y2="${Y(v)}" stroke="#e5e7eb"/><text x="${L-6}" y="${Y(v)+4}" text-anchor="end">${v.toFixed(2)}</text>`}
 g+=`<line x1="${L}" x2="${W-R}" y1="${Y(0)}" y2="${Y(0)}" stroke="#94a3b8"/>`;xs.forEach(x=>g+=`<text x="${X(x)}" y="${H-8}" text-anchor="middle">${x} C</text>`);
 cs.forEach(c=>{g+=`<path d="${F[c].gas.map((v,i)=>(i?'L':'M')+X(xs[i])+','+Y(v)).join('')}" fill="none" stroke="${col(c)}" stroke-width="2.2"/>`+F[c].gas.map((v,i)=>`<circle cx="${X(xs[i])}" cy="${Y(v)}" r="3.5" fill="${col(c)}"><title>${nm(c)} ${xs[i]} C: ${v}</title></circle>`).join('')});
 $('#f1').innerHTML=svg(W,H,g);
 const bins=['0.3-0.5','0.5-1','1-2.5','2.5-5','5-10','>10 um'];let h='<table><tr><th>class</th>'+bins.map(b=>`<th>${b}</th>`).join('')+'</tr>';
 cs.forEach(c=>{h+=`<tr><td><span class="dot" style="background:${col(c)}"></span>${esc(nm(c))}</td>`+F[c].size.map(v=>`<td><div class="bar" style="width:60px;display:inline-block;vertical-align:middle"><i style="width:${Math.min(100,v)}%;background:${col(c)}"></i></div> ${v.toFixed(v<1?2:0)}%</td>`).join('')+'</tr>'});$('#f2').innerHTML=h+'</table>';
 bars($('#f3'),{labels:cs.map(nm),values:cs.map(c=>F[c].ratio),colors:cs.map(col),max:1,fmt:v=>v.toFixed(2),left:150,w:480});
 const M=D.model&&D.model.map;if(!M){$('#f4').innerHTML='<div class="mute">-</div>';return}
 const W2=520,H2=360,X2=scale(Math.min(...M.x),Math.max(...M.x),20,W2-20),Y2=scale(Math.min(...M.y),Math.max(...M.y),H2-20,20);let p='';
 M.x.forEach((x,i)=>p+=`<circle cx="${X2(x)}" cy="${Y2(M.y[i])}" r="4" fill="${col(M.label[i])}" opacity=".7"><title>${nm(M.label[i])} - ${M.sid[i]}</title></circle>`);$('#f4').innerHTML=svg(W2,H2,p)}

/* ---------- Model ---------- */
function mtable(r,cls){return `<table><tr><th>class</th><th>samples tested</th><th>recall<br><span class="small">found when present</span></th><th>precision<br><span class="small">right when it says so</span></th><th>F1</th></tr>`+
 cls.map(c=>{const p=r.per[c]||{};return `<tr><td><span class="dot" style="background:${col(c)}"></span>${esc(nm(c))}</td><td>${p.n??0}</td><td>${pct(p.recall)}</td><td>${pct(p.precision)}</td><td><b>${pct(p.f1)}</b></td></tr>`}).join('')+'</table>'}
function model(m){const M=D.model;if(!M){m.innerHTML='<div class="card">No training data yet - record good sessions first.</div>';return}
 const L=M.loso,Q=M.quick,Tw=M.twin;
 m.innerHTML=`<div class="grid g2">
 <div class="card"><h2>Honest test: sessions the model never saw</h2>
 ${L?`<div class="big">${pct(L.macro_f1)}</div><div class="mute small">macro-F1 over ${L.n} samples (${M.testable.map(nm).join(', ')}) &middot; accuracy ${pct(L.acc)}</div>${mtable(L,M.testable)}<h3>Confusion</h3>${conf(L.conf,M.testable,M.testable)}`:
  `<div class="expl">Not possible yet. To test a class honestly, one of its sessions is hidden from training and used as the exam, so every class needs <b>at least 2 good sessions</b>.<br><br>Testable now: <b>${M.testable.map(nm).join(', ')||'none'}</b><br>Waiting for a 2nd session: <b>${M.untestable.map(nm).join(', ')||'-'}</b></div>`}
 <div class="small mute" style="margin-top:8px">This is the number to put in the deck. Each session is predicted by a model trained only on the other sessions, so it measures how PolSo will do in a new place / on a new day.</div></div>
 <div class="card"><h2>Quick test (optimistic)</h2>${Q?`<div class="big" style="font-size:34px">${pct(Q.macro_f1)}</div><div class="mute small">macro-F1 &middot; trained on the first 60 % of every phase, tested on the last 40 %</div>${mtable(Q,M.classes)}`:'<div class="mute">not enough data</div>'}
 <div class="expl">Works with only one session per class, but the test minutes come from the <i>same</i> session as the training minutes (same air, same day), so it <b>overestimates</b> real accuracy. Use it to see if the classes are separable at all - not as the final number.</div></div>
 <div class="card"><h2>Training data</h2><table><tr><th>class</th><th>good sessions</th><th>one-minute samples</th></tr>${M.classes.map(c=>`<tr><td><span class="dot" style="background:${col(c)}"></span>${esc(nm(c))}</td><td>${M.sessions_per_class[c]}</td><td>${M.windows_per_class[c]}</td></tr>`).join('')}</table>
 <div class="small mute" style="margin-top:6px">Model: 25 inputs &rarr; 16 hidden &rarr; ${M.classes.length} outputs, trained with numpy, class-balanced. Saved to <code>polso_model.json</code> after every build. Clean background samples come from clean sessions and from the "before" part of every source session.</div></div>
 <div class="card"><h2>Which signals the model relies on</h2><div id="imp"></div><div class="small mute">Drop in accuracy when that input is scrambled. Long bar = important.</div></div>
 ${Tw?`<div class="card" style="grid-column:1/-1"><h2>The model currently on the STM32 (trained on simulation) vs your real data</h2>
 <div style="display:flex;gap:24px;align-items:center;flex-wrap:wrap"><div><div class="big" style="font-size:34px" class="${Tw.acc<.5?'bad':'good'}">${pct(Tw.acc)}</div><div class="mute small">correct on real samples</div></div>
 <div class="expl" style="flex:1;min-width:280px">This runs the exact int8 network from <code>model_params.h</code> (bit-exact Python copy) on your recordings. A low number means the simulated training data does not match the real sensors - which is exactly why the model must be retrained on these recordings before the finals. The numbers in the current deck come from simulation.</div></div>
 ${conf(Tw.conf,M.classes,Tw.cols)}</div>`:''}</div>`;
 if(M.importance){const o=M.importance.map((v,i)=>[M.features[i],v]).sort((a,b)=>b[1]-a[1]).slice(0,12);bars($('#imp'),{labels:o.map(x=>x[0]),values:o.map(x=>Math.max(0,x[1])),fmt:v=>(100*v).toFixed(1)+'%',left:180,w:480})}}

/* ---------- References ---------- */
function refs(m){m.innerHTML=`<div class="card"><h2>Reference values used by the checks</h2><table><tr><th>Check</th><th>Value</th><th>Source</th></tr>${D.refs.map(r=>`<tr><td>${esc(r[0])}</td><td>${esc(r[1])}</td><td class="small mute">${esc(r[2])}</td></tr>`).join('')}</table>
 <p class="small mute">Signature ranges are broad literature expectations for checking labels and setups, not exact constants.</p></div>`}
nav();go(0);
</script></body></html>"""

if __name__ == "__main__":
    build(open_it="--no-open" not in sys.argv)
