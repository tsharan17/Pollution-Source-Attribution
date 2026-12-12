"""Tests for polso_bridge.py (run:  python tests_bridge.py)"""
import json, unittest
import polso_bridge as b

def d(ms, step=0, pm25=40, valid=1, pms_good=50, age=300):
    return f"D,{ms},{step},150,{120000 + step},{valid},2950,4800,95000,{pm25//2},{pm25},{pm25+10},0,0,0,1,1,1,1,0,0,{age},{pms_good},0,900,1200,1"

class T(unittest.TestCase):
    def setUp(self):
        self.hub = b.Hub(); self.tr = b.Translator(self.hub, "X")
    def last(self):
        return json.loads(self.hub.packets[-1][1])
    def window(self, n=30, **kw):
        for i in range(n): self.tr.feed(d(1000 + i * 1000, i % 10, **kw), now=1000.0 + i)
    def test_parse_d_rejects_garbage(self):
        self.assertIsNone(b.parse_d("D,1,2,3")); self.assertIsNone(b.parse_d("hello")); self.assertIsNotNone(b.parse_d(d(1)))
    def test_decision_packet(self):
        self.window()
        self.tr.feed("[t=61s] SOURCE: BIOMASS 91% | shares dust 5% comb 90% diesel 5% | PM2.5 41.0 (38.0-44.0) | 10-min: BIOMASS", now=1031.0)
        p = self.last()
        self.assertEqual(p["attribution"]["category"], "biomass_burning"); self.assertAlmostEqual(p["attribution"]["confidence"], 0.91)
        self.assertTrue(p["observation"]["complete"]); self.assertEqual(p["pm"]["pm25UgM3"], 40.0)
        self.assertEqual(p["provenance"], "LIVE_MEASURED"); self.assertFalse(p["gps"]["fixValid"])
    def test_labels(self):
        for lab, cat in (("OTHERS", "others"), ("CLEAN", "background"), ("VEHICLE", "vehicle_exhaust"), ("DUST", "dust"), ("UNKNOWN", "unknown"), ("UNCERTAIN", "uncertain")):
            self.window(5); self.tr.feed(f"[t=9s] SOURCE: {lab}", now=2000.0)
            self.assertEqual(self.last()["attribution"]["category"], cat)
    def test_no_pms_data_is_not_a_sample(self):
        self.window(10, pms_good=0)
        self.tr.feed("[t=9s] SOURCE: DUST 90%", now=2000.0)
        p = self.last(); self.assertFalse(p["observation"]["complete"]); self.assertIsNone(p["pm"]["pm25UgM3"]); self.assertEqual(p["health"]["pms7003"], "fault")
    def test_warmup_and_fault_are_not_samples(self):
        self.window(5); self.tr.feed("[t=9s] WARMING", now=2000.0)
        p = self.last(); self.assertEqual(p["attribution"]["category"], "warmup"); self.assertFalse(p["observation"]["complete"])
        self.tr.feed("[t=9s] SENSOR-FAULT", now=2001.0); self.assertEqual(self.last()["attribution"]["category"], "fault")
    def test_restart_changes_boot_and_sequence(self):
        self.window(5); first = self.tr.boot_id
        self.tr.feed(d(500), now=3000.0)
        self.assertNotEqual(first, self.tr.boot_id)
    def test_site_position_only_when_given(self):
        tr = b.Translator(self.hub, "X", site=(17.385, 78.4867))
        for i in range(5): tr.feed(d(1000 + i * 1000), now=1000.0 + i)
        tr.feed("[t=9s] SOURCE: CLEAN 99%", now=2000.0)
        g = self.last()["gps"]; self.assertTrue(g["fixValid"]); self.assertEqual(g["fixStatus"], "unknown"); self.assertEqual(g["latitudeDeg"], 17.385)
    def test_replay_is_never_called_live(self):
        tr = b.Translator(self.hub, "X", replay=True)
        for i in range(5): tr.feed(d(1000 + i * 1000), now=1000.0 + i)
        tr.feed("[t=9s] SOURCE: CLEAN 99%", now=2000.0)
        self.assertEqual(self.last()["provenance"], "TEST_FIXTURE")
    def test_timestamp_prefix_is_stripped(self):
        self.window(5); self.tr.feed("2026-12-08T22:32:02.672 [t=9s] SOURCE: DUST 100%", now=2000.0)
        self.assertEqual(self.last()["attribution"]["category"], "dust")
    def test_mq_block_and_5s_interval(self):
        self.tr.feed(">> baseline learned (MQ clean 1000 mV). phase 3/3 RUNNING: a decision every 5 s (first one after 60 s)", now=900.0)
        self.assertEqual(self.tr.decision_s, 5); self.assertEqual(self.hub.status["every_s"], 5)
        self.window(); self.tr.feed("[t=61s] SOURCE: DUST 80%", now=1031.0)
        p = self.last()
        self.assertEqual(p["mq"]["outputMv"], 1200.0); self.assertEqual(p["mq"]["cleanAirMv"], 1000.0)
        self.assertAlmostEqual(p["mq"]["ratioToCleanAir"], 1.2); self.assertEqual(p["health"]["mq"], "ok"); self.assertEqual(p["mq"]["phase"], "running")
    def test_mq_missing_is_fault_not_invented(self):
        for i in range(5): self.tr.feed(d(1000 + i * 1000).rsplit(",", 1)[0] + ",0", now=1000.0 + i)   # mq_ok = 0
        self.tr.feed("[t=9s] SOURCE: CLEAN 99%", now=2000.0)
        p = self.last(); self.assertIsNone(p["mq"]["outputMv"]); self.assertEqual(p["mq"]["status"], "fault")
    def test_warming_status_has_progress(self):
        self.tr.feed(">> WARMING 60/180 s", now=10.0)
        st = self.hub.status; self.assertEqual((st["state"], st["done"], st["total"]), ("warming", 60, 180)); self.assertIn("at", st)
    def test_laptop_location_windows_and_browser(self):
        loc = b.Locator(use_laptop=True)
        self.assertIsNone(loc.current())
        loc.parse_windows("DENIED"); self.assertIn("denied", loc.os_state); self.assertIsNone(loc.current())
        loc.parse_windows("OK 17.3850 78.4867 65", now=100.0)
        c = loc.current(now=110.0); self.assertEqual((c["lat"], c["lon"], c["acc"], c["source"]), (17.385, 78.4867, 65.0, "laptop_os"))
        loc.set_browser(17.4, 78.5, 20.0, now=105.0)                      # better accuracy wins
        self.assertEqual(loc.current(now=110.0)["source"], "laptop_browser")
        self.assertIsNone(loc.current(now=105.0 + 31 * 60))              # older than 30 min: not used
        loc.parse_windows("OK 0 0 10", now=200.0); self.assertEqual(loc.os_pos["lat"], 17.385)   # 0,0 is never accepted
    def test_packet_carries_laptop_position(self):
        loc = b.Locator(use_laptop=True); loc.set_browser(17.4, 78.5, 25.0, now=1000.0)
        tr = b.Translator(self.hub, "X", locator=loc)
        for i in range(5): tr.feed(d(1000 + i * 1000), now=1000.0 + i)
        tr.feed("[t=9s] SOURCE: CLEAN 99%", now=1010.0)
        g = self.last()["gps"]
        self.assertTrue(g["fixValid"]); self.assertEqual(g["fixStatus"], "unknown"); self.assertEqual(g["source"], "laptop_browser")
        self.assertEqual(g["horizontalAccuracyM"], 25.0); self.assertEqual(self.last()["health"]["gps"], "unknown")
    def test_replay_never_gets_laptop_position(self):
        loc = b.Locator(use_laptop=False); self.assertFalse(loc.set_browser(17.4, 78.5, 25.0)); self.assertIsNone(loc.current())

if __name__ == "__main__":
    unittest.main(verbosity=1)
