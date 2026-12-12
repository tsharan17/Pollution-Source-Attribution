"""Extra cases suggested by the first results: a 'visor' inlet (roof + drip lip, no louvers,
no side cheeks), which in plan view is identical to the exposed inlet."""
import time
import run
for side in ("front", "behind"):
    cid = f"side_visor_U4_{side}"
    t = time.time()
    r = run.run_case(cid, "side", "side_hooded", dict(louver_deg=0.0), 0, 4.0, mirror=(side == "behind"),
                     nx=400, ny=320, centre=(260.0, 320.0))
    print(cid, round(time.time() - t), r.get("aspiration"), r.get("reingest_probe"), flush=True)
