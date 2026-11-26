# v6 block 5 -- `v6_resampler`: the x r rate converter (design, revision 3: after the design review and review cycle 2 of the RTL)

Lane: Radio -> DDC (/N, Ettus, unchanged) -> **v6_resampler (x r)** -> sync gate (block 6) -> 1:4 core.
Plan (BUILD_PLAN.md A, D row 5): N = largest representable DDC decimation with 200/N >= BW, r = BW / (200/N) in
(2/3, 1]; "polyphase, 32-bit phase step, taps reloadable per r, delay line + phase cleared at arm, irregular output
cadence"; done when bit-exact vs a model for r = 0.70 / 0.765 / 0.8 / 0.9 / 1.0 and two lanes fed the same input
give identical output. RTL `src/v6_resampler.v`, model `model/resamp_model.py`, gate `scripts/run_resamp.sh`.

## 1. What it computes (the contract the model and the RTL share)

Input samples x[k] (k = 0, 1, 2, ... counted from the last `clear`), complex, signed 16 bit, I in [31:16], Q in
[15:0]. Outputs y[m], m = 0, 1, 2, ...

- Phase accumulator: 32-bit fraction `acc`, step `s` (32 bit, latched at `clear`; 0 after `rst`), f = s / 2^32.
  Output m sits at input time t_m = m (1 + f): integer part k_m, fraction mu_m = acc_m / 2^32.
  After `clear`: acc_0 = 0, k_0 = 0. Recurrence: {carry, acc_(m+1)} = acc_m + s (33 bit), k_(m+1) = k_m + 1 + carry.
  Output m is computed as soon as input sample k_m has been taken; between outputs 1 or 2 inputs are consumed.
  1 / r = 1 + f, s = round(2^32 (1/r - 1)); r = 1 -> s = 0. The RTL works for any s (r in (1/2, 1]).
- Taps: H[p][j], p = 0..256 (P = 256 phases + one extra row), j = 0..31 (T = 32), **signed 25 bit, unit 2^-22**
  (range -4 .. +4). (Revision 1 used 18-bit Q2.16: the tap rounding then set both the error floor, 0.93 LSB rms at
  high level, and the stopband, about -76 dB -- review S1.) The taps go to the DSP48E1's 25-bit A port, the 16-bit
  samples to its B port.
- p = acc[31:24], w = acc[23:8] (16-bit interpolation weight; acc[7:0] ignored).
- A = sum_j H[p][j] x[k_m - j], B = sum_j H[p+1][j] x[k_m - j] (x[k < 0] = 0 after `clear`; I and Q separately,
  exact integers, |A|, |B| < 2^45).
- y = sat16( floor( (A * 2^16 + (B - A) * w + 2^37) / 2^38 ) ) -- exact, round half up, saturate to
  [-32768, 32767] (no wrap: the PFB after it already wraps, block 3 finding 2).

## 2. Taps (host side; Python reference here, ported to C++ in block 11)

Windowed sinc, Kaiser beta 8.6, cutoff fc = 0.485 r (3 % below r / 2; input-rate units), delay D = 16:
H[p][j] = g(j + p/256 - 16), g(t) = 2 fc sinc(2 fc t) kaiser(t / 16); every row scaled to a DC gain of exactly 1.0
(2^22) after rounding (the residue goes to the first largest tap). **The integer table is the golden reference**: the
C++ port must reproduce it exactly (Python round() is round-half-even, I0 = 30-term series). r = 1: identity rows
H[p][16] = 1.0 -> y[m] = x[m - 16], the same 16-sample delay as every filter (so latency does not jump at r = 1; the
host uses identity only for r exactly 1, i.e. s = 0). Power-up: the tap RAMs hold the identity rows (bitstream INIT)
and the step is 0 after rst, so an unloaded lane passes its input through instead of going silent (review S6).
**rst does NOT restore the taps**: the INIT acts only at configuration; after a load the taps stay until the next load.

Why: the 1:4 core's ch0 / ch1 / ch3 cover |f| <= 3/8 fout; ch2 is the band edge (plan A). Aliases of input content
land in ch0 / ch1 / ch3 only from |f| >= 5/8 fout. So: flat to 3/8 fout, maximum rejection from 5/8 fout (a
transition of 1/4 fout = r/4 fin). For r >= 0.8, 5/8 fout lies beyond the input Nyquist: no alias reaches ch0/1/3.
Phase: P = 256 with linear interpolation between neighbouring phases.

Measured on the integer taps (every one of the 257 rows; 4001-point grid):

| r | ripple to 3/8 fout | worst single row, 5/8 fout .. fin/2 | max over rows of sum abs(h) |
|---|---|---|---|
| 2/3 | 0.020 dB | -84.6 dB | 1.76 |
| 0.70 | 0.009 dB | -85.0 dB | 1.77 |
| 0.765 | 0.001 dB | -83.3 dB | 1.81 |
| 0.80 | 0.001 dB | -88.6 dB (only f = fin/2) | 1.83 |
| 0.90 / 0.95 / 0.99 | <= 0.0007 dB | (no alias reaches ch0/1/3) | 1.91 / 2.03 / 2.24 |

Quality metric (review S2): the RTL output for a 50 % FS tone is compared with the ideal tone after fitting ONE
complex gain per tone (the filter's own passband gain and phase). That gain must be within +-0.03 dB (ripple, gated
separately); the time alignment (D = 16) is proven by the bit-exact checks, not by the fit. Bars: error <= 0.55 LSB
rms per component, SNR >= 85 dB; stopband tones (r 0.70) <= -76 dBc. Why 0.55 (revision 2 had 0.45, below the
physical floor): an IDEAL floating-point implementation of the same integer taps, 50 % FS tone at 3/8 fout, r 0.99,
measures 0.274 LSB (filter design alone, exact input) -> 0.390 (+ the 16-bit input quantisation) -> 0.512 (+ the
output rounding); at r 0.70: 0.140 -> 0.281 -> 0.421. The RTL adds nothing measurable (its exact arithmetic is
bit-exact to the model); the gate prints these floors (`chk_resamp.py floor`) beside the RTL figures.

## 3. Throughput

Input up to 100 MS/s (DDC /2), ce_clk 214.286 MHz -> one input per 2.14 clocks on average, arriving in CHDR bursts at
up to 1 per clock. One output per 2 clocks at most (clock A: taps 0-15 of rows p and p+1, I and Q = 64 products;
clock B: taps 16-31) -> 107 MS/s of output; r <= 1 so the input side keeps up. The full cycle schedule is in the RTL
header (start edge E .. FIFO write at E+18). Inputs are taken while an output is computed (the 32-sample window is
copied at the start). 70 DSP48E1 per lane (OOC); taps: 16 RAMB36 (514 x 25, TDP: port A row p, port B row p+1).

## 4. Control (exact)

- `rst`, `clear` and the tap port are registered once (they act one clock later); the input passes a 4-deep FIFO, so
  s_ready, m_valid and m_data depend on registers only (OOC with every port timed: revision 1 had rst -> s_ready
  combinational and clear driving 1,024 resets straight from the port, WNS -1.555 ns).
- `clear` (1 clock): a sample taken on or before the clock where clear is high belongs to the old stream and is
  dropped; the first sample taken after it is x[0] of the new stream. Output words are not offered while the clear
  acts (m_valid low for that clock); words taken on or before the clear's edge are old-stream words. Clear empties the
  delay line, phase, pipeline, both FIFOs, and resets sat / sat_cnt / tw_err / tw_cnt / tw_sum; the taps are kept.
- **Tap writes are accepted only while "loadable"**: on the clock the clear (or rst) acts, and from then until the
  first input sample is taken into the delay line (no tap read can be in flight then; review S5). Writes to a row
  above 256 (address bits [13:5] > 256) are always rejected. Rejected writes are ignored and set the sticky `tw_err`.
  `tw_cnt` counts the accepted writes since the last clear, `tw_sum` checksums them in order:
  tw_sum = rotl1(tw_sum) + ({tw_addr, 18'd0} ^ sext32(tw_data)) (the rotate makes the order count: two writes to
  swapped addresses give a different sum), so the host can verify a load (8,224 writes). Host order per lane: halt,
  drain, write `step`, clear (arm), taps (only when r changed), read tw_cnt / tw_sum / tw_err, then the sync gate
  releases the input. `step` is sampled on the clock the clear acts (a later change has no effect until the next
  clear).
- `sat` (sticky since the last clear) and `sat_cnt` (saturated outputs since the last clear, stops at 65535).
- Output FIFO 32 deep; a new output starts only with a free credit (started-but-unread < 32): nothing is ever
  dropped, the input stalls instead.

## 5. Limits and obligations (recorded, review cycle 1)

- **Worst-case gain (S4)**: sum abs(h) up to 2.24 (r = 0.99): an adversarial input can saturate the resampler above
  about 45 % FS (it saturates, never wraps), and the PFB's "safe below 43.4 % FS" now applies to the resampler OUTPUT:
  the lane's guaranteed-safe input level drops to about 19 % FS (-14.2 dBFS) at r = 0.99 (24.5 % FS = -12.2 dBFS at r = 0.70).
  A steady tone is safe to full scale (passband gain 1.0). Plan section A "input level" carries this.
- **Start-up transient (M4)**: the zero history after a clear is a step for a loud signal: a few of the first 32
  outputs can saturate (sat_cnt counts them; sat is cleared by every clear).
- **Tap load time (S9)**: 8,224 writes per lane, about 77 ms at the measured settings-bus rate (106,378 writes/s,
  2026-09-07); 4 lanes with the same r: block 7 provides a broadcast write so one load serves all lanes (obligation).
  Only a bandwidth change needs a load.
- **DDC protection (S3)**: for odd N the Ettus DDC has no halfband (CIC only); then the resampler stopband
  (-83 .. -85 dB worst row for r < 0.8) is the only alias protection for ch0/1/3.

Obligations on the blocks around it (review cycle 2):

- **O1 (block 6, sync lane)**: no input sample may reach the resampler between its clear and the end of the tap load:
  the first sample ends "loadable", and every later write is rejected (tw_err) -- the load would silently be partial.
  The sync lane holds the resampler's input (s_valid 0) from arm until the host writes "taps loaded" (or, when r did
  not change, immediately).
- **O2 (block 7 / host)**: write `step` before the clear (it is sampled on the clear's clock); after every load read
  tw_cnt (8,224), tw_sum (== the host's own sum over the file) and tw_err (0) before releasing; a mismatch = re-arm.
- **O3 (block 7)**: a broadcast tap write to the 4 lanes (S9) must reach every lane on the same clock as its own
  "loadable" window (each lane checks its own counters, O2).

## 6. Gate (`scripts/run_resamp.sh`)

Bit-exact at r = 2/3+, 0.70, 0.765, 0.8, 0.9, 0.95, 0.99, 1.0 and a random step, 3 rhythm / back-pressure pairs each,
lanes identical, tap count / checksum read back, plusargs read back; identity (out[m] == in[m-16]); rounding ties;
random full-range taps (small input and full-range input); drained clear; hot clear with both handshakes busy; step
changed without a clear; saturation with sat_cnt == model; ignored tap write; power-up INIT without any load;
extreme taps and input (every adder at its width limit); tap writes on every clock across the first sample (each lane
accepts exactly until its first take, output == model with exactly those writes); write to row 300 rejected; step
>= 2^31 (r 0.55); clear resets tw_err / tw_cnt / sat_cnt; sat_cnt stops at 65535; throughput (no refusal at 1 per 2
clocks; sustained 100 MS/s bursts with the output ready every other clock, bounded queue); quality on the RTL output
with the ideal-float floors beside it; 23 negative controls (incl. one bit narrower at each adder stage, credit 34,
input ready ignored, starts on consecutive clocks, clear not resetting the flags, loadable held too long); OOC at
214.286 MHz with every port timed.

## 2026-11-26 addendum -- r below 2/3 (NI 2945 / TwinRX, host only; RTL unchanged)
The TwinRX radio runs at 100 MS/s, so the DDC gives 100 / N MS/s and r in (2/3, 1] left 50 .. 66.67 MS/s unreachable.
The host plan now uses the whole RTL step range r in (1/2, 1] (section 1); this only happens at N = 1 on a 100 MS/s
radio (at 200 MS/s the plan still always has r > 2/3). `resamp_model.step_of` accepts r in (1/2, 1] and clamps a step
that rounds to 2^32 to 2^32 - 1 (as the host). Measured on the integer taps (section 2 method), worst row:
r 0.65 -84.8 dB / 0.028 dB ripple; 0.60 -76.4 / 0.060; 0.55 -58.9 / 0.120; 0.51 -50.0 / 0.191; 0.5001 -48.2 / 0.212.
Below r about 0.65 the passband ripple exceeds the 0.03 dB bar and below about 0.61 the alias rejection falls under
80 dB: the 32 taps cannot make the narrower transition. The host prints a NOTE per lane with these figures.
NOT yet evidenced: RTL bit-exact runs with steps >= 2^31 other than r 0.55 (none near 2^32 - 1), and the block 6
sync path below r 0.70 -- open items for the gate. Section 5 S3 (odd-N protection -83 .. -85 dB) does not hold at N 1
with r < 0.61.
