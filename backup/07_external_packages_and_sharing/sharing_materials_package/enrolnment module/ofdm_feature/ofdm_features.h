/* =========================================================================
 * ofdm_features.h
 *
 * Shared core: the OFDM impairment-feature algorithm used by BOTH
 *   - ofdm_feature_extract.c       (reads a saved IQ file)
 *   - ofdm_feature_extract_usrp.c  (reads live from a USRP B210 via UHD)
 *
 * Keeping the math in one place guarantees the file-based and live-capture
 * tools compute the six features identically:
 *   1. IQ Gain Imbalance mean       (dB)
 *   2. IQ Quadrature Error mean     (deg)
 *   3. Frequency Error mean         (Hz)
 *   4. Spectral Flatness Margin     (dB)
 *   5. Occupied Bandwidth           (Hz)  -- 99% power bandwidth
 *   6. Burst Duration               (s)   -- envelope threshold, within
 *                                            this one processed chunk
 *
 * See the header comment in ofdm_feature_extract.c for the full method
 * write-up (CP-correlation CFO estimator, blind 2nd-order IQ-imbalance
 * estimator, per-symbol FFT + flatness-vs-limit margin, 99%-power OBW).
 * =========================================================================
 */
#ifndef OFDM_FEATURES_H
#define OFDM_FEATURES_H

#include <complex.h>

typedef struct {
    double gain_imbalance_db_mean;
    double quad_error_deg_mean;
    double freq_error_hz_mean;
    double flatness_margin_db;
    double obw_hz;          /* 99%-power occupied bandwidth, in Hz */
    double obw_low_hz;      /* lower edge (0.5% power point), in Hz, signed
                              * relative to the capture's center frequency */
    double obw_high_hz;     /* upper edge (99.5% power point), in Hz, signed
                              * relative to the capture's center frequency */

    double burst_duration_s;    /* seconds; NAN if no symbol cleared the
                                  * threshold (shouldn't normally happen --
                                  * see the doc comment on burst_threshold_db
                                  * below) */
    long   burst_start_sample;  /* absolute sample index (relative to the
                                  * start of `iq`, i.e. includes `offset`)
                                  * of the first sample of the first symbol
                                  * that cleared the burst threshold */
    long   burst_end_sample;    /* absolute sample index (inclusive) of the
                                  * last sample of the last symbol that
                                  * cleared the burst threshold */
    int    n_symbols_used;
} ofdm_features_t;

/* Returns 0 on success, -1 on a configuration/data error (message on stderr).
 * `iq` must contain at least `offset + one symbol` samples; `n_samples` is
 * the total length of `iq`. `offset` skips leading samples (e.g. preamble)
 * before the first OFDM symbol's cyclic prefix. fft_size must be a power
 * of two; cp_len must be in [0, fft_size).
 *
 * `burst_threshold_db`: how the new Burst Duration feature is computed.
 * Each OFDM symbol's average power (Pii+Pqq, already computed for the IQ-
 * imbalance estimate -- no extra work) is treated as one "envelope" sample,
 * naturally smoothed since it's an average over fft_size raw samples. The
 * WEAKEST symbol's power in this chunk is used as a noise-floor proxy, and
 * the threshold is set `burst_threshold_db` above it. Burst duration spans
 * from the first symbol whose power clears that threshold to the last one
 * that does. This only measures something meaningful if your chunk/offset
 * actually captures some genuinely quiet (no-signal) samples around the
 * real transmission -- if every symbol is part of one continuous burst,
 * there's no quiet symbol to set a floor from, and the reported duration
 * will simply span the whole chunk (which is the correct answer in that
 * case: there's no burst edge inside what you captured). A typical starting
 * value is 10.0 (dB). */
int process_packet(const double complex *iq, long n_samples,
                    long offset, int fft_size, int cp_len,
                    double sample_rate_hz, double flatness_limit_db,
                    double burst_threshold_db,
                    ofdm_features_t *out);

/* Prints the six features in the same format both tools use. */
void print_ofdm_features(const ofdm_features_t *f);

/* ---------------------------------------------------------------------
 * Schmidl & Cox CFO estimator (OPTIONAL alternative to the CP-correlation
 * frequency-error estimate that process_packet() computes by default).
 *
 * Unlike the CP-correlation method, this needs a HEADER: your transmitted
 * waveform must actually contain, at some point in the block you pass in,
 * one OFDM training symbol built so its two L = fft_size/2 -sample halves
 * are identical in the time domain (the standard way: load data only onto
 * every EVEN subcarrier, zero every odd one, then IFFT -- that structure
 * makes the resulting time-domain symbol exactly periodic with period L).
 * If your waveform has no such header symbol anywhere in `iq`, this
 * function will still return a "best" delay/estimate, but *confidence_out
 * will be low and the frequency value should not be trusted.
 *
 * It searches the whole block (via an O(n) sliding-window correlation, not
 * a slow O(n*L) restart each shift) for the delay `d` that maximizes the
 * normalized timing metric M(d) = |P(d)|^2 / R(d)^2, where
 *   P(d) = sum_{m=0}^{L-1} conj(x[d+m]) * x[d+m+L]
 *   R(d) = sum_{m=0}^{L-1} |x[d+m+L]|^2
 * and reports the CFO from the phase of P at that best delay:
 *   freq_error_hz = arg(P(d_best)) * sample_rate_hz / (M_PI * fft_size)
 * (lag = L = fft_size/2, so the unambiguous range is +/- sample_rate_hz /
 * fft_size -- double the CP-correlation estimator's range, since the lag
 * is half as long).
 *
 * Parameters:
 *   iq              - samples to search (should span at least one whole
 *                      header symbol, i.e. >= fft_size samples; searching
 *                      a wider window that also includes surrounding data
 *                      symbols is fine and is how you'd normally call this
 *                      once per captured packet/burst).
 *   n_samples       - length of `iq`.
 *   fft_size        - must match the header symbol's FFT size (same
 *                      fft_size as your data symbols, unless your header
 *                      uses a different one -- pass whichever applies).
 *   sample_rate_hz  - as elsewhere.
 * Outputs:
 *   *freq_error_hz_out - the CFO estimate in Hz.
 *   *confidence_out    - the timing metric at the best delay, roughly in
 *                          [0,1]; close to 1.0 means a strong, clean match
 *                          (a real header was almost certainly found);
 *                          well below ~0.5 means treat the frequency
 *                          estimate as unreliable / probably no header
 *                          present in this block.
 *   *best_delay_out     - (may be NULL if not wanted) sample index within
 *                          `iq` where the header's first half was found to
 *                          start -- useful if you also want to know where
 *                          the header sits so you can skip past it before
 *                          running process_packet() on the data symbols
 *                          that follow.
 * Returns 0 on success, -1 if `iq` is too short to contain even one
 * candidate header (n_samples < 2*fft_size/2).
 * ------------------------------------------------------------------- */
int estimate_cfo_schmidl_cox(const double complex *iq, long n_samples,
                              int fft_size, double sample_rate_hz,
                              double *freq_error_hz_out,
                              double *confidence_out,
                              long *best_delay_out);

#endif /* OFDM_FEATURES_H */
