# v6.1 -- separate from v6 (HemP 2026-12-14: "keep v6.1 separate so I can toggle back and forth")

v6.1 = the v6 4-lane 1:4 channelizer + W3 frame / sample index (AoA alignment), W4 per-channel dBFS, and a live
per-lane channelizer <-> raw switch (SR_MODE 160). Spec: `v6/rtl/v61/DESIGN.md`.

| part | v6 (unchanged) | v6.1 |
|---|---|---|
| RTL | `v6/rtl/...` | `v6/rtl/v61/` (copies of the changed modules, same module names) -- moves to `v61/rtl/` once the image build and the running simulations are done |
| FPGA image | `bitstream_archive/usrp_x310_4x4_v6_xg_20261114.bin` (md5 b3fc398a) | `bitstream_archive/usrp_x310_4x4_v61_xg_<date>.bin` (being built 2026-12-14) |
| host | `v6/host/rx_channelize_v6` (md5 0331f083, the stack's binary) | `v61/host/rx_channelize_v6` (reads both images; v6.1 packets A6 / A7) |
| main application | `~/MAIN_APP_V6` (branch main) | `~/MAIN_APP_V61` (git worktree, branch v61) |

Toggle: flash the image of the version you want (ONE flash, ONE power cycle), then run that version's host / main
application. The v6.1 host also runs the v6 image (it reads RB_VERSION: register map 1 = v6, 2 = v6.1); the v6 host
refuses the v6.1 image (exit 3).

## v61/host changes (2026-12-14, tested offline only)
- RB_VERSION 0x...0002 -> v6.1 format: A6 (W3 frame index, W4 dBFS codes) / A7 (raw, whole band on channel 0), cap 347.
- SR_MODE = 0 on all 4 lanes at start; control `mode <lane> chan|raw` (MON only; refused in DF by host and FPGA);
  `mode df` puts every lane back on the channelizer. `--raw-lanes` (DDC -> host bypass) unchanged.
- Per packet: W3 never going back inside a start (re-based after long quiet time), raw gaps counted, every W4 code ==
  the host's bit-exact code of the same frames. S line: path / want / refused / switches / raw_discards / idx / idx_raw /
  idx_back / raw_gap / dbfs (per channel) / dbfs_bad / dbfs_checked. Verdict FAIL on idx_back, dbfs_bad, raw loss.
- Recordings of v6.1 packets carry the magic V6PK0002.
- Tests: `bash v61/host/run_v6_host_tests.sh` (step 3b replays the real v6.1 RTL packets; HOST_OUT decides where the
  binary goes, default the results folder). Fresh-context review 2026-12-14: 1 blocker + 7 should-fix fixed; accepted:
  raw and channelizer power share one counter for pwr / look dBFS across a switch; replay checks index-back <= runs - 1.
