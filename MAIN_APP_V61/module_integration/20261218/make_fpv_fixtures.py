# Makes the two synthetic FPV fixtures used by golden/diy/check_d.py scene d7 (2026-12-18, from the change log of that day).
# They are NOT in drone.patch / drone_tests.patch (testdata/ is excluded; ~9.8 MB each). Run with the diy_decoder venv:
#   python3 make_fpv_fixtures.py <coordinated-wideband>/testdata/dronedet/synthetic
# dronedet's txsim video.py is used as is (not changed). sha256 of the files made on 2026-12-18: SHA256_fixtures.txt (txsim output may
# differ between runs if it uses random noise: compare the detections, not the bytes).
import sys, json, os
sys.path.insert(0, os.path.expanduser("~/Music/diy_decoder/tools/txsim"))
import video
out = sys.argv[1]
for name, mhz, desc in [("video_l3", 5436, "analog PAL FM video at 5436 MHz (L3, low race band), -40 dBFS"),
                        ("video_g5", 1240, "analog PAL FM video at 1240 MHz (1.2 GHz plan, channel 5), -40 dBFS")]:
    em = [dict(kind="analog", freq_mhz=mhz, level_dbfs=-40)]
    paths = video.render_steps(em, out, name, duration=0.08, rate=30.72e6, centres=[mhz * 1e6])
    for p in paths:
        m = json.load(open(p))
        m["global"]["core:description"] = name + ": " + desc + "; made by coordinated-wideband with dronedet's txsim video.py"
        json.dump(m, open(p, "w"), indent=1)
        print(p)
