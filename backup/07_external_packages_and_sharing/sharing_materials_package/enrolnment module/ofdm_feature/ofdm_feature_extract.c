/* =========================================================================
 * ofdm_feature_extract.c
 *
 * Extracts five RF impairment / signal-quality features from a captured
 * OFDM baseband IQ packet SAVED IN A FILE:
 *
 *   1. IQ Gain Imbalance         -> mean, dB
 *   2. IQ Quadrature Error       -> mean, deg
 *   3. Frequency Error           -> mean, Hz
 *   4. Spectral Flatness Margin  -> dB
 *   5. Occupied Bandwidth        -> Hz (99% power bandwidth)
 *
 * For LIVE acquisition straight from a USRP B210, see
 * ofdm_feature_extract_usrp.c instead -- it uses the same algorithm
 * (shared via ofdm_features.h/.c) but streams samples from the radio
 * through UHD rather than reading a file.
 *
 * -------------------------------------------------------------------------
 * INPUT FILE FORMAT
 *   Raw binary file of interleaved 32-bit float IQ samples (baseband,
 *   after down-conversion / decimation to the OFDM symbol rate):
 *       I0, Q0, I1, Q1, I2, Q2, ...
 *   This is what GNU Radio / most SDR tools call "cf32" / "fc32".
 *
 *   If your capture is int16 ("sc16"), convert it first, e.g. in Python:
 *       import numpy as np
 *       x = np.fromfile("in.sc16", dtype=np.int16).astype(np.float32)
 *       x = x / 32768.0
 *       x.tofile("in.cf32")
 *
 * -------------------------------------------------------------------------
 * MODEL / METHOD NOTES  (read this before trusting the numbers)
 *
 *   Packet structure assumed:
 *     [ optional preamble/sync samples, skipped via --offset ]
 *     [ symbol 0: CP (cp_len) + useful part (fft_size) ]
 *     [ symbol 1: CP (cp_len) + useful part (fft_size) ]
 *     ...
 *   fft_size MUST be a power of two (64,128,256,512,1024,2048,4096,...),
 *   which covers essentially every real OFDM standard.
 *
 *   1) Frequency error (Hz): classic cyclic-prefix correlation estimator.
 *      For each symbol, correlate the CP against the identical tail
 *      samples at the end of the useful part:
 *          corr = sum_{n=0}^{cp_len-1} r[n] * conj(r[n+fft_size])
 *      The phase of corr, scaled by Fs/(2*pi*fft_size), is the residual
 *      carrier frequency offset for that symbol. This is unambiguous only
 *      within +/- half a subcarrier spacing (Fs/(2*fft_size)); it captures
 *      fine/residual CFO, not gross integer-subcarrier offsets.
 *
 *   2) IQ gain imbalance & quadrature error: blind 2nd-order-statistics
 *      estimator applied to the raw (pre-FFT) time-domain baseband
 *      samples of each symbol's useful part. Model:
 *          i(t) = i0(t)
 *          q(t) = g * ( sin(phi)*i0(t) + cos(phi)*q0(t) )
 *      where i0,q0 are the ideal (balanced) components, assumed
 *      approximately zero-mean, equal-power and uncorrelated -- a good
 *      approximation for a wideband OFDM waveform with many independent
 *      subcarriers (central-limit / circular-symmetry argument). Then:
 *          Pii = E[i^2], Pqq = E[q^2], Piq = E[i*q]
 *          g   = sqrt(Pqq/Pii)                    -> gain_dB = 20*log10(g)
 *          phi = asin( Piq / sqrt(Pii*Pqq) )       -> degrees
 *      Computed per symbol, then averaged ("mean") over the packet.
 *
 *   3) Spectral flatness margin (dB): per symbol, FFT the useful part,
 *      accumulate |X_k|^2 over all symbols and all "active" subcarriers
 *      (by default: every bin except DC -- edit is_active_subcarrier()
 *      in ofdm_features.c to match your standard's actual data+pilot
 *      subcarrier map, e.g. 802.11a/g: bins -26..-1 and 1..26). Normalize
 *      to the mean power over the active set, express each bin's
 *      deviation in dB, and report:
 *          margin_dB = flatness_limit_dB - max(|deviation_dB|)
 *      Positive => passes with that many dB of margin to your spec line;
 *      negative => exceeds the limit by that many dB.
 *
 *   4) Occupied Bandwidth (Hz): 99%-power bandwidth, reusing the same
 *      per-bin power spectrum accumulated for the flatness margin above
 *      (no extra FFTs). Bins are walked in ascending frequency order (DC
 *      excluded, same reasoning as the flatness calc -- DC is typically
 *      dominated by receiver LO leakage, not signal content), a running
 *      cumulative-power sum is built, and the two frequencies where that
 *      cumulative sum crosses 0.5% and 99.5% of the total are found (by
 *      linear interpolation between the two straddling bins). OBW is the
 *      gap between those two crossing points -- by construction, exactly
 *      99% of the analyzed power lies between them. This is the same
 *      definition used by RFmx's OBW measurement and most spectrum/VSA
 *      tools (per FCC Part 15/97). Caveats: (a) resolution is limited to
 *      one FFT bin (sample_rate_Hz / fft_size) -- coarse for a small
 *      fft_size; (b) since the analyzed span here is exactly your capture
 *      bandwidth (the per-symbol FFT covers only the nominal channel, not
 *      extra guard band), OBW will read close to the full captured span
 *      unless you deliberately capture at a HIGHER sample rate than the
 *      OFDM signal's nominal bandwidth (oversampling) so the spectral
 *      skirts/out-of-channel leakage actually have room to show up in the
 *      FFT -- without that headroom this number mostly just confirms your
 *      signal fills the channel, it won't catch out-of-band emissions.
 *
 * -------------------------------------------------------------------------
 * BUILD
 *   gcc -O2 -std=c11 -o ofdm_feature_extract \
 *       ofdm_feature_extract.c ofdm_features.c -lm
 *
 * RUN
 *   ./ofdm_feature_extract <iq_file.cf32> <sample_rate_Hz> <fft_size> \
 *         <cp_len> [flatness_limit_dB=4.0] [start_offset_samples=0] \
 *         [cfo_method=cp]
 *
 *   Example (802.11a-like OFDM, 20 MHz, 64-pt FFT, 16-sample CP):
 *   ./ofdm_feature_extract capture.cf32 20e6 64 16 4.0 0
 *
 *   `cfo_method` picks how Frequency Error is computed:
 *     cp  (default) - blind CP-correlation estimator (process_packet()'s
 *                      built-in method). Works on ordinary data symbols,
 *                      no special training symbol needed in the waveform.
 *     sc             - Schmidl & Cox estimator (estimate_cfo_schmidl_cox()).
 *                      REQUIRES your transmitted waveform to contain,
 *                      somewhere in this file, an OFDM training symbol
 *                      with two identical halves (data only on even
 *                      subcarriers, odd zeroed, then IFFT) -- see the doc
 *                      comment in ofdm_features.h. Prints a confidence
 *                      value alongside the estimate; if it's well below
 *                      ~0.5, no real header was found and the frequency
 *                      number should not be trusted.
 *
 *   Example using Schmidl & Cox on a file that contains such a header:
 *   ./ofdm_feature_extract capture.cf32 20e6 64 16 4.0 0 sc
 * =========================================================================
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>

#include "ofdm_features.h"

/* ---------------------------------------------------------------------
 * Load interleaved float32 I/Q samples from a raw binary file.
 * Returns malloc'd array of double complex and sets *n_samples.
 * ------------------------------------------------------------------- */
static double complex *load_iq_file(const char *path, long *n_samples) {
    FILE *f = fopen(path, "rb");
    if (!f) {
        fprintf(stderr, "Error: cannot open '%s': %s\n", path, strerror(errno));
        return NULL;
    }

    if (fseek(f, 0, SEEK_END) != 0) { fclose(f); return NULL; }
    long bytes = ftell(f);
    rewind(f);

    long n_floats = bytes / (long)sizeof(float);
    long n = n_floats / 2; /* I/Q pairs */
    if (n <= 0) {
        fprintf(stderr, "Error: file '%s' has no usable IQ samples\n", path);
        fclose(f);
        return NULL;
    }

    float *raw = malloc((size_t)(n * 2) * sizeof(float));
    double complex *iq = malloc((size_t)n * sizeof(double complex));
    if (!raw || !iq) {
        fprintf(stderr, "Error: out of memory reading '%s'\n", path);
        free(raw); free(iq); fclose(f);
        return NULL;
    }

    size_t got = fread(raw, sizeof(float), (size_t)(n * 2), f);
    fclose(f);
    if (got != (size_t)(n * 2)) {
        fprintf(stderr, "Warning: expected %ld floats, read %zu\n", n * 2, got);
        n = (long)(got / 2);
    }

    for (long i = 0; i < n; i++) {
        iq[i] = (double)raw[2 * i] + I * (double)raw[2 * i + 1];
    }
    free(raw);

    *n_samples = n;
    return iq;
}

int main(int argc, char **argv) {
    if (argc < 5) {
        fprintf(stderr,
            "Usage: %s <iq_file.cf32> <sample_rate_Hz> <fft_size> <cp_len> "
            "[flatness_limit_dB=4.0] [start_offset_samples=0] "
            "[cfo_method=cp|sc] [burst_threshold_dB=10.0]\n", argv[0]);
        return EXIT_FAILURE;
    }

    const char *path        = argv[1];
    double sample_rate_hz    = atof(argv[2]);
    int    fft_size          = atoi(argv[3]);
    int    cp_len            = atoi(argv[4]);
    double flatness_limit_db = (argc > 5) ? atof(argv[5]) : 4.0;
    long   offset            = (argc > 6) ? atol(argv[6]) : 0;
    const char *cfo_method   = (argc > 7) ? argv[7] : "cp";
    double burst_threshold_db = (argc > 8) ? atof(argv[8]) : 10.0;

    if (strcmp(cfo_method, "cp") != 0 && strcmp(cfo_method, "sc") != 0) {
        fprintf(stderr, "Error: cfo_method must be 'cp' or 'sc' (got '%s')\n", cfo_method);
        return EXIT_FAILURE;
    }

    long n_samples = 0;
    double complex *iq = load_iq_file(path, &n_samples);
    if (!iq) return EXIT_FAILURE;

    printf("Loaded %ld IQ samples from '%s'\n", n_samples, path);

    ofdm_features_t feat;
    int rc = process_packet(iq, n_samples, offset, fft_size, cp_len,
                             sample_rate_hz, flatness_limit_db,
                             burst_threshold_db, &feat);
    if (rc != 0) { free(iq); return EXIT_FAILURE; }

    if (strcmp(cfo_method, "sc") == 0) {
        double sc_freq_err, sc_confidence;
        long   sc_delay;
        int sc_rc = estimate_cfo_schmidl_cox(iq + offset, n_samples - offset,
                                              fft_size, sample_rate_hz,
                                              &sc_freq_err, &sc_confidence, &sc_delay);
        if (sc_rc == 0) {
            printf("\n[Schmidl & Cox] header found at sample offset %ld "
                   "(relative to --offset), confidence %.3f (near 1.0 = strong match, "
                   "well below 0.5 = probably no real header present)\n",
                   sc_delay, sc_confidence);
            feat.freq_error_hz_mean = sc_freq_err; /* override the CP-based estimate */
        } else {
            fprintf(stderr, "Warning: Schmidl & Cox estimator failed (block too short); "
                            "keeping the CP-correlation frequency error instead.\n");
        }
    }

    free(iq);
    print_ofdm_features(&feat);
    return EXIT_SUCCESS;
}
