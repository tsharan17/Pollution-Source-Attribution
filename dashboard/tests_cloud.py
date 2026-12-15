"""Tests for polso_cloud.py against a fake Firebase / OpenAQ / data.gov.in (tests/fake_firebase.py)."""
import json, os, socket, subprocess, sys, time, unittest, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, "tests", "fake_firebase.py")

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

PORT = free_port()
BASE = f"http://127.0.0.1:{PORT}"
os.environ.update(POLSO_AUTH_URL=f"{BASE}/auth", POLSO_REFRESH_URL=f"{BASE}/refresh",
                  POLSO_OPENAQ_URL=f"{BASE}/oa", POLSO_CPCB_URL=f"{BASE}/cpcb", POLSO_GEOCODE_URL=f"{BASE}/geo")
sys.path.insert(0, HERE)
import polso_cloud
import polso_bridge

CFG = {"databaseURL": BASE, "apiKey": "k", "email": "bridge@x", "password": "pw"}

def stats():
    return json.loads(urllib.request.urlopen(f"{BASE}/stats").read())

def packet(seq, complete=False, sid=None):
    return {"schemaVersion": 1, "deviceId": "D", "bootId": "B1", "sequence": seq, "timestamp": "2026-12-12T06:00:%02dZ" % seq,
            "observation": {"complete": complete, "sampleId": sid}, "pm": {"pm25UgM3": 10.0 + seq}}

class CloudTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = subprocess.Popen([sys.executable, "-I", FAKE, str(PORT)], stdout=subprocess.PIPE)
        cls.proc.stdout.readline()

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()

    def test_1_check(self):
        self.assertEqual(polso_cloud.check_cloud(CFG, log=lambda m: None), "bridgeUID123")

    def test_2_uploader_mirrors_latest_status_samples(self):
        hub = polso_bridge.Hub()
        up = polso_cloud.CloudUploader(CFG, hub, {"mode": "serial"}, log=lambda m: None)
        up.start()
        time.sleep(0.3)
        hub.publish_status("running", "VEHICLE 80%", phase="running")
        for i in range(1, 6):                      # five 1 s refreshes in a burst: only the newest is sent
            hub.publish_packet(packet(i))
        hub.publish_packet(packet(6, True, "BOOT-1-t65"))
        hub.publish_packet(packet(7))
        time.sleep(2.5)
        up.stop = True
        db = stats()["db"]["live"]
        self.assertEqual(db["latest"]["sequence"], 7)
        self.assertEqual(db["status"]["state"], "running")
        self.assertEqual(db["bridge"]["mode"], "serial")
        self.assertEqual(len(db["samples"]), 1)
        key, val = next(iter(db["samples"].items()))
        self.assertTrue(key.endswith("_BOOT-1-t65"))
        self.assertEqual(val["sequence"], 6)
        self.assertEqual(up.state, "ok")
        self.assertLess(up.n_writes, 6)            # coalesced, about one write per second

    def test_3_bad_password_is_reported(self):
        hub = polso_bridge.Hub()
        up = polso_cloud.CloudUploader(dict(CFG, password="nope"), hub, {}, log=lambda m: None)
        up.start(); hub.publish_packet(packet(1)); time.sleep(1.5); up.stop = True
        self.assertEqual(up.state, "auth-error")

    def test_4_offline_does_not_block(self):
        hub = polso_bridge.Hub()
        up = polso_cloud.CloudUploader(dict(CFG, databaseURL=f"http://127.0.0.1:{free_port()}"), hub, {}, log=lambda m: None)
        up.start()
        t0 = time.time()
        for i in range(1, 50): hub.publish_packet(packet(i, i % 10 == 0, f"s{i}"))
        self.assertLess(time.time() - t0, 0.5)     # the bridge never waits for the network
        time.sleep(1.5); up.stop = True
        self.assertEqual(up.state, "offline")
        self.assertEqual(len(up.pending_samples), 1)   # kept for later; at most one per 30 s (1 s decisions)

    def test_4b_sample_throttle_off(self):
        old, polso_cloud.SAMPLE_EVERY_S = polso_cloud.SAMPLE_EVERY_S, 0
        try:
            hub = polso_bridge.Hub()
            up = polso_cloud.CloudUploader(dict(CFG, databaseURL=f"http://127.0.0.1:{free_port()}"), hub, {}, log=lambda m: None)
            up.start()
            for i in range(1, 50): hub.publish_packet(packet(i, i % 10 == 0, f"s{i}"))
            time.sleep(1.5); up.stop = True
            self.assertEqual(len(up.pending_samples), 4)   # every decision sample kept when not throttled
        finally:
            polso_cloud.SAMPLE_EVERY_S = old

    def test_5_openaq_nearby(self):
        r = polso_cloud.openaq_nearby("key", 17.44, 78.35)
        self.assertEqual([s["name"] for s in r["stations"]], ["Near Station"])   # stale station dropped
        vals = {v["parameter"]: v["value"] for v in r["stations"][0]["values"]}
        self.assertEqual(vals, {"pm25": 42.5, "no2": 18.0})
        self.assertLess(r["stations"][0]["distanceKm"], 2)

    def test_6_cpcb_nearby(self):
        r = polso_cloud.cpcb_nearby(None, 17.44, 78.35)                           # no key: sample key, 10 rows a page
        self.assertEqual(r["state"], "Telangana")
        self.assertEqual(len(r["stations"]), 1)                                    # Warangal + Delhi are out of range; ICRISAT is on page 2
        st = r["stations"][0]
        self.assertEqual(st["values"], [{"parameter": "PM2.5", "label": "PM2.5", "value": 55.0, "min": 30.0, "max": 88.0}])  # NA dropped

    def test_7_bridge_routes(self):
        H = polso_bridge.make_handler(polso_bridge.Hub(), {}, polso_bridge.Locator(fixed=None, use_laptop=False), {"openaqApiKey": "k"})
        srv = polso_bridge.Server(("127.0.0.1", 0), H)
        import threading; threading.Thread(target=srv.serve_forever, daemon=True).start()
        p = srv.server_address[1]
        ok = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{p}/api/openaq?lat=17.44&lon=78.35").read())
        self.assertEqual(len(ok["stations"]), 1)
        cp = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{p}/api/cpcb?lat=17.44&lon=78.35").read())
        self.assertEqual(len(cp["stations"]), 1)                                   # works without a data.gov.in key
        srv.shutdown()

if __name__ == "__main__":
    unittest.main(verbosity=1)
