# v6 block 5 -- `v6_resampler`: the x r rate converter (design, revision 2 after the design review)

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
host uses identity only for r exactly 1, i.e. s = 0). Power-up / rst: the tap RAMs hold the identity rows (bitstream
INIT) and the step is 0, so an unloaded lane passes its input through instead of going silent (review S6).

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
separately); the time alignment (D = 16) is proven by the bit-exact checks, not by the fit. Bars: error <= 0.45 LSB
rms per component (the output rounding alone is 0.29), SNR >= 85 dB; stopband tones (r 0.70) <= -76 dBc.

## 3. Throughput

Input up to 100 MS/s (DDC /2), ce_clk 214.286 MHz -> one input per 2.14 clocks on average, arriving in CHDR bursts at
up to 1 per clock. One output per 2 clocks at most (clock A: taps 0-15 of rows p and p+1, I and Q = 64 products;
clock B: taps 16-31) -> 107 MS/s of output; r <= 1 so the input side keeps up. The full cycle schedule is in the RTL
header (start edge E .. FIFO write at E+18). Inputs are taken while an output is computed (the 32-sample window is
copied at the start). 68 DSP48E1 per lane; taps: 16 RAMB36 (514 x 25, TDP: port A row p, port B row p+1).

## 4. Control (exact)

- `rst`, `clear` and the tap port are registered once (they act one clock later); the input passes a 4-deep FIFO, so
  s_ready, m_valid and m_data depend on registers only (OOC with every port timed: revision 1 had rst -> s_ready
  combinational and clear driving 1,024 resets straight from the port, WNS -1.555 ns).
- `clear` (1 clock): a sample taken on or before the clock where clear is high belongs to the old stream and is
  dropped; the first sample taken after it is x[0] of the new stream. Output words are not offered while the clear
  acts (m_valid low for that clock); words taken on or before the clear's edge are old-stream words. Clear empties the
  delay line, phase, pipeline, both FIFOs, and resets sat / sat_cnt / tw_err / tw_cnt / tw_sum; the taps are kept.
- **Tap writes are accepted only while "loadable"**: from a rst or clear until the first input sample is taken (no tap
  read can be in flight then; review S5). Other writes are ignored and set the sticky `tw_err`. `tw_cnt` counts the
  accepted writes since the last clear, `tw_sum` checksums them (tw_sum += {tw_addr, 18'd0} ^ sext32(tw_data)), so the
  host can verify a load (8,224 writes). Host order per lane: halt, drain, clear (arm), taps (only when r changed),
  then the sync gate releases the input.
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

## 6. Gate (`scripts/run_resamp.sh`)

Bit-exact at r = 2/3+, 0.70, 0.765, 0.8, 0.9, 0.95, 0.99, 1.0 and a random step, 3 rhythm / back-pressure pairs each,
lanes identical, tap count / checksum read back, plusargs read back; identity (out[m] == in[m-16]); rounding ties;
random full-range taps (small input and full-range input); drained clear; hot clear with both handshakes busy; step
changed without a clear; saturation with sat_cnt == model; ignored tap write; throughput (no refusal at 1 per 2
clocks; sustained 100 MS/s bursts with the output ready every other clock, bounded queue); quality on the RTL output;
13 negative controls; OOC at 214.286 MHz with every port timed.
