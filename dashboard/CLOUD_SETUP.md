# PolSo dashboard on your phone: Vercel + Firebase

```
board ─USB─► laptop: polso_bridge.py ──► Firebase Realtime Database (/live) ──► https://<your-project>.vercel.app
                         │ (local page still works)                                ▲  (any phone, any network)
                         └─ http://127.0.0.1:8768                                  │
                                         Vercel functions /api/openaq, /api/cpcb ──┘ (outdoor stations on the map)
```

* The board only talks to the laptop. The bridge copies every packet (about 1 per second) to Firebase.
* The website is hosted on Vercel at a fixed link and reads Firebase. Everyone with the link can **view**; nobody can change anything.
* The laptop needs internet for the phone view. Without internet, the local page on the laptop keeps working and uploads resume when internet comes back.
* All services below are free plans. About 20 minutes the first time.

---

## 1. Firebase (live data)

1. Go to <https://console.firebase.google.com> → **Add project** → name it `polso` → Google Analytics **off** → Create.
2. Left menu **Build → Realtime Database → Create database** → location **Singapore (asia-southeast1)** → **Start in locked mode** → Enable.
   Copy the database URL shown at the top, e.g. `https://polso-xxxx-default-rtdb.asia-southeast1.firebasedatabase.app`.
3. **Build → Authentication → Get started → Email/Password → Enable → Save.**
   Then **Users → Add user**: email `bridge@polso.local` (any address you like), a long random password. This account is only for the bridge.
4. **Project settings (gear) → General → Web API Key.** If no key is shown, click **</>** ("Add app → Web"), give it a name, register; the key appears.

## 2. Keys for the outdoor-air map

* **OpenAQ** (measured station data): register at <https://explore.openaq.org/register>, then *Account → API key*.
* **data.gov.in** (CPCB India stations): sign in at <https://data.gov.in>, then *My Account → Generate API key*.
* **Open-Meteo** (model estimate) needs no key.

## 3. Laptop: cloud_config.json

In the folder with `polso_bridge.py`, copy `cloud_config.example.json` to **`cloud_config.json`** and fill in:

```json
{
  "databaseURL": "https://polso-xxxx-default-rtdb.asia-southeast1.firebasedatabase.app",
  "apiKey": "AIza…",
  "email": "bridge@polso.local",
  "password": "the password from step 1.3",
  "openaqApiKey": "…",
  "dataGovInApiKey": "…"
}
```

`cloud_config.json` holds a password: it is in `.gitignore`, never commit or share it.

Double-click **`CHECK_CLOUD.bat`**. The first time it fails at the write step (the database is still locked) but prints a line
`bridge uid = XXXXXXXX`. Copy that uid.

## 4. Firebase rules

**Realtime Database → Rules**, replace everything with the contents of `database.rules.json`, put your uid in place of
`PASTE_BRIDGE_UID_HERE`, **Publish**:

```json
{ "rules": { ".read": false, ".write": false,
    "live": { ".read": true, ".write": "auth != null && auth.uid === 'XXXXXXXX'" } } }
```

Run `CHECK_CLOUD.bat` again → `write + public read OK`.

## 5. Vercel (the fixed link)

1. <https://vercel.com> → **Sign up / Log in with GitHub**.
2. **Add New → Project → Import** `tsharan17/Pollution-Source-Attribution`.
3. **Root Directory: `dashboard/website`** (click *Edit*), Framework preset **Other**, no build command.
4. **Environment Variables**: `OPENAQ_API_KEY` = your OpenAQ key, `DATA_GOV_IN_API_KEY` = your data.gov.in key.
5. **Deploy.** Your link is `https://<project-name>.vercel.app`; rename the project in *Settings* (e.g. `polso`) for `polso.vercel.app` if that name is free.
6. Put the Firebase database URL into `dashboard/website/src/live/cloud-config.js` (`databaseURL: '…'`) and push
   (or send the URL to Claude to do it). Every push to `main` redeploys automatically.

## 6. Use it

1. Start the bridge as usual (`START_POLSO_LIVE.bat`). The console shows `[cloud] uploading to …`.
2. Open the Vercel link on any phone. The pill at the bottom says **CLOUD · live from the PolSo node**.
3. If the laptop stops (or loses internet), the phone shows **PolSo node offline · last data …** within about 20 s.

Replays are **not** uploaded (so a demo replay never overwrites real data). `--cloud-replay` uploads one anyway, labelled TEST FIXTURE.
`--no-cloud` turns the upload off for one run.

## What the map's outdoor layers are

| Layer | Source | Measured or model | Notes |
|---|---|---|---|
| Model estimate (panel, map click, PM2.5 grid) | Open-Meteo (Copernicus CAMS) | **model** | PM2.5, PM10, NO₂, SO₂, O₃, CO, dust, aerosol optical depth, US and European AQI. 10–45 km grid, so it describes the area, not your street. |
| OpenAQ stations | OpenAQ v3 (via `/api/openaq`) | **measured** | Stations within 25 km reporting in the last 72 h. Units as reported. |
| CPCB stations | data.gov.in real-time AQI feed (via `/api/cpcb`) | **measured** | Stations within 50 km. Values shown exactly as published (avg, min–max); the feed does not state units. |

Colours use CPCB's PM2.5 bands (24-h scale), so for a current hourly value they are indicative only.
Outdoor values are context for the node, not a calibration check: a sensor 1 m from incense and a city station 5 km away measure different air.
