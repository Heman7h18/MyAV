# v4.3 FROZEN DESIGN -- per-antenna activity-gated streams, host-controlled threshold
#                       (supersedes v4.0 / v4.2; both kept as *_superseded.md)

Frozen 2026-09-25 on HemP's decisions. Local work only, never published. Changes need
HemP's go-ahead. All new FPGA logic on ce_clk (214.286 MHz); noc_shell, the CHDR header
path and bus_clk untouched.

## Decisions (HemP 2026-09-25)
H1 Host path P1: the C++ host owns the USRP; GRC (unchanged v3 chain, GR 3.10 sdr_env via
   ZMQ) plus sliders/buttons talk to it over a local ZMQ control socket (:5560).
   USRP Source (multi_usrp) cannot open this image (C12; only plain gr-uhd installed).
H2 Host sets at runtime: bandwidth PER ANTENNA (its dedicated DDC's rate) and the detector
   threshold (dB above the noise floor). Also exp mode 0/1 (default 1).
H3 One stream per antenna, as in v3. Each packet carries its antenna's metadata in front of
   the IQ. No signal -> nothing is sent (no heartbeat).
H4 Noise floor = windowed minimum per channel (~1-2 s). Threshold 9 dB default, keep 6 dB.
H5 Reset/start: minimal in the FPGA. Lab Start and Reset buttons in the GNU host. One
   soft-reset register; no idle detection, no rate monitor.
Carried: avg_len 0 (D1, now tied in RTL); union gating deferred (D3); cross-antenna frame
alignment via the frame counter + common timed start (D4, host Start button).

## A. exp_shifter v4
exp_mode (runtime, SR): 0 = v3 behaviour (left shifts wrap), 1 = saturate (default).
2 and 3 behave as 1 (the raw-mantissa mode needs a trailer; deferred). avg_len tied 9'd0.

## B. chan_activity_det
Tap xfft output (pre-AGC): p_abs = (I*I+Q*Q) << 2e, e clamped <= 7. P[k] 62-bit 46.16,
first-sample init, A = 6. WARM_FRAMES 256 before any decision.
Floor[k] = min(Min_cur[k], Min_prev[k]); Min_cur tracks the minimum of P since the start of
the current half-window; every HALF_TICKS (818 ticks = 1.0 s) Min_prev <= Min_cur and
Min_cur restarts. So Floor = minimum of P over the last 1..2 s. No cross-channel cap.
Threshold: T (SR, 16-bit, 8.8 linear power ratio; host converts dB). on = P > Floor*T,
keep = P > Floor*T/2 (-3 dB). Default T = 2033 (9.0 dB), keep 6 dB. T range 0..24 dB.
Guards (compile-time, block turn-on only): leak E > Emax>>9 (27 dB), image E > Emirror>>4.
DEBOUNCE 2 evaluations; HANG 286 ticks (350 ms); keep refreshes hang; release when hang ends.
Trade-off (accepted): a signal with no gaps is absorbed into its floor after 1-2 s; a
signal present from reset or in all 16 channels at once is not detected. TDMA/burst/FHSS
signals show the noise in their gaps and stay detected.

## C. chan_pkt_gate (replaces count_cycle when GATING=1, compile-time)
downselect select path tied off (select_reg stays 16'hFFFF). Tap-reload path tied off
(taps come only from the bitstream ROM).
Frame counter 32-bit, counts every frame at the gate input, zero at reset.
Packet, starting at a ch0 record, whole frames only:
  W0 = {8'hA5, ant_id[3:0], mode[1:0], ver[1:0]=2'b01, mask[15:0]}
  W1 = frame counter of the packet's first frame
  W2 = {seq[7:0], epoch[7:0], sat[7:0] (saturating count in this packet), flags[7:0]}
  payload: F frames x k records, active channels ascending; tlast on the last record.
  k = popcount(mask); F = min(FCAP, FMAX[k]), FMAX[k] = floor(349/k); FCAP SR default 22.
  mask, k, F latched at packet start. Worst packet 3 + 349 = 352 words.
  mask == 0: frames are dropped (still counted); nothing is sent.
ant_id = INST_ID, a per-instance compile-time parameter set in the top-level instantiation;
the host always wires antenna k -> DDC_k -> channelizer k.

## D. Registers (ce_clk)
SR 136 CTRL {[1:0] exp_mode}    SR 137 THRESH_T [15:0]    SR 138 FCAP [4:0]
SR 139 SOFT_RESET (any write pulses a reset: core, detector, gate, gated FIFO, and the
       output framer via the wrapper's clear_tx_seqnum input; epoch increments)
RB 131 STATUS {epoch, seq, flags, occupancy, mask}   RB 133 SAT_COUNT   RB 134 FRAME_COUNT
(frame counter keeps counting on a quiet band: the host polls it as the liveness check)

## E. Host v4 (C++, P1) + GRC control
Control ZMQ :5560 text commands: bw <ant> <rate> | thr <ant|all> <dB> | mode <0|1> |
reset | start | stop. Start = soft reset then stream start for all selected antennas (timed
start later for AoA). recv(one_packet); check W0/W2, length 3 + F*k; sample/32768; zero-fill
inactive channels and missing frames back to the SAME per-antenna 16-ch interleaved fc32 ZMQ
stream (v3 ports), plus a metadata topic for the viewer.
Viewer: per antenna 16 channel lamps, frame/seq continuity, per-channel power, errors.

## F. Gates (CONSTRAINTS.md)
1 exp_shifter exhaustive: mode 0 == original bit-exact; mode 1 as verified; 2/3 == mode 1.
2 detector scenario TB (spur absorbed, strong tone only, no leakage/image, DMR held through
  gaps, weak signal not detected, release timing model, threshold change takes effect).
3 gate + core TB: framing for every k, ant_id/epoch/seq, bit-exact active channels.
4 OOC synthesis of the new modules at 214.286 MHz before any full build.
