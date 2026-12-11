# Website application

This is a browser-native HTML/CSS/JavaScript application. It has no bundler, npm packages, or build step. From the Studio root, start it with `START_POLSO_WEBSITE.bat`; that launcher locates this directory relative to itself. The local server is implemented in `server.py` using Python's standard library.

The site includes the existing generated simulation viewer under `public/simulation/index.html` and scenario summary data under `public/data/simulation-summary.json`. Its full editable simulation source, inputs, results and generated viewer are in the sibling `environment_simulation/` directory.

Live Mode represents one mobile prototype but is currently disconnected from physical hardware and a backend. The empty state is intentional. The valid route, invalid GPS, stale packet and sensor fault controls inject labeled synthetic fixtures only. The common telemetry contract and integration gaps are described in `LIVE_TELEMETRY_INTEGRATION.md`.

The homepage and local simulation data load from the extracted package. Google Fonts, Three.js, Leaflet and OpenStreetMap map tiles are external and require internet access for their full presentation. There is no offline tile cache.
