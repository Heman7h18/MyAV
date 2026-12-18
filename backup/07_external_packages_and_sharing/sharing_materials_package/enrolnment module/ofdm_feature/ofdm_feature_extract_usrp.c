/* =========================================================================
 * ofdm_feature_extract_usrp.c
 *
 * Streams live baseband IQ CONTINUOUSLY from a USRP B210 (via Ettus/NI's
 * UHD driver, C API) and repeatedly runs it through the SAME feature-
 * extraction core used by ofdm_feature_extract.c (shared in
 * ofdm_features.h/.c), so a live capture and a saved-file capture produce
 * identical numbers for the same air conditions:
 *
 *   1. IQ Gain Imbalance         -> mean, dB
 *   2. IQ Quadrature Error       -> mean, deg
 *   3. Frequency Error           -> mean, Hz
 *   4. Spectral Flatness Margin  -> dB
 *   5. Occupied Bandwidth        -> Hz (99% power bandwidth)
 *
 * This version streams FOREVER, printing one four-feature block per
 * "chunk" of `num_symbols` OFDM symbols, until you press Ctrl+C -- it
 * does not stop on its own. Ctrl+C is caught so the radio is told to
 * stop streaming and everything is cleaned up properly before exit,
 * rather than just being killed.
 *
 * See the big header comment in ofdm_feature_extract.c for the method
 * write-up (CP-correlation CFO estimator, blind IQ-imbalance estimator,
 * flatness-margin definition) and its caveats -- they all apply here too.
 *
 * -------------------------------------------------------------------------
 * PREREQUISITES ON THE MACHINE WITH THE B210 ATTACHED
 *   - UHD installed (driver + dev headers). On Windows: the official UHD
 *     installer from files.ettus.com, then point gcc at its include/lib
 *     folders (see BUILD below). On Ubuntu:
 *       sudo apt-get install libuhd-dev uhd-host
 *       sudo uhd_images_downloader        # fetches the B210 FPGA image
 *       uhd_find_devices                  # confirms the radio is seen
 *   - This program only talks to the B210 through UHD's C API (uhd.h);
 *     it does not depend on any GNU Radio / Python tooling.
 *
 * -------------------------------------------------------------------------
 * BUILD (Linux)
 *   gcc -O2 -std=c11 -o ofdm_feature_extract_usrp \
 *       ofdm_feature_extract_usrp.c ofdm_features.c -luhd -lm
 *
 * BUILD (Windows, MinGW/gcc, UHD installed to C:\Program Files\UHD)
 *   gcc -O2 -std=c11 -o ofdm_feature_extract_usrp.exe ^
 *       ofdm_feature_extract_usrp.c ofdm_features.c ^
 *       -I"C:\Program Files\UHD\include" -L"C:\Program Files\UHD\bin" ^
 *       -luhd -lm
 *   (If linking fails with "cannot find -luhd", UHD's .lib is MSVC-format;
 *    convert it once: cd into UHD's bin folder, run
 *    `gendef uhd.dll` then `dlltool -d uhd.def -l libuhd.a -D uhd.dll`,
 *    then link against that folder instead.)
 *   Make sure `C:\Program Files\UHD\bin` is on PATH at run time so
 *   uhd.dll can be found (e.g. $env:Path += ";C:\Program Files\UHD\bin").
 *
 * RUN
 *   ./ofdm_feature_extract_usrp <sample_rate_Hz> <center_freq_Hz> <gain_dB> \
 *         <fft_size> <cp_len> <num_symbols> \
 *         [flatness_limit_dB=4.0] [start_offset_samples=0] \
 *         [antenna=RX2] [device_args=""] [cfo_method=cp] \
 *         [noise_calib_samples=4000] [burst_threshold_dB=10.0] \
 *         [burst_hangover_samples=2000]
 *
 * BURST DETECTION / BURST DURATION
 *   Right after the initial `start_offset_samples` discard, the program
 *   grabs `noise_calib_samples` fresh samples and averages their power to
 *   estimate the noise floor -- do this during a quiet period (before your
 *   transmitter keys up) for a meaningful threshold. A simple energy
 *   detector then watches every buffer pulled off the radio: once the
 *   short-term power rises `burst_threshold_dB` above that noise floor, a
 *   burst is flagged as started; once it falls back below that line and
 *   STAYS below it for `burst_hangover_samples` samples in a row (so a
 *   brief power dip mid-burst, e.g. a null OFDM symbol, doesn't falsely
 *   split one burst into two), the burst is flagged as ended and its
 *   duration (in seconds, converted from the sample count via the actual
 *   sample rate) is printed immediately -- independent of the normal
 *   per-chunk feature prints, since burst edges won't generally line up
 *   with `num_symbols`-sized chunk boundaries. This is a plain energy
 *   detector, not a preamble/correlation-based one -- it can't tell a real
 *   burst from any other source of energy in-band, so point it at a quiet
 *   channel or expect false triggers on interference.
 *
 *   `cfo_method` (last argument) picks how Frequency Error is computed
 *   for every chunk: "cp" (default) is the blind CP-correlation estimator
 *   built into process_packet() -- no special training symbol needed.
 *   "sc" switches to the Schmidl & Cox estimator instead, which REQUIRES
 *   your transmitted waveform to contain an OFDM training symbol with two
 *   identical halves (data on even subcarriers only, odd zeroed, then
 *   IFFT) somewhere within each chunk's samples -- see the doc comment in
 *   ofdm_features.h. Each chunk prints a confidence value alongside the
 *   estimate when "sc" is used; well below ~0.5 means no real header was
 *   found in that chunk and the frequency number should not be trusted.
 *
 *   `num_symbols` here means "how many OFDM symbols per printed update",
 *   NOT a total capture length -- the program keeps looping, printing a
 *   fresh block of features for every `num_symbols`-symbol chunk it
 *   pulls off the radio, until you press Ctrl+C.
 *
 *   Example (200 kHz, 1 GHz carrier, 20 dB gain, 64-pt FFT, 16-sample CP,
 *   report every 400 symbols, skip 400 samples of startup transient once
 *   at the very beginning):
 *
 *   ./ofdm_feature_extract_usrp 200e3 1e9 20 64 16 400 4.0 400
 *
 * -------------------------------------------------------------------------
 * ABOUT THE ANTENNA PORT ("TX1"/"RX1" vs. what UHD actually calls them)
 *   Each B210 RF front-end physically has TWO SMA connectors, but UHD only
 *   knows them by two fixed antenna names -- there is no "RX1"/"TX1" in
 *   UHD's own vocabulary:
 *     "TX/RX"  -- the shared port. Can be used for TX OR RX, but not both
 *                 at the same instant. This was the program's OLD default
 *                 for RX, which is exactly why it collided with your
 *                 transmit chain: if something else (your transmitter) is
 *                 keyed up on "TX/RX", this program trying to also receive
 *                 on "TX/RX" (on the same channel) fights it for the port.
 *     "RX2"    -- the dedicated, receive-ONLY port. Nothing can transmit
 *                 on it, so it never collides with a transmitter using
 *                 "TX/RX".
 *   The fix below makes the program default to "RX2" for RX -- i.e. cable
 *   your receive antenna to the port labeled RX2 on the B210, and leave
 *   TX/RX free for your transmitter. If your board/cabling uses different
 *   physical labels ("RX1" printed on your enclosure, a breakout board,
 *   etc.), what matters is which UHD antenna name that physical port maps
 *   to -- confirm with `uhd_usrp_probe` (look under each channel's
 *   "Antennas" list) if unsure. You can always override it without
 *   recompiling via the 9th CLI argument, e.g.:
 *     ./ofdm_feature_extract_usrp 200e3 1e9 20 64 16 400 4.0 0 RX2
 *
 * -------------------------------------------------------------------------
 * WHAT THIS PROGRAM DOES
 *   1. Opens the B210 (uhd_usrp_make).
 *   2. Sets RX sample rate, center frequency, gain, antenna.
 *   3. Opens an RX streamer with host format "fc32" (32-bit float I/Q --
 *      exactly the cf32 layout ofdm_feature_extract.c reads from a file),
 *      over-the-wire format "sc16" (B210's native wire format).
 *   4. Issues a CONTINUOUS stream command (START_CONTINUOUS) -- the radio
 *      keeps producing samples indefinitely, not a fixed finite count.
 *   5. Discards `start_offset_samples` once, right at the start (e.g. to
 *      skip a startup transient or known preamble), then repeatedly:
 *        - pulls exactly `num_symbols * (fft_size + cp_len)` samples,
 *        - converts to double complex and calls process_packet(),
 *        - prints that chunk's four-feature summary,
 *      looping forever until Ctrl+C is pressed.
 *   6. On Ctrl+C: stops the continuous stream cleanly (STOP_CONTINUOUS),
 *      frees everything, and exits -- rather than being abruptly killed.
 *
 * TROUBLESHOOTING
 *   - "No devices found" from uhd_usrp_make: check `uhd_find_devices`,
 *     USB permissions/drivers, and that no other process (LabVIEW/niUSRP,
 *     GNU Radio, etc.) is holding the radio open.
 *   - Samples look like noise / all zero: the B210 needs a moment after
 *     set_rx_freq/set_rx_gain for the PLL/AGC to settle -- pad
 *     `start_offset_samples` generously if you're not gating capture to
 *     a known signal start time.
 *   - The feature-extraction chunking (num_symbols per printed update)
 *     still assumes OFDM symbols are back-to-back within each chunk, with
 *     no gaps -- the burst detector added above runs alongside it and
 *     reports burst start/end/duration, but it does NOT gate or resync
 *     process_packet()'s chunk boundaries to the detected burst edges. If
 *     your transmission is bursty (gaps between packets) rather than one
 *     continuous carrier, the printed impairment features for a chunk
 *     that spans a burst boundary will mix in-burst and dead-air samples
 *     -- the burst timestamps let you see when that's happening, but true
 *     per-burst-aligned feature extraction (only running process_packet()
 *     on the samples between a detected START and END) would need further
 *     changes -- ask if you want that.
 *   - The burst detector is a plain energy/threshold detector, not a
 *     preamble-correlation one: it can't distinguish your actual signal
 *     from any other in-band energy (interference, another transmitter),
 *     and its time resolution is one `samps_per_buff`-sized buffer (a few
 *     thousand samples), not one sample.
 *   - Ctrl+C seems to do nothing / takes a while: it's only checked
 *     between individual `recv()` calls (typically every few thousand
 *     samples), so there can be a brief delay before it takes effect --
 *     this is normal, not a hang.
 * =========================================================================
 */

/* Needed so <time.h> exposes nanosleep()/struct timespec under -std=c11
 * (strict C11 hides POSIX extensions unless this is defined first). */
#define _POSIX_C_SOURCE 199309L

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <complex.h>
#include <stdbool.h>
#include <time.h>
#include <signal.h>

#include <uhd.h>

#include "ofdm_features.h"

/* ---------------------------------------------------------------------
 * Ctrl+C handling: a plain signal handler just sets this flag; the main
 * loop checks it between recv() calls and breaks out cleanly instead of
 * being killed mid-stream. sig_atomic_t + volatile is the standard-safe
 * way to share a flag between a signal handler and normal code.
 * ------------------------------------------------------------------- */
static volatile sig_atomic_t g_stop_requested = 0;

static void handle_sigint(int sig) {
    (void)sig;
    g_stop_requested = 1;
}

/* Bail out with a UHD error string if `code` indicates failure. */
static void check_uhd(uhd_error code, const char *what) {
    if (code != UHD_ERROR_NONE) {
        char err_msg[512];
        uhd_get_last_error(err_msg, sizeof(err_msg));
        fprintf(stderr, "UHD error during %s: %s (code %d)\n", what, err_msg, (int)code);
        exit(EXIT_FAILURE);
    }
}

/* ---------------------------------------------------------------------
 * Plain energy-based burst detector. Not preamble/correlation-based --
 * it just watches short-term average power against a noise-floor-relative
 * threshold, with a hangover so a brief in-burst power dip (e.g. a low-
 * energy OFDM symbol) doesn't split one burst into two. Fed one arriving
 * UHD buffer at a time from inside recv_exact(), so its time resolution
 * is one `samps_per_buff` chunk (typically a few thousand samples), not
 * one sample -- fine enough to time bursts, not to catch single-sample
 * edges.
 * ------------------------------------------------------------------- */
typedef struct {
    double threshold_linear;   /* power threshold (linear, not dB) */
    long   hangover_samples;   /* how many consecutive below-threshold
                                 * samples end a burst */
    long   hangover_remaining; /* counts down while below threshold and
                                 * still inside the hangover window */
    bool   in_burst;
    long   burst_start_sample; /* absolute sample index (since detector
                                 * init) where the current/last burst
                                 * started */
    long   total_samples_seen; /* absolute sample counter, advances with
                                 * every buffer processed */
    double sample_rate_hz;
} burst_detector_t;

static void burst_detector_init(burst_detector_t *bd, double noise_floor_power,
                                 double threshold_db, long hangover_samples,
                                 double sample_rate_hz) {
    bd->threshold_linear    = noise_floor_power * pow(10.0, threshold_db / 10.0);
    bd->hangover_samples    = hangover_samples;
    bd->hangover_remaining  = 0;
    bd->in_burst            = false;
    bd->burst_start_sample  = 0;
    bd->total_samples_seen  = 0;
    bd->sample_rate_hz      = sample_rate_hz;
}

static void burst_detector_process_buffer(burst_detector_t *bd,
                                           const float complex *buf, size_t n) {
    if (n == 0) return;

    double sum_power = 0.0;
    for (size_t i = 0; i < n; i++) {
        double mag = cabsf(buf[i]);
        sum_power += mag * mag;
    }
    double avg_power = sum_power / (double)n;

    if (avg_power >= bd->threshold_linear) {
        if (!bd->in_burst) {
            bd->in_burst           = true;
            bd->burst_start_sample = bd->total_samples_seen;
            printf("\n[Burst] START at sample %ld (t=%.6f s)\n",
                   bd->burst_start_sample,
                   bd->burst_start_sample / bd->sample_rate_hz);
        }
        bd->hangover_remaining = bd->hangover_samples; /* reset the hold */
    } else if (bd->in_burst) {
        bd->hangover_remaining -= (long)n;
        if (bd->hangover_remaining <= 0) {
            long burst_end_sample = bd->total_samples_seen + (long)n;
            long burst_len        = burst_end_sample - bd->burst_start_sample;
            double duration_s     = (double)burst_len / bd->sample_rate_hz;
            printf("[Burst] END at sample %ld (t=%.6f s) -- duration %.6f s "
                   "(%ld samples)\n",
                   burst_end_sample, burst_end_sample / bd->sample_rate_hz,
                   duration_s, burst_len);
            bd->in_burst = false;
        }
    }

    bd->total_samples_seen += (long)n;
}

/* Pull exactly `count` samples from the streamer into `out` (an array of
 * `count` float complex). Returns the number actually received, which is
 * < count only if Ctrl+C was pressed mid-fill or a real streaming error
 * occurred (checked via *out_error). If `bd` is non-NULL, every buffer
 * actually received from the radio is also fed to the burst detector as
 * it arrives (so burst edges are timed at buffer granularity, independent
 * of how big the caller's overall `count` request is). Pass NULL for `bd`
 * to skip burst detection for this call (e.g. during noise-floor
 * calibration, before the detector even has a threshold yet). */
static long recv_exact(uhd_rx_streamer_handle rx_streamer, uhd_rx_metadata_handle *md,
                        size_t samps_per_buff, float complex *out, long count,
                        double timeout_s, bool *out_error, burst_detector_t *bd) {
    long received = 0;
    *out_error = false;
    while (received < count && !g_stop_requested) {
        size_t want = samps_per_buff;
        long remaining = count - received;
        if ((long)want > remaining) want = (size_t)remaining;

        void *buffs_ptr[1];
        buffs_ptr[0] = (void *)(out + received);

        size_t num_rx_samps = 0;
        uhd_error rc = uhd_rx_streamer_recv(rx_streamer, buffs_ptr, want, md,
                                             timeout_s, false, &num_rx_samps);
        check_uhd(rc, "rx_streamer_recv");

        uhd_rx_metadata_error_code_t err_code;
        uhd_rx_metadata_error_code(*md, &err_code);
        if (err_code != UHD_RX_METADATA_ERROR_CODE_NONE) {
            fprintf(stderr, "Warning: RX metadata error code %d after %ld samples\n",
                    (int)err_code, received);
            if (num_rx_samps == 0) {
                *out_error = true;
                break; /* avoid spinning forever on a stall */
            }
        }

        if (bd != NULL && num_rx_samps > 0) {
            burst_detector_process_buffer(bd, out + received, num_rx_samps);
        }

        received += (long)num_rx_samps;
    }
    return received;
}

int main(int argc, char **argv) {
    if (argc < 7) {
        fprintf(stderr,
            "Usage: %s <sample_rate_Hz> <center_freq_Hz> <gain_dB> "
            "<fft_size> <cp_len> <num_symbols_per_update> "
            "[flatness_limit_dB=4.0] [start_offset_samples=0] "
            "[antenna=RX2] [device_args=\"\"] [cfo_method=cp|sc] "
            "[noise_calib_samples=4000] [burst_threshold_dB=10.0] "
            "[burst_hangover_samples=2000]\n", argv[0]);
        return EXIT_FAILURE;
    }

    double sample_rate_hz    = atof(argv[1]);
    double center_freq_hz    = atof(argv[2]);
    double gain_db           = atof(argv[3]);
    int    fft_size          = atoi(argv[4]);
    int    cp_len            = atoi(argv[5]);
    long   num_symbols       = atol(argv[6]);
    double flatness_limit_db = (argc > 7)  ? atof(argv[7]) : 4.0;
    long   offset            = (argc > 8)  ? atol(argv[8]) : 0;
    const char *antenna      = (argc > 9)  ? argv[9]  : "RX2";
    const char *device_args  = (argc > 10) ? argv[10] : "";
    const char *cfo_method   = (argc > 11) ? argv[11] : "cp";
    long   noise_calib_samples   = (argc > 12) ? atol(argv[12]) : 4000;
    double burst_threshold_db    = (argc > 13) ? atof(argv[13]) : 10.0;
    long   burst_hangover_samples = (argc > 14) ? atol(argv[14]) : 2000;

    if (fft_size <= 0 || cp_len < 0 || num_symbols <= 0) {
        fprintf(stderr, "Error: fft_size/cp_len/num_symbols out of range\n");
        return EXIT_FAILURE;
    }
    if (strcmp(cfo_method, "cp") != 0 && strcmp(cfo_method, "sc") != 0) {
        fprintf(stderr, "Error: cfo_method must be 'cp' or 'sc' (got '%s')\n", cfo_method);
        return EXIT_FAILURE;
    }
    if (noise_calib_samples <= 0 || burst_hangover_samples <= 0) {
        fprintf(stderr, "Error: noise_calib_samples/burst_hangover_samples must be > 0\n");
        return EXIT_FAILURE;
    }

    signal(SIGINT, handle_sigint);

    long symbol_len = (long)fft_size + (long)cp_len;
    long chunk_len  = num_symbols * symbol_len; /* samples per printed update */

    /* ---- 1) Open the B210 ---- */
    uhd_usrp_handle usrp;
    check_uhd(uhd_usrp_make(&usrp, device_args), "uhd_usrp_make (opening B210)");

    size_t chan = 0;

    /* ---- 2) Configure RX rate / frequency / gain / antenna ---- */
    check_uhd(uhd_usrp_set_rx_rate(usrp, sample_rate_hz, chan), "set_rx_rate");

    double actual_rate = 0.0;
    uhd_usrp_get_rx_rate(usrp, chan, &actual_rate);
    if (fabs(actual_rate - sample_rate_hz) > 1.0) {
        fprintf(stderr, "Note: requested %.3f Hz, B210 actually set %.3f Hz "
                        "(the actual rate is used for Hz-scaled results below)\n",
                sample_rate_hz, actual_rate);
    }

    uhd_tune_request_t tune_request;
    tune_request.target_freq     = center_freq_hz;
    tune_request.rf_freq_policy  = UHD_TUNE_REQUEST_POLICY_AUTO;
    tune_request.rf_freq         = 0.0;
    tune_request.dsp_freq_policy = UHD_TUNE_REQUEST_POLICY_AUTO;
    tune_request.dsp_freq        = 0.0;
    tune_request.args            = "";
    uhd_tune_result_t tune_result;
    check_uhd(uhd_usrp_set_rx_freq(usrp, &tune_request, chan, &tune_result), "set_rx_freq");

    check_uhd(uhd_usrp_set_rx_gain(usrp, gain_db, chan, ""), "set_rx_gain");
    check_uhd(uhd_usrp_set_rx_antenna(usrp, antenna, chan), "set_rx_antenna");

    /* Let LO/AGC settle before streaming. */
    struct timespec settle = { .tv_sec = 0, .tv_nsec = 200 * 1000 * 1000L };
    nanosleep(&settle, NULL);

    /* ---- 3) Open an RX streamer: host format fc32, wire format sc16 ---- */
    uhd_stream_args_t stream_args;
    stream_args.cpu_format = "fc32";
    stream_args.otw_format = "sc16";
    stream_args.args       = "";
    size_t channel_list[1]  = { chan };
    stream_args.channel_list = channel_list;
    stream_args.n_channels   = 1;

    uhd_rx_streamer_handle rx_streamer;
    check_uhd(uhd_rx_streamer_make(&rx_streamer), "uhd_rx_streamer_make");
    check_uhd(uhd_usrp_get_rx_stream(usrp, &stream_args, rx_streamer), "get_rx_stream");

    size_t samps_per_buff = 0;
    check_uhd(uhd_rx_streamer_max_num_samps(rx_streamer, &samps_per_buff), "max_num_samps");

    uhd_rx_metadata_handle md;
    check_uhd(uhd_rx_metadata_make(&md), "rx_metadata_make");

    /* ---- 4) Issue a CONTINUOUS stream command (runs until told to stop) ---- */
    uhd_stream_cmd_t stream_cmd;
    stream_cmd.stream_mode   = UHD_STREAM_MODE_START_CONTINUOUS;
    stream_cmd.num_samps     = 0; /* ignored in continuous mode */
    stream_cmd.stream_now    = true;
    stream_cmd.time_spec_full_secs = 0;
    stream_cmd.time_spec_frac_secs = 0.0;
    check_uhd(uhd_rx_streamer_issue_stream_cmd(rx_streamer, &stream_cmd), "issue_stream_cmd");

    printf("Streaming continuously (rate=%.0f Hz, center=%.0f Hz, gain=%.1f dB). "
           "Press Ctrl+C to stop.\n",
           actual_rate > 0.0 ? actual_rate : sample_rate_hz, center_freq_hz, gain_db);

    const double timeout_s = 3.0;

    /* One-time discard of the initial offset (startup transient/preamble). */
    if (offset > 0) {
        float complex *discard = malloc(samps_per_buff * sizeof(float complex));
        if (!discard) {
            fprintf(stderr, "Error: out of memory allocating discard buffer\n");
            return EXIT_FAILURE;
        }
        long to_discard = offset;
        bool err = false;
        while (to_discard > 0 && !g_stop_requested) {
            long this_round = (to_discard < (long)samps_per_buff) ? to_discard : (long)samps_per_buff;
            long got = recv_exact(rx_streamer, &md, samps_per_buff, discard, this_round, timeout_s, &err, NULL);
            to_discard -= got;
            if (err || got == 0) break;
        }
        free(discard);
    }

    /* ---- Noise-floor calibration for the burst detector ----
     * Grabs a fresh block of samples (right after the offset discard, so
     * ideally during a quiet/no-transmission period) and averages their
     * power to use as the burst detector's noise-floor reference. */
    burst_detector_t bd;
    if (!g_stop_requested) {
        float complex *calib = malloc((size_t)noise_calib_samples * sizeof(float complex));
        if (!calib) {
            fprintf(stderr, "Error: out of memory allocating noise-calibration buffer\n");
            return EXIT_FAILURE;
        }
        bool err = false;
        long got = recv_exact(rx_streamer, &md, samps_per_buff, calib, noise_calib_samples,
                               timeout_s, &err, NULL);
        double noise_floor_power = 0.0;
        if (got > 0) {
            double sum_power = 0.0;
            for (long i = 0; i < got; i++) {
                double mag = cabsf(calib[i]);
                sum_power += mag * mag;
            }
            noise_floor_power = sum_power / (double)got;
        }
        free(calib);

        double effective_rate = actual_rate > 0.0 ? actual_rate : sample_rate_hz;
        burst_detector_init(&bd, noise_floor_power, burst_threshold_db,
                             burst_hangover_samples, effective_rate);
        printf("Noise floor calibrated from %ld samples: avg power %.6g "
               "(burst threshold: %.6g, %.1f dB above noise floor)\n",
               got, noise_floor_power, bd.threshold_linear, burst_threshold_db);
    } else {
        burst_detector_init(&bd, 0.0, burst_threshold_db, burst_hangover_samples,
                             actual_rate > 0.0 ? actual_rate : sample_rate_hz);
    }

    /* ---- 5) Main loop: pull one chunk, extract features, print, repeat ---- */
    float complex   *raw = malloc((size_t)chunk_len * sizeof(float complex));
    double complex   *iq = malloc((size_t)chunk_len * sizeof(double complex));
    if (!raw || !iq) {
        fprintf(stderr, "Error: out of memory allocating %ld-sample chunk buffer\n", chunk_len);
        free(raw); free(iq);
        return EXIT_FAILURE;
    }

    long chunk_index = 0;
    while (!g_stop_requested) {
        bool err = false;
        long received = recv_exact(rx_streamer, &md, samps_per_buff, raw, chunk_len, timeout_s, &err, &bd);

        if (g_stop_requested) break; /* Ctrl+C hit mid-chunk: stop, don't process a partial chunk */

        if (received < chunk_len) {
            fprintf(stderr, "Warning: chunk %ld only got %ld of %ld samples, skipping it\n",
                    chunk_index, received, chunk_len);
            if (err) break; /* a real stall/error, not just Ctrl+C -- stop for good */
            continue;
        }

        for (long n = 0; n < chunk_len; n++) {
            iq[n] = (double)crealf(raw[n]) + I * (double)cimagf(raw[n]);
        }

        ofdm_features_t feat;
        int rc = process_packet(iq, chunk_len, 0, fft_size, cp_len,
                                 actual_rate > 0.0 ? actual_rate : sample_rate_hz,
                                 flatness_limit_db, burst_threshold_db, &feat);
        if (rc == 0) {
            if (strcmp(cfo_method, "sc") == 0) {
                double sc_freq_err, sc_confidence;
                long   sc_delay;
                int sc_rc = estimate_cfo_schmidl_cox(iq, chunk_len, fft_size,
                                                      actual_rate > 0.0 ? actual_rate : sample_rate_hz,
                                                      &sc_freq_err, &sc_confidence, &sc_delay);
                if (sc_rc == 0) {
                    printf("\n[Schmidl & Cox] chunk %ld: header found at sample %ld, "
                           "confidence %.3f", chunk_index, sc_delay, sc_confidence);
                    feat.freq_error_hz_mean = sc_freq_err;
                } else {
                    fprintf(stderr, "Warning: Schmidl & Cox failed on chunk %ld "
                                    "(chunk too short); keeping CP-correlation estimate\n",
                            chunk_index);
                }
            }
            printf("\n--- chunk %ld (%ld samples) ---", chunk_index, received);
            print_ofdm_features(&feat);
        } else {
            fprintf(stderr, "Warning: feature extraction failed on chunk %ld\n", chunk_index);
        }

        chunk_index++;
    }

    /* ---- 6) Clean shutdown ---- */
    if (bd.in_burst) {
        long open_len = bd.total_samples_seen - bd.burst_start_sample;
        printf("\n[Burst] still active at shutdown -- ran at least %.6f s "
               "(%ld samples) before Ctrl+C, never saw it end\n",
               (double)open_len / bd.sample_rate_hz, open_len);
    }
    printf("\nStopping (Ctrl+C received) -- shutting down cleanly...\n");

    uhd_stream_cmd_t stop_cmd;
    stop_cmd.stream_mode = UHD_STREAM_MODE_STOP_CONTINUOUS;
    stop_cmd.num_samps = 0;
    stop_cmd.stream_now = true;
    stop_cmd.time_spec_full_secs = 0;
    stop_cmd.time_spec_frac_secs = 0.0;
    uhd_rx_streamer_issue_stream_cmd(rx_streamer, &stop_cmd); /* best-effort, don't abort on error here */

    free(raw);
    free(iq);
    uhd_rx_metadata_free(&md);
    uhd_rx_streamer_free(&rx_streamer);
    uhd_usrp_free(&usrp);

    printf("Processed %ld chunk(s) total. Goodbye.\n", chunk_index);
    return EXIT_SUCCESS;
}
