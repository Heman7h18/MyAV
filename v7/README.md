# v7 -- four 1:16 channelizer lanes for the X310 (v6.1 with M = 16)

Start with `DESIGN.md` (what changed, packet format, where the decimator goes).

    rtl/src         v7 sources (derive.py writes all but v7_chan_pkt_gate.v from the v6 / v6.1 / v5 files)
    rtl/top         X310 top-level CE file + image-builder makefile (not built yet)
    rtl/uhd         block XML (pfbhexa)
    rtl/tb, model   testbenches and checkers;   rtl/scripts   runners;   rtl/results   verdicts
    decimator       the divide-by-2 study on the FPGA's taps

Run (each writes `rtl/results/<bench>_<time>/ALL.txt`):

    python3 v7/rtl/scripts/derive.py --check      sources == the derivation
    bash v7/rtl/scripts/run_gate7.sh              packet gate vs model, 12 mutants          (3 min)
    bash v7/rtl/scripts/run_core7.sh              1:16 core with the real FFT IP            (5-10 min)
    bash v7/rtl/scripts/run_lane7.sh              4 lanes + sync release, raw switch        (10 min)
    bash v7/rtl/scripts/run_noc7.sh               RFNoC wrapper on the Ettus sim library    (10 min)
    vivado -mode batch -source v7/rtl/scripts/run_ooc7.tcl -tclargs <dir> v7_sync_group     timing / resources of 4 lanes

Simulation-only models: `tb/dsp48_pfb_fast.v` (PFB DSPs without the Xilinx primitive; bit-identical output at every stage) and
`tb/xfft_fast.v` (FFT stand-in, NOT bit-exact; lane and wrapper benches only, the core bench uses the IP).
