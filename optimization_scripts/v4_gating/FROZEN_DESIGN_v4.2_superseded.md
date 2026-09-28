# v4.3 FROZEN DESIGN -- per-antenna activity-gated channelizer, host-tuned

Frozen 2026-09-25 by Claude Code on HemP's decisions. Local work only, never published.
Changes need HemP's go-ahead. All new logic on ce_clk (214.286 MHz); noc_shell,
axi_wrapper, the CHDR header path and bus_clk are unchanged.

## Decisions (HemP 2026-09-25)
H1 Host sends at runtime: bandwidth PER ANTENNA (to that antenna's own DDC) and the
   detector threshold (dB above noise floor). Also a mode 0/1 register and, for lab
   validation, Start and Reset buttons.
H2 One stream per antenna (as v3). Each packet = small header (antenna id, channel mask,
   frame counter, ...) + IQ of that antenna's active channels only.
H3 NO heartbeat: an antenna with no active channel sends nothing at all.
H4 Keep reset/start logic in the FPGA minimal: no idle detector, no rate monitor. Host
   Reset button pulses a soft reset; host Start issues a (timed) stream start.
H5 Host path P1: C++ host owns the USRP, GRC gets IQ over ZMQ, sliders go back over a
   ZMQ control socket (:5560). GRC decode chain unchanged from v3.
H6 Noise floor = per-channel windowed minimum; threshold dB above it; mode 0/1 runtime,
   default 1. avg_len hardwired 0.

## A. exp_shifter v4: exp_mode 0 = v3 (wrap), 1 = saturate (default), 2 = raw (unused).
## B. chan_activity_det (per instance, observes the xfft output)
p_abs = (I*I + Q*Q) << 2e (32-bit p, e clamped <= 7); P[k] 62-bit 46.16, first-sample
init, A=6, warm-up 256 frames.
Floor[k] = min(Mcur[k], Mprev[k]); every evaluation Mcur = min(Mcur, P); every
HALF_WIN_TICKS (818 = 1.0 s) each channel rolls: Mprev = Mcur, Mcur = P. So the floor is
the minimum of P over the last 1-2 s, independent of activity: it cannot latch, and it
follows gain, retune and DDC droop by itself. Floor clamped >= FLOOR_MIN.
Threshold register THR (16-bit, linear power ratio x256; 0 dB = 256, 9 dB = 2033 reset
default, max 24.08 dB): TH_ON = Floor*THR >> 8, TH_KEEP = TH_ON >> 1 (3 dB hysteresis).
on = P > TH_ON; keep = P >= TH_KEEP; E = P - Floor.
leak = E > Emax_prev >> 9; img = E > E_mirror >> 4 -- both block turn-on only.
inactive: on & leak & img for DEBOUNCE=2 evaluations -> active, hang = HANG (286 ticks,
350 ms); active: keep -> hang reloads, else hang counts down on ticks, release at 0.
TICK = 2^18 ce_clk = 1.2233 ms. Trade-offs (accepted): a gap-free signal (analog FM, CW)
is absorbed after 1-2 s; a signal present from reset is not detected; a gain step
makes channels briefly on until the window rolls (<= 2 s).
## C. chan_pkt_gate (replaces count_cycle; GATING=0 parameter keeps the v3 path)
Starts packets at ch0 records, whole frames only, mask/k latched at packet start.
  W0 = {8'hA5, ant_id[3:0], mode[1:0], ver[1:0]=01, mask[15:0]}
  W1 = frame counter (every frame at the gate input counts, masked or not)
  W2 = {seq[7:0], epoch[7:0], sat[7:0] (saturating, since previous packet), flags[7:0]}
  payload: F frames x k records, F = 22 (k<=15), 21 (k=16) -> max 3+336 = 339 words.
mask == 0: frames dropped, NOTHING sent. Hard cap: tlast forced at 352 words + sticky flag.
ant_id = INST_ID parameter (0..3) set in the top-level instantiation; host wires
antenna k -> DDC_k -> channelizer k, so instance id = antenna id.
## D. Tie-offs (protect the core from host writes): avg_len = 0; downselect select path
(tvalid 0, select_reg stays FFFF); tap reload path (tvalid 0, taps only from ROM).
## E. Registers (ce_clk): SR 136 CTRL [1:0] exp_mode (reset 1); SR 137 THR [15:0] (reset
2033); SR 138 SOFT_RESET (any write pulses a full core reset; epoch += 1).
RB 131 {epoch, seq, occupancy, flags, mask}; RB 133 SAT_COUNT; RB 134 FRAME_COUNT.
## F. Host v4 (C++): ZMQ control PULL :5560 ("bw <ant> <rate>", "thr <ant|all> <dB>",
"mode <0|1>", "reset", "start", "stop"); Start = soft reset then timed stream start
(same tick on all antennas -> frame counters align); recv(one_packet); header checks
(A5, ant id, length = 3 + F*k); zero-fill inactive channels (gaps up to 0.5 s) back to the
v3 per-antenna 16-ch 400 k/s fc32 ZMQ streams (5555+k); header summary on ZMQ :5565.
Viewer: terminal (no Qt: HANDOFF Qt segfault) -- per antenna: 16 channel lamps, frame
counter continuity, per-channel power, errors. GRC: separate control-panel flowgraph.
## G. Gates: exp_shifter exhaustive modes 0/1/2 (mode 0 == v3 bit-exact); detector
scenarios; gate framing/length/bit-exact vs en-free golden; OOC timing; host parser
against simulated packets.
