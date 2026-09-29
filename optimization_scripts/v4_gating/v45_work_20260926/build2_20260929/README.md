# v4.5 build 2 (exception E5) -- work folder, 2026-09-29/30. Local only.

Read first: `../../../../reports/v45b2_20260930/report.html`, then `build_record/SUMMARY.txt`.

| file | what |
|---|---|
| `tb_pcie_rx_pipe.v`, `gen_pcie_rx_pipe.py`, `chk_pcie_rx_pipe.py`, `run_pcie_rx_pipe.sh` | E5 sim: stock vs PIPELINE("IN") RX slice, behavioural + netlist FIFO model, 3 mutations -> `../results/e5_pcie_rx_pipe_20260929/` |
| `impl_incr.tcl`, `launch_impl_incr.sh` | incremental implementation against build 1's routed checkpoint (gates: timing met, fully routed) |
| `verify_image.py` | image check vs the working v3 .bin (size, header, sync word, IDCODE, .bin == .bit payload, timing, route, DRC) |
| `report_e5_paths.tcl` | read-only timing query of the routed checkpoint (paths into / out of the E5 register) |
| `tb_chan_multi.v`, `gen_chan_multi.py`, `chk_chan_multi.py`, `run_chan_multi.sh` | four-channelizer sims (same / diff) -> `../results/chan_multi_20260930/` |
| `release_model.py` | post-hoc release analysis (written after the first chan_multi run; see its header) |
| `build_record/` | source md5, launch times, memory log, timing extracts, verifier output, SUMMARY.txt |

Big outputs (checkpoints, bitstreams) are git-ignored: `bitstream_archive/v45b2_build_outputs_20260929/` (MD5.txt) and
`v45_simbuild/impl_incr_b2/`, `v45_simbuild/{pcie_rx_pipe,chan_multi}/`.
