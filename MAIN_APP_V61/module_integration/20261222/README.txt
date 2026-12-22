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
