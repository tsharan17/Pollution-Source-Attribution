# PolSo-19 live dashboard

Serial bridge (board → laptop → website, plus Firebase upload) and the PolSo-19 website.

| Start here | What it does |
|---|---|
| `START_POLSO_LIVE.bat` | Board on USB → bridge → opens the live dashboard (Vercel link when cloud is set up) |
| `START_REPLAY_DEMO.bat` | Plays a recorded board session, no board needed |
| `CHECK_CLOUD.bat` | Tests the Firebase sign-in in `cloud_config.json` |
| `START_POLSO_WEBSITE.bat` | Website only (simulation / digital-twin pages) |

- `README_LIVE.md`: live mode, update rates, phone view
- `CLOUD_SETUP.md`: Firebase + Vercel setup (hosted from `dashboard/website`)
- `README_STUDIO.md`: original Website Studio notes
- `website/`: the site (static, no build). `website/api/` holds the Vercel functions for outdoor air
- `cloud_config.json`: your Firebase password and keys. Never committed (see `.gitignore`)
- `bridge_logs/`: raw board text from each run. Kept locally, not committed
