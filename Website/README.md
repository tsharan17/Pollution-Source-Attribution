# PolSo-19 Website Studio

Portable Windows distribution of the PolSo-19 Website Studio and its generated pollution-source-attribution simulation viewer. The included digital twin retains its original 2 km × 2 km deployment, 16 simulated devices, 14 sources, six scenarios and generated results. The packaged viewer is ready to run; rebuilding the simulation is optional.

## Launch the website

1. Extract the ZIP.
2. Open the extracted `PolSo19_Website_Studio` folder.
3. Double-click `START_POLSO_WEBSITE.bat`.

The launcher finds `website` relative to its own location, selects an available local port, starts the Python standard-library server on loopback, checks that the site responds, and opens the default browser. It does not need the original project path or a fixed drive letter. The background server stays running after the launcher exits; stop it using the PID printed in the launcher window, for example `Stop-Process -Id 12345` in PowerShell.

Alternatively, from the extracted folder run:

```powershell
python website/server.py --port 8768
```

Then open `http://127.0.0.1:8768/` in a modern browser with JavaScript enabled.

## Requirements

- **Website launch:** Windows 10/11, Python 3.9 or later, Windows PowerShell, and a modern browser. The web server uses Python's standard library; no pip installation is needed.
- **Node.js:** Not needed to run or build the website. Node.js 18 or later is optional for the included store tests: `node --test website/tests/live-store.test.mjs`.
- **Rebuilding the optional Python simulation:** Python 3.10 or later and the packages in [`environment_simulation/requirements.txt`](environment_simulation/requirements.txt). A C compiler such as GCC is additionally needed for the firmware software-in-loop campaign. MATLAB with Simulink is needed only to open or run `simulink/Pollution_Sensor_Simulation.slx`.
- **Dependency manifests:** There is no `package.json` or npm lockfile because the frontend uses browser-native HTML, CSS and JavaScript modules and has no npm build. The optional Python simulation has a `requirements.txt` manifest; the supplied project had no Python lockfile, and this manifest therefore lists compatible minimum versions rather than claiming a pinned environment. Neither manifest is required to launch the pre-generated website or viewer.

## Internet access

The website starts on localhost without internet. Internet access is needed for the complete visual experience: Google Fonts, Three.js from jsDelivr, Leaflet from unpkg on map views, and OpenStreetMap tiles. Without internet, the app shell and local simulation data remain available, but web fonts fall back to system fonts, the map basemap is unavailable, and 3D scenes that use Three.js cannot render. OpenStreetMap tiles are requested as the visible map is used; they are not bundled for offline use.

## Live Mode status

**Live Mode is disconnected from physical hardware.** No board connection, API endpoint, serial transport, or backend is included. The dashboard starts disconnected. Its explicit route fixture is synthetic test data and is labeled as such; it does not represent a device measurement. Live data is held in browser memory and clears when the page is reloaded. See [`website/LIVE_TELEMETRY_INTEGRATION.md`](website/LIVE_TELEMETRY_INTEGRATION.md) for the packet contract and firmware gaps.

## Contents

- `website/` — Website source, local server, tests, and the copied generated viewer used by the Simulated route.
- `environment_simulation/` — Simulation source, input/results datasets, generated 3D viewer, reports and firmware software-in-loop resources.
- `python_simulation/` — Separate scientific simulation script.
- `references/` — Original PolSo-19 prototype HTML reference.
- `simulink/` — MATLAB/Simulink model.
- `START_POLSO_WEBSITE.bat` — Main website launcher.
- `START_SIMULATION.bat` — Standalone launcher for the generated area simulation viewer.
- `BUILD_GUIDE.md` and `HOW_TO_PRESENT.md` — Build reference and presentation guide.

Simulation assumptions and outputs are model-derived, not measured hardware performance. See `environment_simulation/README.md` for the scientific scope and limits.
