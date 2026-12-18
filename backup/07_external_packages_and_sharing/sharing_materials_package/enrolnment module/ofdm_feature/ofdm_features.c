/* =========================================================================
 * ofdm_features.c  -- implementation of the shared feature-extraction core.
 * See ofdm_features.h and the method write-up in ofdm_feature_extract.c.
 * =========================================================================
 */
#include "ofdm_features.h"

#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <stdbool.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

/* ---------------------------------------------------------------------
 * EDIT ME: active subcarrier mask used for the spectral flatness metric.
 * k is the FFT bin index in "natural" FFT order (0..fft_size-1); bins
 * above fft_size/2 represent negative frequencies (k - fft_size).
 * Default: everything except DC. Restrict this to your standard's actual
 * data+pilot subcarriers for a meaningful flatness number (e.g. 802.11a/g:
 * bins -26..-1 and 1..26 -> use signed_bin() below to test the range).
 * ------------------------------------------------------------------- */
static bool is_active_subcarrier(int k, int fft_size) {
    if (k == 0) return false;              /* exclude DC */
    (void)fft_size;
    return true;                           /* everything else active */
}

/* Signed bin index helper: maps FFT bin k -> subcarrier index in
 * [-fft_size/2, fft_size/2 - 1], useful if you rewrite the mask above. */
static int signed_bin(int k, int fft_size) __attribute__((unused));
static int signed_bin(int k, int fft_size) {
    return (k <= fft_size / 2) ? k : k - fft_size;
}

/* ---------------------------------------------------------------------
 * Recursive radix-2 Cooley-Tukey FFT (in place). n must be a power of 2.
 * ------------------------------------------------------------------- */
static void fft_recursive(double complex *a, int n) {
    if (n <= 1) return;

    double complex *even = malloc((size_t)(n / 2) * sizeof(double complex));
    double complex *odd  = malloc((size_t)(n / 2) * sizeof(double complex));
    if (!even || !odd) {
        fprintf(stderr, "fft_recursive: out of memory\n");
        exit(EXIT_FAILURE);
    }
    for (int i = 0; i < n / 2; i++) {
        even[i] = a[2 * i];
        odd[i]  = a[2 * i + 1];
    }

    fft_recursive(even, n / 2);
    fft_recursive(odd,  n / 2);

    for (int k = 0; k < n / 2; k++) {
        double complex t = cexp(-2.0 * I * M_PI * k / n) * odd[k];
        a[k]         = even[k] + t;
        a[k + n / 2] = even[k] - t;
    }

    free(even);
    free(odd);
}

static bool is_power_of_two(int n) {
    return n > 0 && (n & (n - 1)) == 0;
}

int process_packet(const double complex *iq, long n_samples,
                    long offset, int fft_size, int cp_len,
                    double sample_rate_hz, double flatness_limit_db,
                    double burst_threshold_db,
                    ofdm_features_t *out) {
    if (!is_power_of_two(fft_size)) {
        fprintf(stderr, "Error: fft_size (%d) must be a power of two\n", fft_size);
        return -1;
    }
    if (cp_len < 0 || cp_len >= fft_size) {
        fprintf(stderr, "Error: cp_len (%d) must be in [0, fft_size)\n", cp_len);
        return -1;
    }
    long symbol_len = (long)fft_size + (long)cp_len;
    long avail = n_samples - offset;
    if (avail < symbol_len) {
        fprintf(stderr, "Error: not enough samples for even one OFDM symbol "
                        "(have %ld, need %ld)\n", avail, symbol_len);
        return -1;
    }

    int n_sym = (int)(avail / symbol_len);
    long leftover = avail - (long)n_sym * symbol_len;
    if (leftover > 0) {
        fprintf(stderr, "Note: %ld trailing samples (< 1 symbol) ignored\n", leftover);
    }

    double freq_err_sum   = 0.0;
    double gain_db_sum    = 0.0;
    double quad_deg_sum   = 0.0;
    int    freq_err_count = 0;
    int    iq_count       = 0;

    double *power_accum = calloc((size_t)fft_size, sizeof(double));
    double complex *sym = malloc((size_t)fft_size * sizeof(double complex));
    double *sym_power   = malloc((size_t)n_sym * sizeof(double));
    if (!power_accum || !sym || !sym_power) {
        fprintf(stderr, "Error: out of memory in process_packet\n");
        free(power_accum); free(sym); free(sym_power);
        return -1;
    }

    for (int s = 0; s < n_sym; s++) {
        long sym_start = offset + (long)s * symbol_len;   /* start of CP    */
        long use_start = sym_start + cp_len;               /* start of FFT window */

        /* ---- 1) Frequency error via CP autocorrelation ---- */
        double complex corr = 0.0;
        for (int n = 0; n < cp_len; n++) {
            corr += iq[sym_start + n] * conj(iq[sym_start + n + fft_size]);
        }
        if (cp_len > 0 && cabs(corr) > 0.0) {
            double angle = carg(corr);
            double f_err = angle * sample_rate_hz / (2.0 * M_PI * (double)fft_size);
            freq_err_sum += f_err;
            freq_err_count++;
        }

        /* ---- Extract this symbol's useful-part time samples ---- */
        double Pii = 0.0, Pqq = 0.0, Piq = 0.0;
        for (int n = 0; n < fft_size; n++) {
            double complex x = iq[use_start + n];
            double i_val = creal(x);
            double q_val = cimag(x);
            Pii += i_val * i_val;
            Pqq += q_val * q_val;
            Piq += i_val * q_val;
            sym[n] = x;
        }
        Pii /= fft_size;
        Pqq /= fft_size;
        Piq /= fft_size;

        /* ---- Envelope sample for burst-duration detection, below ----
         * Average power (I^2+Q^2) over this symbol's useful part -- already
         * computed for the IQ-imbalance calc, just re-used here as one
         * naturally-smoothed "envelope" point per symbol. */
        sym_power[s] = Pii + Pqq;

        /* ---- 2) IQ gain imbalance & quadrature error (this symbol) ---- */
        if (Pii > 0.0 && Pqq > 0.0) {
            double g = sqrt(Pqq / Pii);
            double gain_db = 20.0 * log10(g);

            double denom = sqrt(Pii * Pqq);
            double s_arg = Piq / denom;
            if (s_arg > 1.0)  s_arg = 1.0;   /* clamp for numerical safety */
            if (s_arg < -1.0) s_arg = -1.0;
            double phi_deg = asin(s_arg) * 180.0 / M_PI;

            gain_db_sum  += gain_db;
            quad_deg_sum += phi_deg;
            iq_count++;
        }

        /* ---- 3) Accumulate spectrum for flatness ---- */
        fft_recursive(sym, fft_size);
        for (int k = 0; k < fft_size; k++) {
            double mag = cabs(sym[k]);
            power_accum[k] += mag * mag;
        }
    }

    /* ---- Finalize spectral flatness margin ---- */
    double sum_active = 0.0;
    int    n_active    = 0;
    for (int k = 0; k < fft_size; k++) {
        if (is_active_subcarrier(k, fft_size)) {
            sum_active += power_accum[k] / n_sym;
            n_active++;
        }
    }
    double flatness_margin_db = NAN;
    if (n_active > 0 && sum_active > 0.0) {
        double mean_power = sum_active / n_active;
        double max_abs_dev = 0.0;
        for (int k = 0; k < fft_size; k++) {
            if (!is_active_subcarrier(k, fft_size)) continue;
            double p_k = power_accum[k] / n_sym;
            if (p_k <= 0.0) continue; /* avoid log(0); shouldn't normally happen */
            double dev_db = 10.0 * log10(p_k / mean_power);
            double a = fabs(dev_db);
            if (a > max_abs_dev) max_abs_dev = a;
        }
        flatness_margin_db = flatness_limit_db - max_abs_dev;
    }

    /* ---- Finalize Occupied Bandwidth (99% power bandwidth) ----
     * Reuses the same power_accum[] already built for the flatness
     * calculation above -- no extra FFTs needed. Walks every bin in
     * ASCENDING frequency order (not FFT natural order: bin k=0 is DC,
     * k=1..N/2-1 are positive frequencies, k=N/2..N-1 are negative
     * frequencies -fft_size/2..-1 -- so ascending frequency order visits
     * k=N/2..N-1 first, then k=0..N/2-1), skipping DC for the same reason
     * it's excluded from the flatness calc above: DC is typically
     * dominated by receiver LO leakage / DC offset in a real capture, not
     * actual signal content, and would bias the result. */
    double obw_hz = NAN, obw_low_hz = NAN, obw_high_hz = NAN;
    {
        double *obw_freq  = malloc((size_t)fft_size * sizeof(double));
        double *obw_power = malloc((size_t)fft_size * sizeof(double));
        int obw_n = 0;
        if (obw_freq && obw_power) {
            for (int sb = -fft_size / 2; sb < fft_size / 2; sb++) {
                if (sb == 0) continue; /* skip DC */
                int k = (sb >= 0) ? sb : sb + fft_size;
                obw_freq[obw_n]  = (double)sb * sample_rate_hz / (double)fft_size;
                obw_power[obw_n] = power_accum[k] / n_sym;
                obw_n++;
            }

            double obw_total = 0.0;
            for (int i = 0; i < obw_n; i++) obw_total += obw_power[i];

            if (obw_total > 0.0) {
                double target_low  = 0.005 * obw_total; /* 0.5% point  */
                double target_high = 0.995 * obw_total; /* 99.5% point */
                double cum = 0.0, prev_cum = 0.0;
                bool found_low = false, found_high = false;
                for (int i = 0; i < obw_n; i++) {
                    prev_cum = cum;
                    cum += obw_power[i];
                    double f_prev = (i == 0) ? obw_freq[0] : obw_freq[i - 1];
                    double f_cur  = obw_freq[i];
                    if (!found_low && cum >= target_low) {
                        double frac = (cum > prev_cum) ? (target_low - prev_cum) / (cum - prev_cum) : 0.0;
                        obw_low_hz = f_prev + frac * (f_cur - f_prev);
                        found_low = true;
                    }
                    if (!found_high && cum >= target_high) {
                        double frac = (cum > prev_cum) ? (target_high - prev_cum) / (cum - prev_cum) : 0.0;
                        obw_high_hz = f_prev + frac * (f_cur - f_prev);
                        found_high = true;
                        break;
                    }
                }
                if (found_low && found_high) obw_hz = obw_high_hz - obw_low_hz;
            }
        }
        free(obw_freq);
        free(obw_power);
    }

    /* ---- Finalize Burst Duration ----
     * See the doc comment on process_packet()'s burst_threshold_db
     * parameter in ofdm_features.h for the method and its caveats. */
    double burst_duration_s = NAN;
    long   burst_start_sample = -1, burst_end_sample = -1;
    {
        double floor_power = sym_power[0];
        for (int s = 1; s < n_sym; s++) {
            if (sym_power[s] < floor_power) floor_power = sym_power[s];
        }
        double threshold = floor_power * pow(10.0, burst_threshold_db / 10.0);

        int start_sym = -1, end_sym = -1;
        for (int s = 0; s < n_sym; s++) {
            if (sym_power[s] >= threshold) {
                if (start_sym < 0) start_sym = s;
                end_sym = s;
            }
        }
        if (start_sym >= 0) {
            burst_start_sample = offset + (long)start_sym * symbol_len;
            burst_end_sample   = offset + (long)(end_sym + 1) * symbol_len - 1;
            burst_duration_s   = (double)(end_sym - start_sym + 1) * symbol_len / sample_rate_hz;
        } else {
            fprintf(stderr, "Note: no symbol cleared the burst threshold "
                            "(%.1f dB above the weakest symbol) -- every "
                            "symbol had identical power; burst duration "
                            "not available\n", burst_threshold_db);
        }
    }

    free(power_accum);
    free(sym);
    free(sym_power);

    out->freq_error_hz_mean      = (freq_err_count > 0) ? freq_err_sum / freq_err_count : NAN;
    out->gain_imbalance_db_mean  = (iq_count > 0) ? gain_db_sum / iq_count : NAN;
    out->quad_error_deg_mean     = (iq_count > 0) ? quad_deg_sum / iq_count : NAN;
    out->flatness_margin_db      = flatness_margin_db;
    out->obw_hz                  = obw_hz;
    out->obw_low_hz              = obw_low_hz;
    out->obw_high_hz             = obw_high_hz;
    out->burst_duration_s        = burst_duration_s;
    out->burst_start_sample      = burst_start_sample;
    out->burst_end_sample        = burst_end_sample;
    out->n_symbols_used          = n_sym;

    return 0;
}

void print_ofdm_features(const ofdm_features_t *f) {
    printf("\n=== OFDM IQ Feature Extraction Results (%d symbols) ===\n",
           f->n_symbols_used);
    printf("IQ Gain Imbalance mean      : %10.4f dB\n",  f->gain_imbalance_db_mean);
    printf("IQ Quadrature Error mean    : %10.4f deg\n", f->quad_error_deg_mean);
    printf("Frequency Error mean        : %10.4f Hz\n",  f->freq_error_hz_mean);
    printf("Spectral Flatness Margin    : %10.4f dB\n",  f->flatness_margin_db);
    printf("Occupied Bandwidth (99%%)    : %10.4f Hz  (edges: %.1f Hz to %.1f Hz, "
           "relative to center)\n",
           f->obw_hz, f->obw_low_hz, f->obw_high_hz);
    printf("Burst Duration               : %10.6f s   (samples %ld to %ld)\n",
           f->burst_duration_s, f->burst_start_sample, f->burst_end_sample);
}

/* ---------------------------------------------------------------------
 * Schmidl & Cox CFO estimator. See the doc comment in ofdm_features.h.
 * O(n) sliding-window implementation: P(d) and R(d) are updated
 * incrementally instead of being recomputed with a fresh O(L) sum at
 * every candidate delay d.
 * ------------------------------------------------------------------- */
int estimate_cfo_schmidl_cox(const double complex *iq, long n_samples,
                              int fft_size, double sample_rate_hz,
                              double *freq_error_hz_out,
                              double *confidence_out,
                              long *best_delay_out) {
    int L = fft_size / 2;
    if (L <= 0 || n_samples < 2L) return -1;

    long search_len = n_samples - 2L; /* last valid candidate delay d */
    if (search_len < 0) return -1;

    /* P(d)  = sum_{m=0}^{L-1} conj(x[d+m]) * x[d+m+L]   (cross term)
     * R1(d) = sum_{m=0}^{L-1} |x[d+m]|^2                (first-half energy)
     * R2(d) = sum_{m=0}^{L-1} |x[d+m+L]|^2               (second-half energy)
     * M(d)  = |P(d)|^2 / (R1(d) * R2(d))
     * By Cauchy-Schwarz, |P(d)|^2 <= R1(d)*R2(d) always, so M(d) is
     * mathematically guaranteed to stay in [0,1] -- unlike normalizing by
     * R2(d)^2 alone (a version that looks equivalent when both halves have
     * equal energy, but can spike well above 1 -- and blow up when R2 is
     * small -- on ordinary noise where the two halves' energies differ).
     * Initialize P(0), R1(0), R2(0) directly over the first window (O(L)). */
    double complex P = 0.0;
    double R1 = 0.0, R2 = 0.0;
    for (int m = 0; m < L; m++) {
        P += conj(iq[m]) * iq[m + L];
        double mag1 = cabs(iq[m]);
        double mag2 = cabs(iq[m + L]);
        R1 += mag1 * mag1;
        R2 += mag2 * mag2;
    }

    double denom0 = R1 * R2;
    double best_metric = (denom0 > 0.0) ? (cabs(P) * cabs(P)) / denom0 : 0.0;
    double complex best_P = P;
    long   best_d = 0;

    /* Slide the window: d = 1 .. search_len, updating P, R1, R2 in O(1)
     * each step by dropping the term that falls off the front and adding
     * the one that enters at the back. */
    for (long d = 1; d <= search_len; d++) {
        double complex drop_term = conj(iq[d - 1]) * iq[d - 1 + L];
        double complex add_term  = conj(iq[d - 1 + L]) * iq[d - 1 + 2 * L];
        P += add_term - drop_term;

        double drop1 = cabs(iq[d - 1]);
        double add1  = cabs(iq[d - 1 + L]);
        R1 += add1 * add1 - drop1 * drop1;
        if (R1 < 0.0) R1 = 0.0; /* guard against float round-off drift */

        double drop2 = cabs(iq[d - 1 + L]);
        double add2  = cabs(iq[d - 1 + 2 * L]);
        R2 += add2 * add2 - drop2 * drop2;
        if (R2 < 0.0) R2 = 0.0;

        double denom = R1 * R2;
        double metric = (denom > 0.0) ? (cabs(P) * cabs(P)) / denom : 0.0;
        if (metric > best_metric) {
            best_metric = metric;
            best_P = P;
            best_d = d;
        }
    }

    double angle = carg(best_P);
    double f_err = angle * sample_rate_hz / (M_PI * (double)fft_size);

    *freq_error_hz_out = f_err;
    *confidence_out    = best_metric;
    if (best_delay_out) *best_delay_out = best_d;

    return 0;
}
