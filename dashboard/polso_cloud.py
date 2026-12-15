"""PolSo cloud helpers for polso_bridge.py (standard library only).

1. CloudUploader: copies the bridge's live packets and status to a Firebase Realtime Database,
   so the dashboard hosted on Vercel can show them on any phone. The board still talks only to
   this laptop; the cloud gets a copy. If the internet drops, the local dashboard keeps working
   and uploads resume when it comes back (in-between 1 s refreshes are skipped, decision
   samples are kept and sent later).

   Database layout (all under /live):
     latest           the newest packet (overwritten about once a second)
     status           the bridge status (warming / baseline / running / error ...)
     bridge           bridge info (port, replay, decision interval, position mode)
     samples/<key>    every complete 60 s decision sample, key = <unix ms>_<sampleId>

2. Outdoor air lookups used by the map (the same logic runs as Vercel functions in website/api/):
     openaq_nearby()  measured values from OpenAQ stations within 25 km (needs a free OpenAQ key)
     cpcb_nearby()    CPCB (India) station readings via data.gov.in (needs a free data.gov.in key)
"""
import json
import math
import queue
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# overridable for tests
import os
AUTH_URL = os.environ.get("POLSO_AUTH_URL", "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword")
REFRESH_URL = os.environ.get("POLSO_REFRESH_URL", "https://securetoken.googleapis.com/v1/token")
OPENAQ_URL = os.environ.get("POLSO_OPENAQ_URL", "https://api.openaq.org/v3")
CPCB_URL = os.environ.get("POLSO_CPCB_URL", "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69")


def load_config(path):
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    except FileNotFoundError:
        return None
    return {k: (v.strip() if isinstance(v, str) else v) for k, v in cfg.items()}


def _http(method, url, body=None, headers=None, timeout=10, form=False):
    data = None
    hdrs = {"User-Agent": "PolSo-19 bridge", **(headers or {})}   # data.gov.in stalls the default Python-urllib agent
    if body is not None:
        if form:
            data = urllib.parse.urlencode(body).encode()
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(body, separators=(",", ":")).encode()
            hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


# --------------------------------------------------------------------------------------
SAMPLE_EVERY_S = 30   # one stored history sample per 30 s, whatever the decision rate

class CloudUploader(threading.Thread):
    """Subscribes to the bridge Hub and mirrors packets + status into Firebase."""

    MIN_GAP_S = 0.9            # at most about one write per second

    def __init__(self, cfg, hub, info, log=print):
        super().__init__(daemon=True)
        self.db = cfg["databaseURL"].rstrip("/")
        self.api_key = cfg["apiKey"]
        self.email, self.password = cfg["email"], cfg["password"]
        self.hub, self.info, self.log = hub, info, log
        self.token, self.refresh, self.token_exp, self.uid = None, None, 0.0, None
        self.pending_samples = []        # complete decision samples not yet uploaded
        self.last_sample_at = 0.0
        self.latest, self.status, self.dirty_status = None, None, False
        self.state = "starting"          # starting / ok / offline / auth-error
        self.last_error = None
        self.n_writes = 0
        self.stop = False

    # ---- auth ---------------------------------------------------------------------
    def sign_in(self):
        r = _http("POST", f"{AUTH_URL}?key={self.api_key}",
                  {"email": self.email, "password": self.password, "returnSecureToken": True})
        self.token, self.refresh, self.uid = r["idToken"], r["refreshToken"], r["localId"]
        self.token_exp = time.time() + int(r.get("expiresIn", 3600)) - 300

    def ensure_token(self):
        if self.token and time.time() < self.token_exp:
            return
        if self.refresh:
            try:
                r = _http("POST", f"{REFRESH_URL}?key={self.api_key}",
                          {"grant_type": "refresh_token", "refresh_token": self.refresh}, form=True)
                self.token, self.refresh = r["id_token"], r["refresh_token"]
                self.token_exp = time.time() + int(r.get("expires_in", 3600)) - 300
                return
            except Exception:
                self.refresh = None
        self.sign_in()

    # ---- writes -------------------------------------------------------------------
    def patch(self, updates):
        self.ensure_token()
        _http("PATCH", f"{self.db}/live.json?auth={urllib.parse.quote(self.token)}", updates)
        self.n_writes += 1

    @staticmethod
    def sample_key(packet):
        sid = packet["observation"].get("sampleId") or f"seq{packet.get('sequence')}"
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in sid)
        ms = int(time.time() * 1000)
        try:
            from datetime import datetime
            ms = int(datetime.fromisoformat(packet["timestamp"].replace("Z", "+00:00")).timestamp() * 1000)
        except Exception:
            pass
        return f"{ms}_{safe}"

    def set_state(self, state, err=None):
        if state != self.state:
            if state == "ok":
                self.log(f"[cloud] uploading to {self.db} (bridge account uid {self.uid})")
            elif state == "offline":
                self.log(f"[cloud] cannot reach Firebase ({err}). Local dashboard keeps working; retrying.")
            elif state == "auth-error":
                self.log(f"[cloud] Firebase sign-in or write refused: {err}. Check cloud_config.json and the database rules.")
        self.state, self.last_error = state, err

    def run(self):
        q, backlog, status = self.hub.subscribe(0)
        self.status, self.dirty_status = json.loads(status), True
        for kind, _eid, text in backlog:
            self._take(kind, text)
        last_write, first = 0.0, True
        backoff = 2.0
        while not self.stop:
            try:
                kind, _eid, text = q.get(timeout=0.25)
                self._take(kind, text)
                while True:                       # drain whatever else is queued
                    kind, _eid, text = q.get_nowait()
                    self._take(kind, text)
            except queue.Empty:
                pass
            now = time.time()
            if now - last_write < self.MIN_GAP_S:
                continue
            if not (self.latest or self.dirty_status or self.pending_samples or first):
                continue
            updates = {}
            if first:
                updates["bridge"] = dict(self.info, updatedAt=round(now, 3))
            if self.latest is not None:
                updates["latest"] = self.latest
            if self.dirty_status and self.status is not None:
                updates["status"] = self.status
            for key, pkt in self.pending_samples[:20]:
                updates[f"samples/{key}"] = pkt
            try:
                self.patch(updates)
                self.set_state("ok")
                first, backoff = False, 2.0
                self.latest, self.dirty_status = None, False
                self.pending_samples = self.pending_samples[20:]
                last_write = now
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:200]
                if e.code in (400, 401, 403):
                    self.token = None
                    self.set_state("auth-error", f"HTTP {e.code} {detail}")
                else:
                    self.set_state("offline", f"HTTP {e.code}")
                last_write = now + backoff
                backoff = min(backoff * 2, 60.0)
            except Exception as e:                 # no internet, DNS, timeout
                self.set_state("offline", type(e).__name__)
                last_write = now + backoff
                backoff = min(backoff * 2, 60.0)
        self.hub.unsubscribe(q)

    def _take(self, kind, text):
        if kind == "status":
            self.status, self.dirty_status = json.loads(text), True
        elif kind == "packet":
            pkt = json.loads(text)
            self.latest = pkt                      # only the newest refresh is kept
            # history: at most one stored decision sample per 30 s (v1.2.2 decides every second; storing
            # all of them would fill the free Firebase plan in about two weeks)
            if pkt.get("observation", {}).get("complete") and time.time() - self.last_sample_at >= SAMPLE_EVERY_S:
                self.last_sample_at = time.time()
                self.pending_samples.append((self.sample_key(pkt), pkt))
                self.pending_samples = self.pending_samples[-2000:]


def check_cloud(cfg, log=print):
    """--cloud-check: sign in, write a test value, read it back. Returns the bridge uid."""
    up = CloudUploader(cfg, hub=None, info={}, log=log)
    up.sign_in()
    log(f"[cloud] signed in as {cfg['email']} · uid {up.uid}")
    stamp = round(time.time(), 3)
    _http("PATCH", f"{up.db}/live.json?auth={urllib.parse.quote(up.token)}", {"check": {"at": stamp}})
    back = _http("GET", f"{up.db}/live/check.json")
    if not back or back.get("at") != stamp:
        raise RuntimeError("wrote a test value but could not read it back (check the read rule)")
    log("[cloud] write + public read OK")
    return up.uid


# --------------------------------------------------------------------------------------
def _km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2 +
         math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(a))


def openaq_nearby(key, lat, lon, radius_m=25000, max_stations=12, max_age_h=72):
    """Measured values from OpenAQ stations near (lat, lon)."""
    hdr = {"X-API-Key": key, "Accept": "application/json"}
    radius_m = int(min(max(radius_m, 1000), 25000))
    url = f"{OPENAQ_URL}/locations?coordinates={lat:.4f},{lon:.4f}&radius={radius_m}&limit=100"
    locs = (_http("GET", url, headers=hdr, timeout=15) or {}).get("results", [])
    now = time.time()
    cands = []
    for loc in locs:
        c = loc.get("coordinates") or {}
        if c.get("latitude") is None:
            continue
        last = ((loc.get("datetimeLast") or {}).get("utc"))
        try:
            from datetime import datetime
            age_h = (now - datetime.fromisoformat(last.replace("Z", "+00:00")).timestamp()) / 3600 if last else 1e9
        except Exception:
            age_h = 1e9
        if age_h > max_age_h:
            continue
        cands.append((_km(lat, lon, c["latitude"], c["longitude"]), loc))
    cands.sort(key=lambda t: t[0])
    out = []
    for dist, loc in cands[:max_stations]:
        sensors = {s["id"]: s.get("parameter", {}) for s in loc.get("sensors", [])}
        try:
            latest = (_http("GET", f"{OPENAQ_URL}/locations/{loc['id']}/latest", headers=hdr, timeout=15) or {}).get("results", [])
        except Exception:
            latest = []
        values = []
        for m in latest:
            p = sensors.get(m.get("sensorsId"), {})
            if m.get("value") is None or not p:
                continue
            values.append({"parameter": p.get("name"), "label": p.get("displayName") or p.get("name"),
                           "value": m["value"], "units": p.get("units"),
                           "datetime": (m.get("datetime") or {}).get("utc")})
        if not values:
            continue
        c = loc["coordinates"]
        out.append({"id": loc["id"], "name": loc.get("name") or f"Station {loc['id']}",
                    "latitude": c["latitude"], "longitude": c["longitude"], "distanceKm": round(dist, 2),
                    "provider": (loc.get("provider") or {}).get("name"),
                    "isMonitor": loc.get("isMonitor"), "updated": (loc.get("datetimeLast") or {}).get("utc"),
                    "values": values})
    return {"source": "OpenAQ", "kind": "measured", "center": [lat, lon], "radiusKm": radius_m / 1000,
            "stations": out, "fetchedAt": round(now, 3)}


def _num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


CPCB_SAMPLE_KEY = "579b464db66ec23bdd000001cdd3946e44ce4aad7209ff7b23ac571b"   # data.gov.in published sample key (10 rows/request)
_STATE_CACHE = {}


def _state_of(lat, lon):
    k = (round(lat, 1), round(lon, 1))
    if k not in _STATE_CACHE:
        url = os.environ.get("POLSO_GEOCODE_URL", "https://nominatim.openstreetmap.org/reverse") + \
            f"?format=jsonv2&zoom=5&lat={lat}&lon={lon}"
        a = (_http("GET", url, headers={"User-Agent": "PolSo-19 bridge", "Accept-Language": "en"}, timeout=15) or {}).get("address", {})
        _STATE_CACHE[k] = (a.get("state") or a.get("territory")) if a.get("country_code") == "in" else None
    return _STATE_CACHE[k]


def cpcb_nearby(key, lat, lon, radius_km=50, max_stations=15):
    """CPCB (India) real-time station readings near (lat, lon), via data.gov.in. Only the state the point is in
    is paged; with no key of your own the published sample key is used (10 rows per request)."""
    key = key or CPCB_SAMPLE_KEY
    state = _state_of(lat, lon)
    if not state:
        return {"source": "CPCB (data.gov.in)", "kind": "measured", "center": [lat, lon], "radiusKm": radius_km,
                "stations": [], "note": "CPCB covers India only", "fetchedAt": round(time.time(), 3)}
    base = f"{CPCB_URL}?api-key={urllib.parse.quote(key)}&format=json&filters%5Bstate%5D={urllib.parse.quote(state)}"
    def get(url):                     # data.gov.in is slow and sometimes drops a request: long timeout, one retry
        for attempt in (1, 2, 3, 4):
            try:
                return _http("GET", url, timeout=45) or {}
            except urllib.error.HTTPError as e:   # 429: the shared sample key is rate-limited, back off
                if e.code != 429 or attempt == 4:
                    raise
                time.sleep(1.5 * attempt)
            except Exception:
                if attempt >= 2:
                    raise
    first = get(f"{base}&limit=1000&offset=0")
    recs = first.get("records", [])
    total, step = int(first.get("total") or len(recs)), max(1, int(first.get("limit") or len(recs) or 10))
    offset = len(recs)
    while offset < min(total, 1500):
        recs += get(f"{base}&limit={step}&offset={offset}").get("records", [])
        offset += step
    stations = {}
    for r in recs:
        slat, slon = _num(r.get("latitude")), _num(r.get("longitude"))
        if slat is None or slon is None:
            continue
        st = stations.setdefault(r.get("station"), {
            "name": r.get("station"), "city": r.get("city"), "state": r.get("state"),
            "latitude": slat, "longitude": slon, "updated": r.get("last_update"), "values": []})
        avg = _num(r.get("avg_value", r.get("pollutant_avg")))
        if avg is None or any(v["parameter"] == r.get("pollutant_id") for v in st["values"]):
            continue
        st["values"].append({"parameter": r.get("pollutant_id"), "label": r.get("pollutant_id"), "value": avg,
                             "min": _num(r.get("min_value", r.get("pollutant_min"))),
                             "max": _num(r.get("max_value", r.get("pollutant_max")))})
    out = []
    for st in stations.values():
        d = _km(lat, lon, st["latitude"], st["longitude"])
        if d <= radius_km and st["values"]:
            out.append(dict(st, distanceKm=round(d, 2)))
    out.sort(key=lambda s: s["distanceKm"])
    return {"source": "CPCB (data.gov.in)", "kind": "measured", "state": state, "center": [lat, lon], "radiusKm": radius_km,
            "stations": out[:max_stations], "fetchedAt": round(time.time(), 3)}
