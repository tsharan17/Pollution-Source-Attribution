# PolSo — Pollution Source Attribution: Complete Project Handoff (A–Z)

> **Purpose.** Single-file briefing so any AI agent (or teammate) can continue this project without prior context.
> **Snapshot date:** 23 Oct 2026. **Written from:** the working session that produced the InnovateX deck, the CFD study and the hardware funding letter, plus the project files on the user's PC.
> **Golden rule for any agent:** keep every claim tagged as **measured**, **simulated**, **estimated** or **web-sourced**. Nothing about PolSo has been measured on real hardware yet. Never present simulated numbers as field performance.

Tag legend used throughout: `[SIM]` simulated · `[EST]` estimate/assumption · `[WEB]` from a cited public source · `[USER]` given by the user · `[DONE]` finished deliverable · `[TODO]` not done.

---

## 0. 60-second summary

- **What it is:** PolSo ("Pollution Source Attribution", PolSo-19 = the enclosure/design revision) is a low-cost, battery-powered edge device that tells **which source is polluting the air** (vehicle exhaust, biomass/waste burning, dust incl. construction/road dust, industrial, clean background) instead of only reporting how polluted it is.
- **How:** Plantower **PMS7003** (particle counts in size bins) + Bosch **BME688** (gas sensor, 10-step heater profile) + GPS + microSD on an **STM32 NUCLEO-G474RE** (ARM Cortex-M4F, 170 MHz). A 25-feature **int8 MLP** runs on-chip every 30 s, offline, with a **0.95 confidence gate** that outputs "uncertain/mixed/sensor fault" rather than a wrong label.
- **Why it matters:** monitors report levels, not sources; sources today need months-long lab studies. Local framing = **construction & road dust in Mumbai**.
- **Status:** design + firmware core (C) + digital twin + CFD design study + competition deck + funding letter are done. **No hardware exists yet.** Hardware funding request (≈₹12,750, 1 unit) is with the HOD/mentor.
- **Competition:** Techfest IIT Bombay 2026-27 **InnovateX**, **Theme 2** (Rising AQI Levels in Modern Urban Cities). Final report + working prototype due **1 Dec 2026**; finals **15–18 Dec 2026**.

---

## 1. People and organisation  `[USER]`

- Institution: **VNR Vignana Jyothi Institute of Engineering and Technology (VNRVJIET), Bachupally, Hyderabad, Telangana.**
- Team (as in the latest user-edited funding letter; roll numbers as written there):
  - Sharan Tangalapally — ECE — 24071A04J6 (the user in this chat; owner of the project folder)
  - Gunavanth Ponakala — ECE — 24071A04H8
  - Y Mokshagna — ECE — 24071A04K8
  - The earlier template-based draft also listed Nithya Hasini Alle (EIE), Anshul Bohini (ECE 24071A04D7) and Advaitya Vora (ECE 24071A04D4); the user later replaced these. **Confirm the final team (max 4 allowed by InnovateX).**
- Letter now addressed to the **Head of Department, Dept. of ECE**, "Forwarded through Project Mentor" (user's edit).
- **Team name / Team ID for Techfest: not provided → still placeholders** (`[Team Name]`, `[Team ID]`, member phones/emails) on deck slides 1 and 16. The user asked to **remove the earlier team name ("Team KETOS", inherited from the RECON letter template) from the funding letter**; the letter now signs as "Project Team".
- User's email (account): shwethasharan.office@gmail.com (identification only).
- Local timezone: Asia/Kolkata (UTC+05:30).

---

## 2. The competition: InnovateX (Techfest 2026-27, IIT Bombay)  `[USER PDF]`

**Theme 2: Rising AQI Levels in Modern Urban Cities.** Challenge: monitor, predict, reduce rising AQI; propose a solution (IoT sensors, AI forecasting, adaptive traffic control, drones, urban planning) that addresses **a specific pollution source** with benefits, feasibility and implementation strategy.

Theme-2 objectives to cover: specific problem · innovative solution · practical feasibility · implementation plan (sensor placement, data, analytics, city-system integration) · challenges (calibration, weather, maintenance, reliability) · economic viability · quantified environmental impact.

**Rules/format**
- Team ≤ 4; any student with valid ID; cross-institution allowed.
- Register at techfest.org → Team ID.
- **Round 1:** physical pitch at regional zonal centre, **10 minutes**; content: Team info (name, Team ID, theme, contacts), problem statement, background & why existing solutions fall short, proposed solution (tech + how it works), impact & scalability. No online submission for Round 1. **Top 5 per zonal centre** go to Round 2. Date = date of the city zonal (the user's zonal date/city is **not recorded** — ask).
- **Round 2:** detailed report + **working prototype** — solution description; prototype demonstration (evidence of functionality/usability); cost & market viability; implementation plan; scalability plan across India; impact assessment. **Final report due 1 Dec 2026 on the website; only the Team Leader may submit; multiple submissions → disqualification.**
- **Finals:** Techfest, IIT Bombay, **15–18 Dec 2026**. Top 3 per theme get Certificate of Excellence + prize money via NEFT (by May 2027); prize-money form due **31 Dec 2026** (bank details needed). All Round-2 attendees get e-certificates.
- General rules: judges' decisions final; queries only via Techfest Competition Portal "Doubt" section (email queries not entertained); official comms from satwik@techfest.org.
- **Rule 5: "Solutions must be original and not protected by patents, copyrights, or publications."** ⚠️ See §13 — the funding letter mentions publishing/patenting; do not publish or file before checking this.

**Judging criteria:** Creativity & Novelty · Functionality & Usability (prototype/simulation; reliable under real-world pressure incl. high-dust) · Cost & Market Value · Technical Implementation & Feasibility (power, calibration, maintenance, weather) · Regional Scalability across Indian cities · Environmental & Socioeconomic Impact (quantifiable) · Design & Ergonomics · **Bonus: Problem-Centric Approach** (deep, local pain-point analysis, not a generic product).

---

## 3. Problem framing used in the pitch (local: Mumbai construction & road dust)

All `[WEB]` unless noted; full source list in §15.

- 2.1 million deaths in India linked to air pollution in 2021 (State of Global Air 2024 / HEI).
- NCAP (CREA progress report 2026): 130 cities, ₹13,415 cr released, 74% utilised, **68% spent on road-dust control**; only 23 of 100 cities met the 40% PM10 cut target (another 23 got worse); 565 CAAQMS (2025); 28 NCAP cities have none.
- Mumbai: road dust ≈ **60% of PM10 emissions** (CSIR-NEERI & IIT Bombay for MPCB, Dec 2023; sampling summer 2019 at 6 sites).
- BMC mandate: real-time PM sensors at construction sites; **662 installed, 117 inactive**, ~400 on a unified dashboard (Nov 2025); **62 stop-work notices** during the Nov 2025 smog (AQI > 300); 53 notices per another report, 31 of them in **P-North (Malad West)**.
- Bombay HC committee (Dec 2025): all **36 sites inspected broke the dust SOPs**; sensors at gates/ground floor, read manually, not streamed; ~1,000 construction sites in Mumbai.
- Reference-grade cost: **~₹3.5 crore per CAAQMS station incl. O&M** (BMC: 5 stations for ₹17.5 cr, FPJ Jun 2026); Mumbai to have 28 → **1 per ~21 km²** (603 km²).
- The gap: a PM sensor says "PM10 286 µg/m³" but not *whose* dust (construction vs. highway exhaust vs. waste burning vs. industry). PolSo adds a **source label + confidence** at street scale every 30 s.
- Existing-solution comparison (slide 4): CAAQMS (accurate, levels only, costly) · low-cost PM sensors (PM-only, can't separate dust from smoke, often offline) · source-apportionment studies (slow, one-off) · satellites/forecast models (km-scale) · research multi-sensor systems (closest: IIT Kanpur "DHSA"; not a ~₹7k, on-device, confidence-gated node).

---

## 4. The product: system design

**Hardware (prototype):** STM32 NUCLEO-G474RE (Cortex-M4F @170 MHz, 512 KB flash, 128 KB RAM) · PMS7003 (laser PM; 6 size bins >0.3 µm; PM1/2.5/10; blind below 0.3 µm → fresh traffic soot is its weak spot) · BME688 (gas/VOC, T, RH; **10-step heater profile**, parallel mode) · GPS (NEO-6M class in letter; NEO-M8N was considered) · microSD logging · Li-ion 18650 ×2 (or solar/mains for fixed nodes) · ESP32 DevKit (Wi-Fi link to dashboard; letter BOM) · INA219 (power measurement) · enclosure ≈ 150 × 120 × 80 mm (3D-printed).

**Firmware (C99, no malloc; `environment_simulation/firmware_c/`)**
- `pms7003.c/.h` frame parser (32-byte frames) · `polso_fw.c/.h` core · `model_params.h` (generated int8 weights) · `pm_cal_params.h` (PM2.5 correction table) · `fastmath.h` (polynomial log/exp for optimised variants) · `sil_main.c` (software-in-the-loop) · `bench/dwt_bench.c` (on-board cycle benchmark, replaces twin estimates) · `prof/prof_build.cpp` (op counter).
- Hardware glue to write in STM32CubeIDE: call `fw_uart_rx()` from the PMS7003 UART DMA/RX callback, `fw_tick()` once per second after reading the BME688 heater step; `fw_init()` with the zero-air baseline of that unit.
- Pipeline: 1 Hz ring buffers → 60 s window → **25 features** (particle size-distribution shape, gas-response curve over 10 heater temperatures, drift-corrected baseline) → standardise/(PCA in older model) → **int8 MLP** → probability smoothing → **confidence gate 0.95** → label.
- Labels (`fw_label_t`): VEHICLE, BIOMASS, DUST, INDUSTRIAL, BACKGROUND + UNCERTAIN, FAULT, WARMUP, MIXED.
- Reporting layer: **10-min dominant source** (majority of last 20 windows; "mixed" if none holds half; min 6 answers) and **corrected 5-min PM2.5 with 16–84% band** (correction from the device's own BME688 humidity and detected source; `polso_twin/pmcal.py`).
- Size/speed `[SIM/EST]`: model **1.8 KB flash (int8)**, **3.1 KB RAM** firmware state, **~0.18 ms/inference** at 170 MHz (estimate; an older separate emulation gave ~47 µs for a different small model — don't conflate), whole AI "fits in 5 KB"; C firmware agrees with the Python twin on 100% of 537 windows (T13).
- Fault handling: dead sensors, corrupted UART, I²C errors flagged, not guessed; 8 fault types injected, zero crashes; **one known miss: PMS7003 fan stall (slowed fan still gave confident labels)** — fan-health check + SET-pin power-cycle planned.
- Self-calibration: on-device baseline tracking keeps F1 ≈ 0.80 after a simulated year of sensor ageing vs 0.63 with factory calibration.

**Architecture/comms (plan):** node decides locally → 4G/Wi-Fi (a few bytes per update) → MQTT + cloud DB → city dashboard, ward squad, public map/display. Fence-line pairs: site share = downwind − upwind.

**Deployment plan (slide 10):** Pilot months 0–3 (10 units, chamber tests, 2-week co-location with an MPCB/BMC CAAQMS) → one ward months 3–9 (P-North/Malad West: 16-node grid + fence-line pairs, alerts to ward squad) → city-wide months 9–24 (~400 nodes feeding BMC's unified dashboard + public map).

---

## 5. Digital twin and test results  `[SIM]` (all parameters from datasheets/literature, **not measured**; training and test data come from the same simulator)

Location: `Pollution Source Attribution\environment_simulation\` (package `polso_twin/`: environment, sensors, physics, simulate, firmware, model, scenarios, campaign, params (**every assumption in one place**), area, pmcal, report). Results in `results/` (`report.html`, `summary.json`, `area_viewer.html`, `stm32_and_verification_report.html`, etc.).

**Campaign:** 16 tests T00–T15 with fixed acceptance criteria; **9 PASS / 7 FAIL; 1,478 simulated hours.**

| Test | What | Result | Verdict |
|---|---|---|---|
| T00 | Unseen field sessions & units | F1 0.85; 98% correct @ 83% answered | PASS |
| T01 | Chamber, single sources | F1 0.897 vs target 0.90 | FAIL (near-miss) |
| T02 | Detection limit (excess PM2.5) | dust 25, biomass 50, industry 50, vehicle 100 µg/m³ | FAIL |
| T03 | Humidity 20–97% RH | 97% → 76% accuracy; fog false alarms 0% | FAIL |
| T04 | Temperature 5–45 °C | spread 6 points | PASS |
| T05 | Wind × inlet design | hooded 94% at 4 m/s (**toy model**; see §8/§13) | PASS |
| T06 | Mixed sources | names a real contributor 100%; dominant 71% | PASS |
| T07 | Response time | median 149 s, 90th pct 230 s | FAIL |
| T08 | Sensor drift 0–365 days | F1 0.80 tracked vs 0.63 frozen | PASS |
| T09 | 10 virtual units | F1 0.88 ± 0.023 | PASS |
| T10 | Unseen sources | cooking, incense mislabelled | FAIL |
| T11 | 24 h days, 6 environments | 89% correct @ 75% answered | PASS |
| T12 | Fault injection | no crashes; fan stall missed | FAIL |
| T13 | C firmware vs twin | 100% agreement, 537 windows | PASS |
| T14 | Battery life | 7.3 h (dev board, 2000 mAh) → 27.2 h (duty-cycled custom PCB) | FAIL |
| T15 | PM vs gas vs fused | **0.76 / 0.60 / 0.84** (random forest 0.95) | PASS |

Key headline numbers: fusion macro-F1 PM-only **0.76**, gas-only **0.60**, fused int8 MLP **0.84** (+0.09 over best single sensor), RF 0.95 (also fits on chip) · confidence gate: right 98% of times answered on unseen field data, confident-but-wrong 1.3% · 0% false source alarms in fog · 16-node 2×2 km area simulation, six scenarios (weekday, winter smog, crop burning, dust storm, monsoon fog, industry+faults); "correct when answering @ share of time answered": weekday 99@78, winter smog 97@74, crop burning 98@74, dust storm 100@94, monsoon fog 87@57 (deck chart; Mumbai-style construction-site day 99@94, monsoon residential 100@89), industry+faults 95@73. Hardest case = traffic-heavy sites (vehicle soot < PMS7003's 0.3 µm cut-off): e.g. "Delhi-like winter road 58@51", "highway toll plaza 45@54".
Reporting-layer accuracy (HOW_TO_PRESENT.md): 10-min source ≈ 95% right when answering, answered ≈ 88%; corrected 5-min PM2.5 median error ≈ **25–30%** (needs co-location with a reference per site).

**Known limits (state honestly):** cannot see sub-0.3 µm soot; can't separate individual gases; reads coarse dust low; unseen sources (cooking, incense) get nearest known label; humidity degrades accuracy; fan stall undetected; sim-to-real gap unknown until measured.

**STM32 twin (`stm32_twin/`):** op-count cycle model, schedule/power-state sim, duty-cycling policies, memory plan; `MEASURE_ON_BOARD.md` lists the first-week measurements (current draw via JP6 + PPK2/Otii, DWT cycle counts with `dwt_bench.c`, flash/RAM from `.map`, stack high-water, SD write latency tail, UART overruns, Stop-1 wake time, PMS7003 frame period, BME688 read/heater timing) and how to compare (`python -m stm32_twin.compare_measured lines.txt`). Open datasheet checks: run current at 170 MHz (~84 µA/MHz quoted), Stop 1 current, flash wait states at 170 MHz boost, DMA to CCM SRAM; note G4 has no "Stop 2".
**Verification toolkit (`verify/`):** metrics (EPA PM2.5 targets, F1, calibration, bootstrap), simulated reference instruments, virtual co-location rehearsal, simulator-vs-reality gap check (`python -m verify.domain_gap sim.csv real.csv`).
**3D viewer:** `START_SIMULATION.bat` → `area_viewer.html`; tabs 3D map / Devices / STM32 / **Build** (construction sheet, also `BUILD_GUIDE.md`); Guided tour and "About & accuracy". `HOW_TO_PRESENT.md` has a 5-minute talk script and honest Q&A.

---

## 6. Mechanical design and CFD study  `[SIM]`

**Original concept (PolSo-19 Simulation Report, user-supplied):** weather-hooded inlet (louvered, side/downward-facing), PMS7003 with unobstructed inlet/outlet, upward exhaust under a louvered rain shield, **separate side BME688 vent**, internal partition, sloped drain base, weather-sealed cable gland; ~120 mm high × 80 deep × 150 wide (approximate). That report is a **toy model** (hand-chosen coefficients, two inconsistent runs A/B, not CFD) — it explicitly says nothing there is measured. Its test grid: wind 0/0.5/1/2/4 m/s × 8 directions × 3 inlets (baseline exposed, hooded/separated, multi-hole); validation plan = side-by-side bench tests vs reference PM instrument, logging PM/gas/T/RH, compare MAE/RMSE, response time, macro-F1; report only observed gains with uncertainty.

**CFD study I produced** (`PolSo-19_CFD_Design_Study.html` / `PolSo-19 CFD design study.pdf`; code `simulation\cfd\`): own **2-D lattice-Boltzmann** solver (D2Q9, BGK + Smagorinsky LES Cs=0.15, numba), halfway bounce-back, velocity inlet, outflow sponge, free-slip far field; D2Q5 scalars for particle drift/deposition (2.5 µm and 10 µm; 1 µm behaved like gas); Lagrangian cross-check; plan section (400×300, 2 mm grid; wind 0/45/90/135/180°) and side section (inlet, BME vent, exhaust, gravity, rain drops); **57 cases, 3.7 CPU-hours**; reduced **Re ≈ 1500** (some broadside cases 900); assumed PMS7003 fan suction **0.06 m/s in an 8 mm duct** (~0.09 L/min, literature ±30%).
Solver check: square cylinder Re=100 → St 0.14 (lit. 0.14–0.15); Re=1000 LES → 0.18 (lit. ≈0.13; over-predicted).

**Findings** (trust rankings; absolute % indicative):
- 4 m/s, mean aspiration (1.00 = perfect): **exposed inlet PM2.5 0.94 / PM10 0.82**; multi-hole 0.85 / 0.60; **louvered hood 0.75 / 0.21** — the louvers *hurt* coarse dust (sharp turns throw 10 µm onto slats). At 1 m/s all but multi-hole are within ~17%.
- Hood sweep: removing louvers helps most (0.88 / 0.63), shallower helps next (16 mm: 0.78 / 0.33).
- **BME688 chamber:** single slot 9–17 s exchange vs **two slots on adjacent faces 0.5–1.2 s** (~15× faster) at 1 m/s.
- **Exhaust re-ingestion** (0.3 m/s from behind): mid-lid vertical exhaust **2.8%** → rear exhaust under deflector **0.4%**.
- **Rain** (1 mm drops, 4 m/s): no shelter 2.3% reach inlet → **32 mm visor 0.0%** (12 mm visor leaks ~1.5% of 1 mm drops).
- **Recommended "Rev B":** flush 8 mm PM inlet + 32 mm rain visor + 4 mm drip lip (no louvers/side cheeks/mesh); BME688 chamber ≈ 26×20 mm with two 6 mm slots on adjacent faces; PMS7003 exhaust at rear of lid ≥110 mm from inlet face under a deflector facing away; mount inlet face away from prevailing wind (e.g. NE-facing for Mumbai's SW monsoon); **multi-hole inlet not recommended**; keep electronics in a separate compartment (no thermal model yet).
- Limits: 2-D sections of a 3-D box; reduced Re; 2 mm grid (inlet = 4 cells); fan flow assumed; internal PMS path/laser-chamber losses and thermal effects not modelled; 10 µm results method-dependent (Euler vs Lagrangian agree on ranking, not magnitude).
- **Bench tests required before freezing design (≈1 day each):** measure PMS7003 inlet velocity; pedestal fan ~4 m/s with exposed vs visor vs hood units rotated 0/90/180° in road dust and incense smoke vs reference; BME688 alcohol-puff step response for 1- vs 2-slot chambers; hose-mist + fan spray test; smoke-pellet exhaust re-ingestion test.
- Reproduce: `python validate.py`, `python run.py` (~3.7 h on 2 cores, resumable), `python post.py`, `python report.py`; assumptions in `PHYS` in `run.py`; geometry in `geometry.py`. (`simulation\cfd.tgz` in the user folder is a redundant copy.)

---

## 7. Economics

**Prototype BOM used in the deck (slide 11)** — verified Oct 2026 retail where noted `[WEB]`: NUCLEO-G474RE ₹2,179 (hubtronics.in) · PMS7003 ₹1,499 (hubtronics.in) · BME688 breakout ₹1,249 (robocraze.com) · GPS NEO-6M class ₹350 · microSD module + 16 GB ₹350 · 2×18650 + holder + charger ₹550 · 3D-printed hooded enclosure ₹600 · cables/gland/connectors ₹350 → **≈ ₹7,127**; volume estimate (custom PCB, bulk, 4G) **≈ ₹6,000** `[EST]`. Running cost ≈ ₹350/node/month `[EST]`.
**Headlines:** 1 CAAQMS station (₹3.5 cr) ≈ **490 PolSo nodes**; 16-node grid for a 2×2 km ward ≈ ₹1 lakh; ~400 nodes for all Mumbai ≈ ₹24 lakh (≈7% of one station); 14× denser monitoring (1 node/1.5 km² vs 1 station/21 km²).
**Business model (slide 11):** builders (B2B) ₹9,999 node + ₹499/month (calibration, cloud, compliance reports; ~1,000 sites in Mumbai; proof when dust is *not* theirs) · municipal data-as-a-service (fundable via NCAP/XV-FC grants) · citizens/researchers: free map, paid data licences.
**Impact figures in deck `[SIM/EST]`:** ~2.5 min from dust event to alert (simulated median 149 s); every 10% cut in dust at flagged sources removes ~6% of Mumbai's PM10 emission load (dust ≈ 60%); pilot success metrics: fence-line PM10 before/after enforcement, alert-to-action time, share of alerts confirmed by inspectors.
**Scalability slide:** same hardware, retrained per region pack (coastal metros, Indo-Gangetic plain, industrial belts, dry dusty cities); 130 NCAP cities, 28 with no CAAQMS; optional NO₂ add-on for highways; OTA model updates (1.8 KB).

---

## 8. Deliverables inventory (what exists, where, status)

All on the user's PC under `C:\MY PROJECTS\Pollution Source Attribution\` unless noted.

| File / folder | What | Status |
|---|---|---|
| `PolSo_InnovateX_Theme2.pptx` | **Main competition deck**: 16 slides + 2 appendix (full 16-test scoreboard; sources). Timed speaker notes (~10 min). Built with pptxgenjs. | `[DONE]` but placeholders (team name/ID/contacts) and **needs Rev B update** (see §13) |
| `PolSo-19_CFD_Design_Study.html`, `PolSo-19 CFD design study.pdf` | CFD design study report | `[DONE]` |
| `simulation\cfd\` (+ `README.md`, `results\`, `validation.json`) | LBM CFD code & results | `[DONE]` |
| `PolSo_Hardware_Funding_v3.docx` (and older `PolSo_Hardware_Funding.docx`) | Funding letter (latest = **v3**; older file was locked open in Word). Contains briefed project paragraphs + global/India statistics; 16-line BOM; **₹12,750**; 1 unit | `[DONE]` pending submission |
| `Pollution Source Attribution\environment_simulation\` | Digital twin, firmware_c, STM32 twin, verification, viewer, results | `[DONE]` (earlier work) |
| `...\BUILD_GUIDE.md`, `HOW_TO_PRESENT.md`, `START_SIMULATION.bat` | Build sheet; presenting script; launcher | `[DONE]` |
| `...\simulink\Pollution_Sensor_Simulation.slx`, `python_simulation\...scipy_sim.py` | Earlier simulations | not reviewed this session |
| `PolSo-19_Simulation_Report.pdf` | User-supplied toy-model report | reference |
| `cleaned_Pollution-Source-Attribution-PM-Gas-Sensor-Fusion (2).pdf` | 7-page project review (objectives, architecture, features, edge-ML plan, roadmap, stakeholders) — the original concept document | reference |
| `stm32_g474_emulator.py`, `stm32_emulation_report.json`, `.png` | Earlier STM32 emulation of a *smaller PCA+MLP model* (47 µs, 81 KB flash, battery 7.2→28 h) | older; don't mix with current 25-feature model |
| `Pollution_Source_Attribution_ARM_Edge_v3.pptx`, `PolSo_Presentation.pptx`, `PolSo_InnovateX_Sharan.pptx/.pdf`, `pollution_source_comparison_slide.pptx`, `pollution_source_dashboard.html`, `pollution_source_attribution_results.png`, `STM32 Edge Intelligence Sensor Fusion Diagram.png`, `sewafirst_DTU.pdf`, `simulation.zip` | Other decks/figures/files in the folder, **not reviewed in this session** (`PolSo_InnovateX_Sharan.pptx` may be the user's own version of the competition deck — check before overwriting) | unknown |

⚠️ **Build scripts for the deck (`build.js`, pptxgenjs) and letter (`edit.py`) live only in the ephemeral session workspace, not in the user's folder.** To keep editing, either re-create from the .pptx/.docx directly (python-pptx / docx XML) or ask for the scripts to be saved to the folder.

---

## 9. Hardware funding letter (details)

- Modelled on the user's **RECON_Hardware_Funding.docx** template (same From/To/Subject structure, table, signature block); RECON text fully removed.
- Evolution: v1 = 2 units, ₹25,000 → user asked **qty 1, lower price, no team name, no "PolSo" (use "Pollution Source Attribution"/"this project")** → ₹10,750 → user edited (addressee → HOD, signatories, misc line to ₹2,500) → total **₹12,750** → user asked to **brief the project paragraphs and add statistics showing global novelty** → v3.
- Current content: briefed description; "need and gap in numbers" paragraph (WHO: ~99% of people breathe air above guideline limits, ≥7 million premature deaths/yr `[WEB, WEF/WHO 2022]`; India 1.67 M deaths & US$36.8 bn / 1.36% GDP in 2019 `[WEB, Lancet Planetary Health 2021]`; **230 continuous stations vs ~4,000 needed, ≥₹1.5 cr each `[WEB, Oct 2020 article quoting CPCB/Urban Emissions]`**; PolSo "under ₹10,000 per unit, ~1,500× cheaper; 4,000 units ≈ ₹4 cr vs ≈ ₹6,000 cr"; fusion F1 0.76/0.60 → 0.84 `[SIM]`); InnovateX mention; simulation summary; BOM; request line.
- **BOM (₹, qty 1):** NUCLEO-G474RE 2,200 · PMS7003 1,650 · BME688 1,250 · NEO-6M GPS 550 · ESP32 DevKit 450 · microSD module+16 GB 350 · 18650 ×2 600 · holder/TP4056/boost 400 · INA219 250 · CFD-optimised 3D-printed enclosure 700 · alternative inlet prints 400 · glands/gaskets/mesh/M3 300 · small clear test chamber 500 · jumpers/perfboard 400 · soldering consumables 250 · misc/shipping/contingency 2,500 → **₹12,750**.
- Blank by design: **Date**, Nithya's/other roll numbers if any.
- The claim wording is deliberately hedged: "to the best of our knowledge, no existing low-cost device combines particle-size and dynamic gas-response fingerprints with on-device, confidence-aware classification." **Do not upgrade this to "most innovative in the world"** — nothing can prove that.

---

## 10. Claims ledger (what may be said, and how)

| Claim | Basis | Safe wording |
|---|---|---|
| Fusion beats single sensors | `[SIM]` T15: 0.76/0.60/0.84 | "In our simulations…" |
| 98% correct when answering | `[SIM]` unseen simulated field sessions | "in simulation" |
| 1.8 KB / 3.1 KB / ~0.18 ms | model size exact; timing `[EST]` | "estimated" until DWT-measured |
| Hooded inlet −18% → −4% wind bias | `[SIM]` toy model T05 | **avoid** — CFD contradicts louvered hood (see §13) |
| Louvers hurt 10 µm sampling; Rev B better | `[SIM]` 2-D CFD, reduced Re | "CFD trend; to be confirmed by bench tests" |
| ₹7k per node | BOM `[WEB]` retail Oct 2026 | "prototype BOM ≈ ₹7,100" |
| ₹6k at volume, ₹350/month running | `[EST]` | label as estimate |
| 490 nodes = 1 station; 14× density | arithmetic on `[WEB]` inputs | fine |
| Globally novel | literature positioning only | "to the best of our knowledge" |
| Any real-world accuracy | **none exists yet** | do not claim |

---

## 11. Known inconsistencies, risks, open decisions  ⚠️

1. **Deck vs CFD conflict (highest priority).** Deck slides 7 and 9 still present the *louvered hooded inlet* as the chosen design (wind bias −18%→−4%, T05). The CFD study recommends **Rev B (flush inlet + rain visor, no louvers)** and shows the louvered hood under-samples 10 µm dust (A≈0.21 vs 0.82 exposed). Update slides 7/9/10/appendix, the enclosure description and speaker notes, or explicitly present it as a design iteration ("toy model → CFD → Rev B"). A judge-facing story of "we found and fixed our own design flaw" is stronger than leaving the conflict.
2. **Funding-letter statistics use 2020 figures** (230 continuous stations; ₹1.5 cr) while the deck uses newer CREA/BMC data (565 CAAQMS in 2025; ₹3.5 cr with O&M). Align the letter to the newer numbers or label the year.
3. **Deck BOM vs letter BOM prices differ** (e.g. PMS7003 ₹1,499 verified vs ₹1,650 in letter; NUCLEO ₹2,179 vs ₹2,200). Letter prices are rounded/estimated and include test/consumable items; unify before the final report.
4. **InnovateX Rule 5 (no prior patents/copyrights/publications)** vs the letter's mention of publishing and patenting under the VNRVJIET name. Do not publish or file anything public before the competition rules are satisfied; consider rewording the letter or checking the Techfest "Doubt" portal.
5. **"Working prototype" not yet possible** — hardware is unfunded/unordered. Order lead-time + assembly + tests must fit before **1 Dec 2026** (today: 23 Oct → ~5.5 weeks).
6. Team name/ID/contact placeholders unfilled; team composition may have changed (3 signatories in latest letter).
7. Round 1 zonal city/date unknown; whether the team has already pitched/qualified is unknown (the letter deliberately says "is being presented at InnovateX").
8. Digital-twin sim-to-real gap unknown; several tests FAIL (humidity, response time 149 s median, detection limits, unseen sources, fan stall, battery). The deck lists them openly with mitigations — keep that honesty.
9. Traffic-heavy sites are the hardest case (sub-0.3 µm soot); the pitch is deliberately focused on construction/road dust. Optional NO₂ sensor is a proposed add-on, not designed.
10. CFD is 2-D/reduced-Re with assumed fan flow; no thermal model.
11. `simulation\cfd.tgz` redundant; `PolSo_Hardware_Funding.docx` (old) vs `_v3` — delete/rename old copy to avoid sending the wrong file.

---

## 12. Prioritised next steps

**Now → 1 Nov**
1. Get the funding letter approved (HOD/Principal); fix items 2–4 above first. Order parts (PMS7003, BME688 and NUCLEO have the longest/most important lead times).
2. Update deck for Rev B; fill team placeholders; rehearse the 10-minute pitch with the timed notes; prepare for Round 1 Q&A (use `HOW_TO_PRESENT.md` honest answers).
3. Confirm zonal date/city, registration, Team ID; check portal "Doubt" section about Rule 5.

**Build & measure (Nov)**
4. Assemble unit; flash firmware (CubeIDE glue + `model_params.h`); run `MEASURE_ON_BOARD.md` list (current, cycles, stack, SD latency, UART overruns, PMS frame period, BME timing); compare with the twin (`compare_measured`).
5. Print enclosure: Rev B + the alternatives in the funding BOM; run the five CFD bench tests; update `PHYS['u_sample']` and re-run CFD if fan flow differs.
6. Chamber tests with real dust/smoke/incense/exhaust (collect labelled data — the model has never seen real data); retrain with real features; run `verify.domain_gap`.
7. If possible, 2-week co-location beside an MPCB/BMC CAAQMS (also needed for PM2.5 correction).

**Final report (due 1 Dec, Team Leader submits on techfest.org)** — structure from the Round-2 list: solution description · prototype demonstration evidence (photos/logs/plots from real hardware) · cost & market viability · implementation plan · scalability plan · impact assessment. Reuse deck slides 4–13 content; replace simulated claims with measured ones wherever available; keep simulated ones clearly labelled.

**Finals (15–18 Dec):** live demo plan (smoke/dust/exhaust demonstration box), backup recorded demo, printed one-pager.

**Later / optional:** fan-health check, cooking/incense class, NO₂ add-on, custom PCB + duty cycling (27 h battery), solar nodes, OTA updates, dashboard/MQTT backend, publication/patent *after* competition rules allow.

---

## 13. Reproduction cheatsheet

```
# Digital twin (Python 3.10+, numpy scipy scikit-learn pandas matplotlib, gcc on PATH)
cd "Pollution Source Attribution\environment_simulation"
python run_all.py [--quick | --report-only]     # train + 16 tests -> results/report.html (~12-15 min)
python run_mcu.py                               # STM32 twin (~10 min)
python run_area.py                              # 16-device map (~4 min)
python run_verification.py                      # virtual co-location rehearsal
python viewer/build_viewer.py                   # viewer + regenerates BUILD_GUIDE.md
python -m unittest discover tests

# CFD (numpy, numba, matplotlib)
cd simulation\cfd
python validate.py; python run.py; python post.py; python report.py
```
Deck: pptxgenjs structure (theme, layouts, sections, notes) → render check via LibreOffice → PDF/JPG. Letter: edit RECON-style docx XML (replace paragraph text, regenerate table rows from a template row), zip, validate, render.

---

## 14. Working preferences and conventions (observed)

- The user (student team) wants **winning, polished, "perfect" outputs**, concise delivery, and files saved to the project folder; they iterate quickly with short instructions ("make it lesser", "brief the paras").
- They prefer **honest limits stated plainly** and I have flagged simulated vs measured every time; keep doing so.
- Word files: edit in place when given an uploaded .docx; the old copy may be **locked in Word** → save under a new name (e.g. `_v3`).
- Deliver files to the user and write them to `C:\MY PROJECTS\Pollution Source Attribution\`.
- Never invent statistics. For "most unique/innovative globally" requests, give real numbers + hedged novelty wording.

---

## 15. Sources (as used)

1. HEI, State of Global Air 2024 — 2.1 M deaths in India in 2021.
2. CREA, "Tracing the Hazy Air 2026" (NCAP progress): 130 cities, ₹13,415 cr, 74% utilised, 68% to road dust, 23/100 met 40% target, 565 CAAQMS (2025), 28 cities without.
3. CSIR-NEERI & IIT Bombay for MPCB, Mumbai source apportionment & emission inventory (Dec 2023): road dust ≈ 60% of PM10.
4. PTI via The Week, 28 Nov 2025: 662 site sensors, 117 inactive, 400 on dashboard; 53 stop-work notices (31 P-North).
5. Free Press Journal, 27 Nov 2025: 62 stop-work notices.
6. The Realty Today, Dec 2025: Bombay HC committee, 36 sites violated SOPs; ~1,000 sites.
7. Free Press Journal, 28 Jun 2026: 5 CAAQMS for ₹17.5 cr; Mumbai 28 stations.
8. Oizom summary of BMC circular, 13 May 2025: real-time PM sensors, calibration every 2 months, 60-day storage.
9. hubtronics.in (NUCLEO-G474RE ₹2,179; PMS7003 ₹1,499), robocraze.com (BME688 ₹1,249), Oct 2026.
10. World Economic Forum summary of WHO (2022): 99% of population above WHO limits; ≥7 M premature deaths/yr; 6,000+ cities, 117 countries database.
11. Lancet Planetary Health (Jan 2021) via healthdata.org: India 2019 — 1.67 M deaths (17.8% of deaths), US$36.8 bn (1.36% GDP).
12. Morung Express (Oct 2020): 793 stations in 344 cities; 230 continuous; ~4,000 needed; ≥₹1.5 cr each.
13. Ouimette et al. 2022 (PMS7003 flow rate), cited in CFD report.
14. Techfest InnovateX 2026-27 PDF; PolSo-19 Simulation Report; RECON_Hardware_Funding.docx (user-supplied).
15. PolSo digital twin & CFD (our own work; simulated).

---

## 16. Glossary

AQI air-quality index · CAAQMS continuous ambient air quality monitoring station · NCAP National Clean Air Programme · BMC/MPCB Brihanmumbai Municipal Corporation / Maharashtra Pollution Control Board · PM2.5/PM10 particulate matter ≤2.5/10 µm · F1 (macro) class-averaged accuracy score · int8 8-bit quantised weights · LBM lattice-Boltzmann method · LES large-eddy simulation · Re Reynolds number · Aspiration efficiency A = concentration entering the sensor duct ÷ ambient · SIL software-in-the-loop · DWT Cortex-M cycle counter · OTA over-the-air update · O&M operation & maintenance · RH relative humidity · RF random forest.
