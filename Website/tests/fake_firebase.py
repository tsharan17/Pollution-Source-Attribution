"""Fake Firebase (auth + Realtime DB REST incl. SSE) + fake OpenAQ / data.gov.in for tests."""
import json, sys, threading, time, queue
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs

DB = {}
LOCK = threading.Lock()
LISTENERS = []           # (path, queue)
UID, TOKEN = "bridgeUID123", "tok-1"
STATS = {"patch": 0, "denied": 0}

def get(path):
    node = DB
    for k in [p for p in path.split("/") if p]:
        if not isinstance(node, dict) or k not in node: return None
        node = node[k]
    return node

def set_at(path, val):
    keys = [p for p in path.split("/") if p]
    node = DB
    for k in keys[:-1]: node = node.setdefault(k, {})
    if val is None: node.pop(keys[-1], None)
    else: node[keys[-1]] = val

NOW = time.time()
OA_LOCS = {"results": [
  {"id": 1, "name": "Near Station", "coordinates": {"latitude": 17.45, "longitude": 78.35}, "datetimeLast": {"utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW-1800))},
   "provider": {"id": 1, "name": "CPCB"}, "isMonitor": True,
   "sensors": [{"id": 11, "name": "pm25 µg/m³", "parameter": {"id": 2, "name": "pm25", "units": "µg/m³", "displayName": "PM2.5"}},
               {"id": 12, "name": "no2 µg/m³", "parameter": {"id": 7, "name": "no2", "units": "µg/m³", "displayName": "NO₂"}}]},
  {"id": 2, "name": "Stale Station", "coordinates": {"latitude": 17.40, "longitude": 78.30}, "datetimeLast": {"utc": "2020-01-01T00:00:00Z"}, "sensors": []}]}
OA_LATEST = {"results": [{"datetime": {"utc": "x"}, "value": 42.5, "sensorsId": 11, "locationsId": 1, "coordinates": {}},
                         {"datetime": {"utc": "x"}, "value": 18.0, "sensorsId": 12, "locationsId": 1, "coordinates": {}}]}
CPCB = {"records": [
  {"country": "India", "state": "Telangana", "city": "Warangal", "station": "Warangal filler 0", "last_update": "12-12-2026 10:00:00", "latitude": "17.97", "longitude": "79.59", "pollutant_id": "P0", "min_value": "1", "max_value": "2", "avg_value": "1"},
  {"country": "India", "state": "Telangana", "city": "Warangal", "station": "Warangal filler 1", "last_update": "12-12-2026 10:00:00", "latitude": "17.97", "longitude": "79.59", "pollutant_id": "P1", "min_value": "1", "max_value": "2", "avg_value": "1"},
  {"country": "India", "state": "Telangana", "city": "Warangal", "station": "Warangal filler 2", "last_update": "12-12-2026 10:00:00", "latitude": "17.97", "longitude": "79.59", "pollutant_id": "P2", "min_value": "1", "max_value": "2", "avg_value": "1"},
  {"country": "India", "state": "Telangana", "city": "Warangal", "station": "Warangal filler 3", "last_update": "12-12-2026 10:00:00", "latitude": "17.97", "longitude": "79.59", "pollutant_id": "P3", "min_value": "1", "max_value": "2", "avg_value": "1"},
  {"country": "India", "state": "Telangana", "city": "Warangal", "station": "Warangal filler 4", "last_update": "12-12-2026 10:00:00", "latitude": "17.97", "longitude": "79.59", "pollutant_id": "P4", "min_value": "1", "max_value": "2", "avg_value": "1"},
  {"country": "India", "state": "Telangana", "city": "Warangal", "station": "Warangal filler 5", "last_update": "12-12-2026 10:00:00", "latitude": "17.97", "longitude": "79.59", "pollutant_id": "P5", "min_value": "1", "max_value": "2", "avg_value": "1"},
  {"country": "India", "state": "Telangana", "city": "Warangal", "station": "Warangal filler 6", "last_update": "12-12-2026 10:00:00", "latitude": "17.97", "longitude": "79.59", "pollutant_id": "P6", "min_value": "1", "max_value": "2", "avg_value": "1"},
  {"country": "India", "state": "Telangana", "city": "Warangal", "station": "Warangal filler 7", "last_update": "12-12-2026 10:00:00", "latitude": "17.97", "longitude": "79.59", "pollutant_id": "P7", "min_value": "1", "max_value": "2", "avg_value": "1"},
  {"country": "India", "state": "Telangana", "city": "Warangal", "station": "Warangal filler 8", "last_update": "12-12-2026 10:00:00", "latitude": "17.97", "longitude": "79.59", "pollutant_id": "P8", "min_value": "1", "max_value": "2", "avg_value": "1"},
  {"country": "India", "state": "Telangana", "city": "Warangal", "station": "Warangal filler 9", "last_update": "12-12-2026 10:00:00", "latitude": "17.97", "longitude": "79.59", "pollutant_id": "P9", "min_value": "1", "max_value": "2", "avg_value": "1"},
  {"country": "India", "state": "Telangana", "city": "Warangal", "station": "Warangal filler 10", "last_update": "12-12-2026 10:00:00", "latitude": "17.97", "longitude": "79.59", "pollutant_id": "P10", "min_value": "1", "max_value": "2", "avg_value": "1"},
  {"country": "India", "state": "Telangana", "city": "Hyderabad", "station": "ICRISAT Patancheru, Hyderabad - TSPCB", "last_update": "12-12-2026 10:00:00", "latitude": "17.5184", "longitude": "78.2788", "pollutant_id": "PM2.5", "min_value": "30", "max_value": "88", "avg_value": "55"},
  {"country": "India", "state": "Telangana", "city": "Hyderabad", "station": "ICRISAT Patancheru, Hyderabad - TSPCB", "last_update": "12-12-2026 10:00:00", "latitude": "17.5184", "longitude": "78.2788", "pollutant_id": "NO2", "min_value": "5", "max_value": "20", "avg_value": "NA"},
  {"country": "India", "state": "Delhi", "city": "Delhi", "station": "Far away", "last_update": "12-12-2026 10:00:00", "latitude": "28.6", "longitude": "77.2", "pollutant_id": "PM2.5", "min_value": "200", "max_value": "300", "avg_value": "250"}]}

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
    def js(self, obj, code=200):
        b = json.dumps(obj).encode(); self.send_response(code); self.cors()
        self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def body(self):
        n = int(self.headers.get("Content-Length") or 0); return self.rfile.read(n)
    def do_OPTIONS(self):
        self.send_response(204); self.cors(); self.send_header("Access-Control-Allow-Headers", "*"); self.send_header("Content-Length", "0"); self.end_headers()
    def do_POST(self):
        u = urlsplit(self.path)
        if u.path == "/auth":
            d = json.loads(self.body())
            if d.get("password") != "pw": return self.js({"error": {"message": "INVALID_PASSWORD"}}, 400)
            return self.js({"idToken": TOKEN, "refreshToken": "r1", "localId": UID, "expiresIn": "3600"})
        if u.path == "/refresh":
            self.body(); return self.js({"id_token": TOKEN, "refresh_token": "r1", "expires_in": "3600"})
        self.js({}, 404)
    def do_PATCH(self):
        u = urlsplit(self.path); qs = parse_qs(u.query)
        data = json.loads(self.body())
        if qs.get("auth", [""])[0] != TOKEN:
            STATS["denied"] += 1; return self.js({"error": "Permission denied"}, 401)
        base = u.path[:-5] if u.path.endswith(".json") else u.path
        with LOCK:
            for k, v in data.items(): set_at(base + "/" + k, v)
            STATS["patch"] += 1
            for p, q in list(LISTENERS):
                if (base + "/").startswith(p + "/") or p.startswith(base + "/"):
                    q.put(get(p))
        self.js(data)
    def do_GET(self):
        u = urlsplit(self.path); qs = parse_qs(u.query)
        if u.path.startswith("/oa/locations/"): return self.js(OA_LATEST)
        if u.path == "/oa/locations": return self.js(OA_LOCS)
        if u.path == "/geo": return self.js({"address": {"state": "Telangana", "country_code": "in"}})
        if u.path == "/cpcb":   # behaves like data.gov.in with the sample key: at most 10 rows per request
            off, lim = int(qs.get("offset", ["0"])[0]), min(10, int(qs.get("limit", ["10"])[0]))
            recs = CPCB["records"]
            return self.js({"total": len(recs), "count": len(recs[off:off + lim]), "limit": str(lim), "records": recs[off:off + lim]})
        if u.path == "/stats": return self.js(dict(STATS, db=DB))
        path = u.path[:-5] if u.path.endswith(".json") else u.path
        if "text/event-stream" in (self.headers.get("Accept") or ""):
            q = queue.Queue()
            with LOCK: LISTENERS.append((path, q)); val = get(path)
            self.send_response(200); self.cors(); self.send_header("Content-Type", "text/event-stream"); self.send_header("Cache-Control", "no-cache"); self.end_headers()
            self.protocol_version = "HTTP/1.0"
            try:
                self.wfile.write(f"event: put\ndata: {json.dumps({'path': '/', 'data': val})}\n\n".encode()); self.wfile.flush()
                while True:
                    try: v = q.get(timeout=10)
                    except queue.Empty:
                        self.wfile.write(b"event: keep-alive\ndata: null\n\n"); self.wfile.flush(); continue
                    self.wfile.write(f"event: put\ndata: {json.dumps({'path': '/', 'data': v})}\n\n".encode()); self.wfile.flush()
            except Exception: pass
            finally:
                with LOCK: LISTENERS[:] = [x for x in LISTENERS if x[1] is not q]
            return
        val = get(path)
        if isinstance(val, dict) and "limitToLast" in qs:
            keys = sorted(val)[-int(qs["limitToLast"][0]):]; val = {k: val[k] for k in keys}
        self.js(val)

class S(ThreadingHTTPServer): daemon_threads = True
if __name__ == "__main__":
    port = int(sys.argv[1]); print("fake firebase on", port, flush=True)
    S(("127.0.0.1", port), H).serve_forever()
