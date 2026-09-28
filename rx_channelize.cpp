// rx_channelize.cpp -- PASSIVE RX chain through the 1:16 PFB channelizer.
//
//   Radio_1 (SBX slot B, RX2) -> DDC_0 (decim) -> pfbchannelizer_0 -> host
//
// --bypass omits the channelizer:
//   Radio_1 -> DDC_0 -> host          (raw sc16; amplitude is MEANINGFUL here)
//
// Why bypass matters: the channelizer's BFP stage normalises the mantissa and
// puts the scale in the block exponent, which lives in m_axis_tuser -- left
// UNCONNECTED at noc_block_channelizer.v:342.  So absolute level cannot be
// measured from channelized output.  Set gains in --bypass, then channelize.
//
// There is no TX path in this program.  Passive only.
//
// Build (rfnoc3 env):
//   g++ -std=c++14 rx_channelize.cpp -o rx_channelize \
//       -I$CONDA_PREFIX/include -L$CONDA_PREFIX/lib -luhd -lpthread \
//       -Wl,-rpath,$CONDA_PREFIX/lib

#include <uhd/device3.hpp>
#include <uhd/rfnoc/block_id.hpp>
#include <uhd/rfnoc/graph.hpp>
#include <uhd/rfnoc/radio_ctrl.hpp>
#include <uhd/rfnoc/ddc_block_ctrl.hpp>
#include <uhd/stream.hpp>
#include <uhd/types/stream_cmd.hpp>
#include <uhd/utils/safe_main.hpp>

#include <zmq.h>

#include <atomic>
#include <chrono>
#include <csignal>
#include <complex>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

// ---- channelizer register map (noc_block_channelizer.v:134-151) ------------
static const uint32_t SR_FFT_SIZE         = 129;
static const uint32_t SR_AVG_LEN          = 130;  // no setreg in XML -- C7
static const uint32_t SR_RELOAD           = 131;  // PFB coefficient stream
static const uint32_t SR_RELOAD_LAST      = 132;  // writing here asserts tlast
static const uint32_t SR_MASK_RELOAD      = 133;
static const uint32_t SR_MASK_RELOAD_LAST = 134;
static const uint32_t SR_PKT_SIZE         = 135;
static const uint32_t RB_NUM_TAPS         = 128;

// ---- configuration proven in Stage 4 --------------------------------------
static const uint32_t CFG_FFT_SIZE = 16;
static const uint32_t CFG_AVG_LEN  = 128;
// 4*PL + 8 <= 1472 (max frame) => PL <= 366.  352 = 16*22 -> whole frames.
static const uint32_t CFG_PKT_SIZE = 352;

static const double MASTER_CLOCK = 200e6;   // X310, fixed

static std::vector<int32_t> load_taps(const std::string& p) {
    std::ifstream f(p, std::ios::binary);
    if (!f) throw std::runtime_error("cannot open tap file: " + p);
    std::vector<int32_t> v;
    unsigned char b[4];
    while (f.read(reinterpret_cast<char*>(b), 4))   // big-endian int32
        v.push_back(int32_t((uint32_t(b[0])<<24)|(uint32_t(b[1])<<16)|
                            (uint32_t(b[2])<<8)|uint32_t(b[3])));
    return v;
}

static std::vector<uint32_t> load_mask(const std::string& p) {
    std::ifstream f(p, std::ios::binary);
    if (!f) throw std::runtime_error("cannot open mask file: " + p);
    std::vector<uint32_t> v;
    unsigned char b[4];
    while (f.read(reinterpret_cast<char*>(b), 4))
        v.push_back((uint32_t(b[0])<<24)|(uint32_t(b[1])<<16)|
                    (uint32_t(b[2])<<8)|uint32_t(b[3]));
    return v;
}

static std::atomic<bool> g_stop(false);
static void on_sigint(int) { g_stop = true; }

int UHD_SAFE_MAIN(int argc, char* argv[])
{
    std::signal(SIGINT, on_sigint);
    std::setvbuf(stdout, nullptr, _IOLBF, 0);   // line-buffer: survive SIGTERM

    std::string out = "rx_capture.bin", taps_path, mask_path;
    int inst = 0;        // pfbchannelizer_<inst>
    int radio_idx = 1;   // Radio_1 by default (SBX slot B), as before
    double freq = 445.5e6, gain = 0.0, rate = 2e6, secs = 5.0;
    bool bypass = false;
    std::string zmq_ep;                 // e.g. tcp://127.0.0.1:5555
    bool want_file = false;

    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto next = [&]{ return std::string(argv[++i]); };
        if      (a == "--out")  { out = next(); want_file = true; }
        else if (a == "--zmq")    zmq_ep    = next();
        else if (a == "--inst")   inst      = std::stoi(next());  // channelizer instance 0..3
        else if (a == "--radio")  radio_idx = std::stoi(next());  // Radio_0 or Radio_1
        else if (a == "--freq")   freq      = std::stod(next());
        else if (a == "--gain")   gain      = std::stod(next());
        else if (a == "--rate")   rate      = std::stod(next());
        else if (a == "--secs")   secs      = std::stod(next());
        else if (a == "--taps")   taps_path = next();
        else if (a == "--mask")   mask_path = next();
        else if (a == "--bypass") bypass    = true;
        else { std::printf("unknown arg: %s\n", a.c_str()); return EXIT_FAILURE; }
    }

    const int decim = int(MASTER_CLOCK / rate + 0.5);
    std::printf("=== PASSIVE RX %s ===\n", bypass ? "(BYPASS: no channelizer)"
                                                  : "(through 1:16 channelizer)");
    std::printf("  centre %.6f MHz   rate %.6f MS/s   decim %d   rx gain %.1f dB\n",
                freq/1e6, rate/1e6, decim, gain);
    if (!bypass)
        std::printf("  spacing %.3f kHz   per-channel %.3f kS/s\n",
                    rate/16.0/1e3, 2.0*rate/16.0/1e3);

    // ---- open device, get block controllers -------------------------------
    auto dev = uhd::device3::make(uhd::device_addr_t("type=x300,addr=192.168.10.2"));
    // Multi-instance aware: --inst selects pfbchannelizer_<N>, --radio selects Radio_<N>.
    const uhd::rfnoc::block_id_t RADIO("0/Radio_" + std::to_string(radio_idx)),
                                 DDC("0/DDC_0"),
                                 CHAN("0/pfbchannelizer_" + std::to_string(inst));

    auto radio = dev->get_block_ctrl<uhd::rfnoc::radio_ctrl>(RADIO);
    auto ddc   = dev->get_block_ctrl<uhd::rfnoc::ddc_block_ctrl>(DDC);
    auto graph = dev->create_graph("rx_chan");

    // ---- radio: slot B, RX2 -----------------------------------------------
    radio->set_rate(MASTER_CLOCK);
    radio->set_rx_antenna("RX2", 0);
    const double actual_f = radio->set_rx_frequency(freq, 0);
    const double actual_g = radio->set_rx_gain(gain, 0);
    std::printf("  radio: LO %.6f MHz, gain %.1f dB, ant RX2, tick %.1f MHz\n",
                actual_f/1e6, actual_g, radio->get_rate()/1e6);

    // ---- DDC: decimate to `rate`.  CORDIC left at 0 -- the SBX LO does the
    //      tuning, so any residual offset stays visible rather than hidden.
    ddc->set_arg<double>("input_rate",  MASTER_CLOCK, 0);
    ddc->set_arg<double>("output_rate", rate,         0);
    ddc->set_arg<double>("freq",        0.0,          0);
    std::printf("  ddc: in %.3f MS/s -> out %.6f MS/s\n",
                ddc->get_arg<double>("input_rate", 0)/1e6,
                ddc->get_arg<double>("output_rate", 0)/1e6);

    // ---- channelizer -------------------------------------------------------
    // ORDER MATTERS: fft_size/pkt_size FIRST.  Changing either pulses
    // reset_int (chan_top:265), which resets downselect_2048 and CLEARS
    // load_done -- wiping any mask already loaded.
    if (!bypass) {
        auto chan = dev->get_block_ctrl(CHAN);
        chan->sr_write(SR_FFT_SIZE, CFG_FFT_SIZE);
        chan->sr_write(SR_PKT_SIZE, CFG_PKT_SIZE);
        chan->sr_write(SR_AVG_LEN,  CFG_AVG_LEN);
        std::printf("  chan: fft_size=%u pkt_size=%u avg_len=%u  (readback fft=%llu)\n",
                    CFG_FFT_SIZE, CFG_PKT_SIZE, CFG_AVG_LEN,
                    (unsigned long long)chan->user_reg_read64(SR_FFT_SIZE));

        // Taps are NOT in the bitstream.  Tap RAM re-initialises to the
        // built-in 2048-channel prototype at every power cycle.
        if (!taps_path.empty()) {
            auto t = load_taps(taps_path);
            std::printf("  loading %zu tap words (RB_NUM_TAPS=%llu)...\n", t.size(),
                        (unsigned long long)chan->user_reg_read64(RB_NUM_TAPS));
            for (size_t i = 0; i < t.size(); ++i)
                chan->sr_write(i + 1 == t.size() ? SR_RELOAD_LAST : SR_RELOAD,
                               uint32_t(t[i]));
            std::printf("  taps loaded\n");
        } else {
            std::printf("  no tap file given -- using built-in self-configured M=16 taps\n");
        }

        if (!mask_path.empty()) {
            auto m = load_mask(mask_path);
            if (m.size() != 64) throw std::runtime_error("mask must be 64 words");
            for (size_t i = 0; i < m.size(); ++i)
                chan->sr_write(i + 1 == m.size() ? SR_MASK_RELOAD_LAST
                                                 : SR_MASK_RELOAD, m[i]);
            std::printf("  mask loaded (64 words) -> load_done asserted\n");
        } else {
            std::printf("  mask: SKIPPED -- downselect defaults to 0xFFFF (all 16 channels)\n");
        }
    }

    // ---- wire the graph: this is just writing destination SIDs ------------
    graph->connect(RADIO, 0, DDC, 0);
    if (!bypass) graph->connect(DDC, 0, CHAN, 0);
    const uhd::rfnoc::block_id_t TAIL = bypass ? DDC : CHAN;
    std::printf("  graph: Radio_1 -> DDC_0%s -> host\n",
                bypass ? "" : " -> pfbchannelizer_0");

    // ---- streamer ----------------------------------------------------------
    // ---- ZMQ PUB for the live GNU Radio display ---------------------------
    // Shallow HWM + ZMQ_DONTWAIT: if the subscriber falls behind we DROP whole
    // messages rather than block.  Blocking here would backpressure the
    // streamer and make the radio overflow, which would corrupt the capture
    // to save a display frame.  Every message is a whole number of 16-record
    // frames, so the subscriber's deinterleave can never lose channel phase.
    void* zctx = nullptr; void* zsock = nullptr;
    if (!zmq_ep.empty()) {
        zctx  = zmq_ctx_new();
        zsock = zmq_socket(zctx, ZMQ_PUB);
        int hwm = 32; zmq_setsockopt(zsock, ZMQ_SNDHWM, &hwm, sizeof(hwm));
        if (zmq_bind(zsock, zmq_ep.c_str()) != 0)
            throw std::runtime_error("zmq_bind failed on " + zmq_ep);
        std::printf("  zmq PUB bound: %s  (fc32, interleaved 16 channels)\n",
                    zmq_ep.c_str());
    }

    uhd::stream_args_t sa("sc16", "sc16");
    sa.args["block_id"]   = TAIL.to_string();
    sa.args["block_port"] = "0";
    auto rx = dev->get_rx_stream(sa);

    uhd::stream_cmd_t cmd(uhd::stream_cmd_t::STREAM_MODE_START_CONTINUOUS);
    cmd.stream_now = true;
    bool via_streamer = true;
    try { rx->issue_stream_cmd(cmd); }
    catch (const std::exception& e) {
        std::printf("  streamer issue_stream_cmd threw (%s)\n", e.what());
        via_streamer = false;
    }

    std::ofstream f;
    if (want_file) f.open(out, std::ios::binary);
    std::vector<std::complex<int16_t>> carry;
    std::vector<float> fbuf;
    size_t zsent = 0, zdrop = 0;
    std::vector<std::complex<int16_t>> buf(rx->get_max_num_samps() * 8);
    uhd::rx_metadata_t md;
    size_t total = 0, overflows = 0, timeouts = 0;
    bool retried = false;
    const auto t0 = std::chrono::steady_clock::now();

    while (true) {
        const double el = std::chrono::duration<double>(
            std::chrono::steady_clock::now() - t0).count();
        if (secs > 0 && el > secs) break;
        if (g_stop) { std::printf("\n  SIGINT -- stopping\n"); break; }

        const size_t n = rx->recv(&buf.front(), buf.size(), md, 1.0);

        if (md.error_code == uhd::rx_metadata_t::ERROR_CODE_TIMEOUT) {
            if (++timeouts == 1 && !retried) {
                // RISK A: the channelizer uses UHD's GENERIC block controller,
                // which may not forward the stream command upstream to the
                // radio.  Command the radio directly instead.
                std::printf("  no samples via %s -- commanding Radio_1 directly\n",
                            via_streamer ? "streamer" : "fallback");
                radio->issue_stream_cmd(cmd, 0);
                retried = true;
                continue;
            }
            if (timeouts > 4) { std::printf("  giving up: repeated timeouts\n"); break; }
            continue;
        }
        if (md.error_code == uhd::rx_metadata_t::ERROR_CODE_OVERFLOW) { ++overflows; continue; }
        if (md.error_code != uhd::rx_metadata_t::ERROR_CODE_NONE) {
            std::printf("  rx error: %s\n", md.strerror().c_str()); break;
        }
        if (f.is_open())
            f.write(reinterpret_cast<const char*>(buf.data()),
                    std::streamsize(n * sizeof(std::complex<int16_t>)));
        total += n;

        if (zsock) {
            carry.insert(carry.end(), buf.begin(), buf.begin() + n);
            const size_t nf = (carry.size() / 16) * 16;   // whole frames only
            if (nf) {
                fbuf.resize(nf * 2);
                for (size_t i = 0; i < nf; ++i) {
                    fbuf[2*i]     = float(carry[i].real()) * (1.0f/32768.0f);
                    fbuf[2*i + 1] = float(carry[i].imag()) * (1.0f/32768.0f);
                }
                const int rc = zmq_send(zsock, fbuf.data(),
                                        fbuf.size()*sizeof(float), ZMQ_DONTWAIT);
                if (rc < 0) ++zdrop; else ++zsent;
                carry.erase(carry.begin(), carry.begin() + nf);
            }
        }
    }

    try { rx->issue_stream_cmd(uhd::stream_cmd_t::STREAM_MODE_STOP_CONTINUOUS); } catch (...) {}
    try { radio->issue_stream_cmd(
              uhd::stream_cmd_t(uhd::stream_cmd_t::STREAM_MODE_STOP_CONTINUOUS), 0); } catch (...) {}
    f.close();

    std::printf("\n=== done ===\n");
    std::printf("  items written : %zu  (%zu bytes)\n", total, total * 4);
    std::printf("  overflows     : %zu\n", overflows);
    std::printf("  timeouts      : %zu\n", timeouts);
    if (zsock) {
        std::printf("  zmq msgs sent : %zu   dropped (slow subscriber): %zu\n",
                    zsent, zdrop);
        zmq_close(zsock); zmq_ctx_destroy(zctx);
    }
    std::printf("  file          : %s\n", out.c_str());
    if (!bypass)
        std::printf("  -> %zu items / 16 = %.4f whole 16-channel frames\n",
                    total, total / 16.0);
    return total ? EXIT_SUCCESS : EXIT_FAILURE;
}
