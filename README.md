<div align="center">

<img src="docs/images/banner.svg" alt="PolSo-19: Pollution Source Attribution" width="100%">

# PolSo-19: Pollution Source Attribution

## ***"It does not just measure pollution. It names the source."***

**A low-cost sensor node that tells what kind of source is polluting the air, on the microcontroller itself.**<br>
Clean air, vehicle exhaust, biomass smoke, dust or other, decided on an STM32 with no cloud needed.

[![Live](https://img.shields.io/badge/live-open%20the%20app-2ea44f?style=for-the-badge)](https://pollution-source-attribution-websit.vercel.app)

[![license: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
![MCU: STM32 G474RE](https://img.shields.io/badge/MCU-STM32%20G474RE-03234b?logo=stmicroelectronics&logoColor=white)
![model: int8 + float, on chip](https://img.shields.io/badge/model-int8%20%2B%20float,%20on%20chip-1f6feb)
![trained on: real recordings](https://img.shields.io/badge/trained%20on-real%20recordings-2ea44f)
![window accuracy: 87 percent on unseen sessions](https://img.shields.io/badge/window%20accuracy-87%20percent%20on%20unseen%20sessions-brightgreen)
![dashboard: Vercel and Firebase](https://img.shields.io/badge/dashboard-Vercel%20and%20Firebase-000000?logo=vercel&logoColor=white)
![awards: InnovateX finalist](https://img.shields.io/badge/awards-InnovateX%20finalist-d4a017)

**[See it](#see-it)** · **[Results](#results)** · **[Run it yourself](#run-it-yourself)** · **[Build guide](docs/BUILD_GUIDE.md)**

<table>
  <tr>
    <td align="center" width="25%"><h3>🌫️ Sense</h3><sub>Particles by size, gas response and combustible gas</sub></td>
    <td align="center" width="25%"><h3>🧠 Decide</h3><sub>Classified on the chip, from the last 60 seconds</sub></td>
    <td align="center" width="25%"><h3>🤷 Admit doubt</h3><sub>Says <b>UNCERTAIN</b> or <b>UNKNOWN</b> instead of guessing</sub></td>
    <td align="center" width="25%"><h3>📡 Show</h3><sub>Live dashboard on a laptop and phones</sub></td>
  </tr>
</table>

> **Why it matters:** a normal monitor says *“PM2.5 is high.”* PolSo-19 says *“this looks like vehicle exhaust, 87% sure.”*
> The second one tells you what to do next.

*InnovateX, Techfest 2026-27, IIT Bombay*

</div>

---

## Contents

[Achievements](#achievements) · [The problem](#the-problem) · [See it](#see-it) · [How it works](#how-it-works) · [Results](#results) · [Firmware versions](#firmware-versions) · [Run it yourself](#run-it-yourself) · [Tests](#tests) · [Repository map](#repository-map) · [What is and is not verified](#what-is-and-is-not-verified) · [Team](#team) · [Tech stack](#tech-stack) · [Licence](#licence)

## Achievements

🏁 **Finalist**, InnovateX, Techfest 2026-27, IIT Bombay (Theme 2: rising AQI in modern cities)

## The problem

> [!IMPORTANT]
> Air monitors report **how much** pollution there is, not **where it comes from**. Finding the source normally takes a laboratory study
> lasting months, so the people who could act never know what to act on.

## See it

<p align="center"><a href="https://pollution-source-attribution-websit.vercel.app"><img src="docs/images/website.jpg" alt="PolSo-19 website: live monitoring and simulated environment" width="100%"></a><br><sub><b>The website.</b> Live monitoring from the board on the left, the digital twin on the right.</sub></p>

<p align="center"><a href="docs/figures/PolSo_System_Architecture.png"><img src="docs/figures/PolSo_System_Architecture.png" alt="System architecture: enclosure, node electronics, connectivity, deployment and calibration" width="100%"></a><br><sub><b>The full design.</b> It includes planned parts, such as GPS, battery power and city deployment, that are not on the current board.</sub></p>

## How it works

```mermaid
flowchart LR
    P([PMS7003<br/>particles]) --> F[60 s window<br/>25 features]
    G([BME688<br/>10-step heater]) --> F
    M([MQ gas sensor]) --> S
    F --> N[On-chip model]
    N --> C{Confident<br/>and familiar?}
    C -->|yes| L([CLEAN · VEHICLE ·<br/>BIOMASS · DUST · OTHERS])
    C -->|no| U([UNCERTAIN or<br/>UNKNOWN])
    L --> S[USB serial<br/>to laptop]
    U --> S
    S --> B[polso_bridge.py]
    B --> D([Local dashboard])
    B --> FB[(Firebase)] --> V([Website on<br/>any phone])
```

| Sensor | What it adds |
|---|---|
| **PMS7003** | Particle counts by size. Dust is coarse, smoke is fine |
| **BME688** | Gas response at ten heater temperatures from 150 to 400 °C, plus temperature, humidity and pressure |
| **MQ gas sensor** | Extra combustible-gas signal, shown on the dashboard |

**After power-up:** 180 s warm-up, 200 s clean-air baseline, then decisions.

## Results

Tested on recording sessions the model had **never seen**, using the full on-board decision logic:

| Measure | Result |
|---|---|
| Windows classified correctly | **86.7%** of 412 |
| Windows answered | 96%; the rest were UNCERTAIN or UNKNOWN |
| Source sessions named correctly | **15 of 17** |
| Macro-F1 | 0.80 |

| Class | F1 | |
|---|:---:|---|
| Clean | 0.94 | 🟩🟩🟩🟩🟩🟩🟩🟩🟩 |
| Biomass | 0.92 | 🟩🟩🟩🟩🟩🟩🟩🟩🟩 |
| Vehicle | 0.84 | 🟩🟩🟩🟩🟩🟩🟩🟩 |
| Dust | 0.78 | 🟨🟨🟨🟨🟨🟨🟨🟨 |
| Others | 0.53 | 🟧🟧🟧🟧🟧 |

The firmware compiled on a PC gives the same class as the Python model in **412 of 412** windows. Details: [model/README_v1.2.md](model/README_v1.2.md).

## Firmware versions

| Version | New decision every | Status |
|---|---|---|
| `PolSo_v1` | | First version, model from simulation |
| `PolSo_v1.2_30s` | 30 s | Flashed and bench-tested |
| `PolSo_v1.2.1_5s` | 5 s | Running on the board (12 Dec 2026) |
| `PolSo_v1.2.2_1s` | 1 s | Newest. Checked on a PC with real recordings; see [firmware/README.md](firmware/README.md) |

All v1.2 versions share one model and one 60-second window. v1.2.2 uses about 91 KB of flash, 69 KB of RAM and 2.6 ms per decision.

## Run it yourself

**See it now:** open the [live website](https://pollution-source-attribution-websit.vercel.app). Live pages show data only while the board is connected; the digital twin always works.

**Replay a recording, no hardware needed** (Windows): double-click `dashboard/START_REPLAY_DEMO.bat`.

**With the board** (Windows):

1. Wire the sensors using [docs/BUILD_GUIDE.md](docs/BUILD_GUIDE.md).
2. Drag the `.bin` file from a firmware version's `ready_to_flash/` folder onto the `NOD_G474RE` drive.
3. Close PuTTY and PolSo Studio, because only one program can use the port.
4. Run `dashboard/START_POLSO_LIVE.bat`. Set `PORT` inside it if your board is not on COM4.
5. Keep the air clean while it warms up and learns the baseline.

You need Python 3.9+; the launcher installs `pyserial`.

<details>
<summary><b>More tools</b></summary>

| Tool | How to start | What it does |
|---|---|---|
| **PolSo Studio** | `datalogger/PolSo_Studio.bat` | Records labelled sessions, checks quality, trains and tests a model |
| **Digital twin** | `simulation/START_SIMULATION.bat` | 3D city map, devices and STM32 view |
| **Phone access** | [dashboard/CLOUD_SETUP.md](dashboard/CLOUD_SETUP.md) | Firebase and Vercel setup |
| **Airflow study** | [simulation/cfd/README.md](simulation/cfd/README.md) | 2-D simulation of the enclosure |
| **STM32 emulator, DSP demo** | `tools/` | Early design tools |

</details>

## Tests

```bash
cd dashboard
python tests_bridge.py            # 15 tests
python tests_cloud.py
node --test website/tests/*.mjs   # 20 tests
```

All passed on 22 Dec 2026.

## Repository map

| Path | What is in it |
|---|---|
| `firmware/` | STM32 firmware, each version with `ready_to_flash/` |
| `model/` | v1.2 training, export and energy study |
| `dashboard/` | Serial bridge, Firebase upload and the website |
| `datalogger/` | PolSo Studio and 31 recorded sessions |
| `simulation/` | Digital twin, airflow, SciPy and Simulink models |
| `tools/` | STM32 emulator, DSP demo and early dashboard |
| `docs/` | Build guide, presentation guide, reports, slides and figures |
| `data/` | Serial logs |
| `archive/` | Earlier packages |

Third-party papers, news clippings and vendor photos are left out for copyright reasons.

## What is and is not verified

| Piece | Status |
|---|---|
| v1.2 model | Trained and tested on the team's own recordings (figures above) |
| v1.2 and v1.2.1 firmware | Run on the board |
| Source labels | Set by the person recording, not by laboratory analysis |
| Industrial pollution | **Not supported.** It would probably be called VEHICLE or OTHERS |
| OTHERS | The weakest class: mostly sanitiser, with one cooking session |
| Very fine soot | The PMS7003 cannot see particles below 0.3 µm |
| PM2.5 against a reference station | Not yet compared |
| Digital twin and airflow results | Simulation only, not field performance |
| GPS and battery power | In the design, not on the current node |

## Team

Sharan Tangalapally · Gunavanth Ponakala · Y Mokshagna<br>
Department of ECE, VNR VJIET, Hyderabad

## Tech stack

STM32 NUCLEO-G474RE · C · PMS7003 · BME688 · MQ gas sensor · Python · NumPy · Firebase · Vercel · JavaScript · Simulink

## Licence

[Apache-2.0](LICENSE).
