module_integration/20261222 -- shankar's "2nd cuts" (DF priority + AGC) integrated into MAIN_APP_V61, plus the drone 'C' byte
==========================================================================================================================

Source of the core / DF / AGC work (applied in-tree, committed in MAIN_APP_V61, not repeated here):
  https://github.com/shankarjatti/hemanthparty-  commit 88c8eed  (clone: ~/ext_repos/hemanthparty-)
  patches/DF_plan_20261221.patch, patches/AGC_pipeline_20261221.patch (both applied to c0fd235 + the uncommitted 12-21 FPV
  survey work: 0 offsets, 0 fuzz), AGC/agc_core = AGC_shared/agc-cpp/agc_core (same zip as ~/Downloads/agc-cpp.zip, sha256 ef46fdac...).

Decisions (HemP, 2026-12-22):
  - DF sources: shankar's plan, drone + GNSS + IMSI only (df_gate --allow 1,4,7; terrestrial / radar refused).
  - Drone cycle byte: added to OUR drone module now (this folder): DF "every 5 drone cycles" works without waiting for the drone team.
  - AGC measured compensation table (bench RF1 RX1, --rx-chan 2) = LANE 2, not lane 3 (host lane map: lane l = Radio_<l/2> port l%2,
    so RF1 RX1 = Radio_1 port 0 = lane 2). agc_service default --comp-is-lane 2, run_all passes it too; AGC README + test E2 follow.
  - AGC start: left OFF by default (AGC=1 ./run_all.sh start), Claude's call (HemP: "u take the call"): the FPGA RFFE register is not
    there yet, so the core cannot set the LNA / DCA words, sends the AGC no measurement and only applies the AGC's LOOKUP 2945 gain
    (24-51 dB = the compensation) in place of air_gain.csv's tuned per-band gains. Turn it on when the FPGA register is in.

drone_cyclebyte.patch (apply after 20261218/drone.patch, from modules/drone: patch -p1 < drone_cyclebyte.patch):
  - sdr_capture.hpp: CaptureDevice::cycle_done() (no-op by default)
  - buffer_capture.{hpp,cpp}: BufferCapture::cycle_done() sends one 'C' (CYCLE_DONE) on the lane 0 buffer link (live link only)
  - scanner.cpp: run_coordinated calls sdr_->cycle_done() after every coordinated cycle (++cycle = the cycle count the drone UI shows)
  - tests_main_app/test_buffer_capture_rt.{cpp,py}: cycle_done() after each capture; the core's status must show module_cycles[0] =
    captures. Result 2026-12-22: PASS (clean and with index gaps: module_cycles [12,0,0,0]).

terrestrial_ui_waterfall.patch (2026-12-22 evening, HemP: "waterfall is not working correctly, there are some lags"; UI only, from
modules/terrestrial: patch -p1 < terrestrial_ui_waterfall.patch; backups *.bak_pre_wflag_20261222; dry-run on the backups: 0 failed / 0 fuzz):
  - Receive view showed 419-461 MHz (every UHF band of the plan) with 900 bins: the one 200 kHz band the radio receives sat in ~4 bins,
    the waterfall was a 4-pixel line. Now the graphs show the band(s) receiving IQ at their FFT resolution (DMR 446.02-446.22 MHz).
  - a waterfall row per NEW spectrum (was per 90 ms tick: spectra come ~8/s, rows doubled / dropped, time plot repeated frames);
    graphs redrawn only then (or 1/s); "last N s" from the rows' real times (was a fixed "last 30s" = 14.4 s).
  - paint cost (offscreen, 1640 x 330): waterfall 9.0 -> 2.9 ms (one image + colour table, not 72 000 fillRects), spectrum 23.7 -> 1.2 ms
    and Search spectrum 40.9 -> 1.7 ms (1 px pens: a 1.2 px pen takes Qt's slow stroker), time plot 1.9 -> 0.3 ms, Search waterfall
    13.8 -> 5.8 ms (each row reduced once). Waterfall colour scale follows the band's floor / strongest signal (was fixed -100..-30 dB:
    the -60 dB floor was all green).
  - start-up: no Search view and no automatic Search while the hardware service streams one band (mode receive); the bridge's
    "scanning" stays true after DF took the radio + Connect USRP (seen 12-22). New option --no-auto-search.
  Tests: test_searchplots ALL PASS; offscreen copy against the live backend (read-only); live: decoder / bridge / ingest / hw service
  untouched (same PIDs, receive 446.118528 MHz, 0 stream errors), UI 13.5 % of a core while shown.

AGC_ui_20261222.patch (shankarjatti/hemanthparty- c6166fa, 2026-12-22 evening: "AGC packets in the MON dashboard + running state
file"; applied in-tree after the 2nd cuts: patch -p2 from MAIN_APP_V61, backups *.bak_pre_agcui_20261222; 15 files, 0 failed hunks,
1 fuzz = the test docstring, where our lane-2 table line stays):
  - display only, AGC logic unchanged: the MON dashboard shows the AGC's three 6-byte packets (LNA / DCA / GAIN, hex, sending order,
    not decoded) per lane card, band table column, DF panel, activity log; red "NOT written" on the 2945 (V6Radio has no RFFE path);
    core AgcLink keeps the 18 bytes, look line agc + pkt / dca_word / dca_code / lnas_on / lane_used / rffe_none, status df_agc
    (cpp/PROTOCOL.md); dashboard / DF panel close crash (use-after-free in the socket destructors) fixed.
  - tests here: AGC pipeline 35/35 (incl. the 7 new + our lane-2 E2); ctest = the known pipeline 8 (a 9th, "lane 2 entries hold the
    settled part", once under load, 0 in 2 + 2 re-runs old vs new); screenshots with AGC_DASH_SHOT.
  - cpp/build rebuilt (old binaries *.bak_pre_agcui_20261222); the RUNNING core / dashboard were NOT restarted: in use from the next
    stack start; the packets show only with AGC=1 (AGC stays off by default until the FPGA RFFE register exists).

2026-12-22 17:20-17:40 -- AGC started on the LIVE core (HemP: "whole AGC work is in the repo, integrate it here now"):
  - Repo check: all 962 files of shankar's work/MAIN_APP_V61 == ours except our own changes (lane-2 table, FPV plan, DF console AZ/EL,
    local build files); agc_core == AGC_shared. Nothing of his was missing.
  - PORT CLASH found (why the dashboard said "AGC not connected"): the core's AGC port 5806 (2nd cuts) = aoa_bridge's live view port
    5806 (AOA config). The core binds first -> aoa_bridge "live view feed port 5806: Address already in use (no live view)" and
    df_desktop_live connected to the core's AGC port as if it were the AGC -> the real agc_service refused ("a second AGC").
    Fix: AoA live feed -> 5807: AOA/aoa_bridge/config/aoa_bridge{,_flowtest}.cfg live_port 5807, main_ui.json AoA LIVE entry
    "--bridge 127.0.0.1:5807" (df_desktop_live binary built on shankar's PC, not rebuilt), source defaults / comments 5807 in
    aoa_bridge.cpp, df_desktop_live, aoa_live_view (not rebuilt). Backups *.bak_pre_agcport_20261222. Live: aoa_bridge + df_desktop_live
    restarted (DF idle; bridge reconnected to the scheduler, live view connected on 5807); core / decoders untouched.
  - agc_service then connected and decided (132 decisions, 642 applied), but on the 2945 without LNAs / RFFE register ([RFFE not set])
    its model assumes the LNA words took effect (LNA 1111 = ~88 dB that is not there), reads P ~ -128..-171 dBm and drives the 2945
    gain up: lane 2 83-90 dB, lane 3 (IMSI) 45 -> 68-74 dB with the cell at -15 dBFS, lane 1 10 -> 26 dB. To protect the decoders:
    "AGC OFF" on the core's control line at ~17:39: gains back to 55 / 10 / 25 / 45. agc_service left connected (OFF).
  - The AGC can only run usefully with the RFFE hardware (LNAs + the FPGA register path, V6Radio::set_rffe) or with an AGC mode that
    knows the RFFE is absent (LNA bits 0000 fixed): HemP / AGC team decision.

2026-12-22 17:30-18:10 -- DRONE DF REQUESTS BY CYCLES (HemP: "Confirmed after 1 drone cycle, any other tier after 3 in a row"; step 1 =
drone module + its bridge only; gate / console NOT changed). Patch drone_df_trigger.patch (6 files; applied to copies of the pre-change files
it reproduces all 6 byte for byte). Backups *.bak_pre_dftrigger_20261222 (src/main.cpp, df_request/main.cpp, run_all.sh, both binaries).
  - drone GUI: new src/drones/df_trigger.hpp (DfTrigger + DfReadyLog), hooked after drone_tracks in the 200 ms refresh, coordinated mode
    only. Per row and completed coordinated cycle: heard in it +1; a VALID visit covering the row's CF without a hearing ends the run;
    invalid visit (DF pause) / not visited / inside the 2 s grace = no change. "Visited" = VisitRecord::valid (not analysed: E1 hands
    lane-dropped IQ to the decoders). Count follows an id change (serial / Remote ID / link id, like DroneTracks). Confirmed or a
    CRC-valid DroneID (also unknown model): 1 cycle; other tiers: 3. Ready rows -> data/drone_df_ready.jsonl (schema
    rfmon.drone_df_ready.v1: key, row, tier, name, cfs best first with mark exact / hopping / slot / band only, cycles, need, cycle),
    again every 20 s while ready. CF order: Lightbridge decoded channel, DroneID channel, Remote ID channel, DIY video centre / hopping
    remote's last heard channel, classifier slot centre, then capture centres ("band only"). NOT done: the 3 strongest 5 MHz pieces of a
    band-only window (IQ retention is 0 outside the labelled recorder, so there is no IQ to measure): the capture centre is sent instead.
  - drone_df_req: follows drone_df_ready.jsonl (from its end), one request per ready drone (its first CF, src 4), no ordering (the gate
    decides); waits while DF has the radio or the gate is down and sends after; refreshes its gate row every 120 s while ready; stale
    after 60 s without a ready line; 300 s after a DF run on its CF (DF done / AoA answer within 1 MHz); resends all after a gate
    reconnect; CF move > 1 MHz -> sent at once. The 10 s gap / 20 s CF rule no longer apply to drones (kept for --wifi).
    Options --refresh / --stale / --no-drones (= --no-droneid).
  - FOUND: df_request/build was a CMake build dir of MAIN_APP_V6/modules/drone/df_request (same source as V61's until today): cache moved
    to df_request/build/v6_cmake_cache_bak_20261222, reconfigured against V61.
  - tests (offline): tests/test_df_trigger.cpp 25 checks PASS; 3 mutants caught (no reset, need 2 instead of 3, no grace);
    tests_main_app/test_df_ready_bridge.py (fake gate + fake core feed) 13/13 PASS on the installed binary; the old binary fails 9.
    CMake target test_df_trigger added (tests are not configured in this build dir: built by hand with the same flags).
  - builds: build/rf_monitor_gui (md5 20fe93cb; old 6c3916f6 kept as .bak_pre_dftrigger_20261222), df_request/build/drone_df_req. The
    RUNNING GUI + bridge were NOT restarted: in use from the next `run_all.sh module drone` restart / stack start.
  - run_all.sh: only the DRONE_DF comment and the start message changed.

2026-12-22 evening -- AGC SHOW mode (HemP: "I just need to show what the AGC is ready to send, from the IQ it is already given"):
  - core (backups *.bak_pre_agcshow_20261222): control line AGC SHOW + option --agc-show: every look's / DF capture's IQ still goes to
    the AGC, its decision is kept and shown (look line agc {..., "show_only":true}, status agc.show_only, df_agc show_only; MON dashboard
    "CALCULATED from the look's IQ, NOT applied (AGC SHOW: plan gain kept, nothing to UHD / FPGA)", top bar "AGC SHOW"), but NOT applied:
    plan / P1 gains, no set_rffe, no wait for the AGC's answer; the AGC is told the RFFE adds 0 dB (none fitted), so its P is the real
    level (apply mode without RFFE assumed its own LNA words: P -128 dBm, 2945 gains 70-90 dB, seen live 17:3x). AGC ON = apply (2nd
    cuts), switching SHOW <-> ON resets the AGC state. run_all: AGC=1 is now the default and the core gets --agc-show unless AGC_APPLY=1.
  - tests: new AGC/tests/test_agc_show.py 5/5 (S1 status, S2 packets + P from IQ, S3 plan gain kept + RFFE never written, S4 log,
    S5 ON applies / SHOW back); AGC pipeline (apply mode) 35/35; cpp/build rebuilt. The RUNNING core is the old binary: SHOW is seen
    live after the next stack / core start.
