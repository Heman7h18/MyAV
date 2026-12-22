2026-12-18 drone module (final_drone_v1.zip, coordinated-wideband git 14d03db) + MAIN_APP integration (= 20261217) + the drone / RF monitor
changes of 17-18 Dec (HemP): full FPV video survey 5.3-5.96 GHz + 1.2 GHz on the one X310 (option A), new DIY band "1.2G" with stable
1.2 GHz names, FPV follow-up (src/drones/fpv_followup.hpp), Drones page Expand window, fpv option in golden_scanner / coordinated_live_check.
Source of those changes: coordinated-wideband working tree on top of 14d03db (uncommitted there); only the files of the 18 Dec change log were
taken (NOT docs/ENCRYPTED_DRONEID_AND_MICRODOPPLER_PLAN.md, lora_fingerprints.ndjson, tools/microdoppler/). Details: ORIGIN_drone.txt.
Supersedes 20261217/drone.patch.

Files
  drone.patch            src / tools / docs / CMake / run + build scripts / df_request / tests_main_app vs the zip (same diff -ruN
                         excludes as 20261217: build, data, third_party, golden, tests, testdata, *.bak*, *.log ...). The "---" paths
                         name the pristine copy on the module PC (~/module_drops_20261215/drone/coordinated-wideband, = 14d03db).
  drone_tests.patch      tests/test_diy_monitor.cpp, tests/test_coordinated_panel.cpp, golden/diy/check_d.py (excluded from drone.patch)
                         + (2026-12-19) tests/test_scanner_wifi_lane.cpp, tests/test_scanner_coordinated.cpp updated for E1
  make_fpv_fixtures.py   makes the 2 synthetic fixtures of check_d scene d7 (testdata/dronedet/synthetic/video_l3_5436.00 and
                         video_g5_1240.00, ~9.8 MB each, not in git); SHA256_fixtures.txt = the 18 Dec files
  ORIGIN_drone.txt       = drone/ORIGIN.txt after the patch

Rebuild on a fresh zip: copy coordinated-wideband to <dir>/drone, then in <dir>:
  patch -p0 --dry-run < drone.patch && patch -p0 < drone.patch
  patch -p0 < drone_tests.patch          (optional: tests)
  drone/build_this_pc.sh
Then restart the drone module. The core side of the same change (lane 0 plan: "FPV 1.2 GHz 1220.0", "FPV 5.5 GHz 5527.0") is in
MAIN_APP_V61 cpp/src/common/plan.cpp (+ tests/test_plan_golden.cpp): core rebuild + restart. air_gain.csv (runtime, not in git) has no
row for the two new bands yet -> they run at --gain 25 until one is added after the 1.2 GHz antenna / front-end check.

Verified 2026-12-18 (on the work PC, offline; NOT on the module PC, NOT on hardware)
  - fresh 14d03db + drone.patch + drone_tests.patch: 0 failed hunks, no fuzz, no offsets; tree == the merged tree (the 2 fixtures aside).
    Merge itself: every hunk of 20261217/drone.patch applied exactly on top of the FPV files (line offsets only, no fuzz).
  - Build with DRONE_BUFFER_INPUT=ON (the MAIN_APP build): rf_monitor_gui, drone_native_worker, rfmon_drone_turbo, lightbridge_worker,
    diy_worker, test_diy_monitor, test_diy_state built; tests diy_monitor + diy_state PASS. The UHD-using tools / tests
    (golden_scanner, coordinated_live_check, test_coordinated_panel, test_fpv_lock, test_scanner_*) do not link there (uhd:: undefined:
    UHD is compiled out; same as 20261217) -> built with DRONE_BUFFER_INPUT=OFF:
    diy_monitor, diy_state, coordinated_panel (incl. the Expand window checks), fpv_lock PASS;
    golden/diy/check_d.py --rate 50 (RFMON_DIY_DATA = the full testdata/dronedet): d1-d7 ALL PASS, d7 = video_l3 + video_g5 decoded + rows.
  - scanner_wifi_lane (9 x observer_gets_completed_capture) and scanner_coordinated ("Acquisition never waits for analysis", 0.50 s)
    FAIL -- the SAME failures with 20261217/drone.patch alone (no FPV change); the FPV tree alone passes both. Cause = the 12-17 MAIN_APP
    scanner change (E1: observers get a visit's IQ before the Wi-Fi work + lane-dropped visits); those tests were not updated for it.

Updated 2026-12-19 (HemP: "Update both tests"; tests only, src unchanged; appended to drone_tests.patch)
  - test_scanner_wifi_lane: "observer_gets_completed_capture" (record.processed) -> "observer_gets_whole_capture_before_wifi_work":
    !iq.empty() && samples_received == iq.size() && !processed (= E1's order: the observer runs before process_step_captures).
  - test_scanner_coordinated: the 500 ms observer sleep now only on the Wi-Fi lane thread (= slow Wi-Fi analysis); an observer call on
    the acquisition thread (FakeRadio records its thread) = a lane-dropped visit, counted, not slept (the real observers only queue it).
    New check "Dropped visits still reach the IQ observer (E1)": coordinated_status().observed_dropped and those calls both > 0.
  - Result (DRONE_BUFFER_INPUT=OFF build): scanner_wifi_lane 640 PASS / 0 FAIL, scanner_coordinated ALL PASSED, 3 runs each
    (3 dropped, 3 counted, 3 observer calls; worst capture gap 0.00002-0.00004 s).
  - Controls: early observer call off -> wifi_lane 9 x FAIL (new name); dropped-visit call off -> coordinated FAIL on the new check
    (0 / 0); observer also sleeping on the acquisition thread -> FAIL "Acquisition never waits" 0.50 s. So the gap check still catches
    a stall, it just no longer counts the dropped-visit hand-off as one. NOT measured: how long the real observers take on the
    acquisition thread (each copies the capture into its own queue) -> next live run.
  - fresh 14d03db + drone.patch + new drone_tests.patch: 0 failed hunks, no fuzz, no offsets; tree == the merged tree (run outputs aside).

Adopted 2026-12-21 on the 2945 PC (HemP: "integrate all the changes"; source: Sudeep Hiremath, github.com/subeep/MyAV c793122 on top of 5c49664):
  - modules/drone: the 14 files of drone.patch that differ from the 20261217 state copied in (diff of the live module vs fresh 14d03db + drone.patch = nothing);
    drone_tests.patch applied (0 failed hunks); backups *.bak_pre_fpvsurvey_20261221.
  - core: cpp/src/common/plan.cpp + cpp/tests/test_plan_golden.cpp as in the commit (plan_matches_python PASS, 13 looks / 3458 ms).
  - cpp/runtime/air_gain.csv (live file): + "0,FPV 5.5 GHz 5527.0,55" (the survey windows had 55 dB from their nearest band); no row for 1.2 GHz (25 dB) until the
    1.2 GHz antenna / front end is checked. A row for a band missing in the core's plan is refused at start: an older core binary refuses this file.
