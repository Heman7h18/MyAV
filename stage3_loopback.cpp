// stage3_loopback.cpp -- Stage 3 hardware validation of the 1:16 PFB channelizer.
//
// PURPOSE
//   Feed the channelizer from the HOST instead of the radio:
//       host -> 0/pfbchannelizer_0 -> host
//   The host sets the rate, so overflow is impossible. This sidesteps the
//   fact that the loaded image has NUM_CE=1 and therefore no DDC to bring
//   200 MS/s down to 2 MS/s.
//
//   Stimulus is the exact Phase 0 testbench file, so the hardware output can
//   be compared record-for-record against the simulated chan_results.
//
// STIMULUS FORMAT (from phase0_convert_capture.py)
//   BIG-endian int16 pairs: I_hi I_lo Q_hi Q_lo
//   i.e. tdata[31:16] = I, tdata[15:0] = Q
//
// OUTPUT FORMAT
//   Raw 32-bit BIG-endian words = tdata[31:0] exactly as the RTL emitted it.
//   No tuser: noc_block_channelizer.v:342 leaves .m_axis_tuser() unconnected,
//   so hardware carries no channel index and no BFP exponent. De-interleave
//   by position.
//
// BUILD
//   g++ -std=c++14 stage3_loopback.cpp -o stage3_loopback \
//       -I$CONDA_PREFIX/include -L$CONDA_PREFIX/lib -luhd -lpthread \
//       -Wl,-rpath,$CONDA_PREFIX/lib

#include <uhd/device3.hpp>
#include <uhd/rfnoc/block_ctrl_base.hpp>
#include <uhd/rfnoc/block_id.hpp>
#include <uhd/stream.hpp>
#include <uhd/types/metadata.hpp>
#include <uhd/utils/safe_main.hpp>

#include <atomic>
#include <chrono>
#include <complex>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <string>
#include <thread>
#include <vector>

// register map, noc_block_channelizer.v:134-151
static const uint32_t SR_FFT_SIZE = 129;
static const uint32_t SR_AVG_LEN  = 130;   // no setreg in the XML -- C7
static const uint32_t SR_RELOAD           = 131;  // PFB coefficient stream
static const uint32_t SR_RELOAD_LAST      = 132;  // write here asserts tlast
static const uint32_t SR_MASK_RELOAD      = 133;  // XML calls it SR_CHANNELMASK
static const uint32_t SR_MASK_RELOAD_LAST = 134;  // write here asserts tlast
static const uint32_t SR_PKT_SIZE = 135;
static const uint32_t RB_FFT_SIZE = 129;
static const uint32_t RB_AVG_LEN  = 130;
static const uint32_t RB_PKT_SIZE = 135;

// match the Phase 0 testbench exactly
static const uint32_t CFG_FFT_SIZE = 16;    // TB: .fft_size(12'd16)
static const uint32_t CFG_AVG_LEN  = 128;   // TB: .avg_len(9'd128)
// NOTE: the TB used .payload_length(16'd1000), but that is impossible on
// hardware. count_cycle_cw16_65 gets cnt_limit = payload_length-1 and counts
// RECORDS, so tlast lands every payload_length records = 4*payload_length
// bytes. With RESIZE_OUTPUT_PACKET=0, chdr_framer fills in the real length
// from that tlast, giving a 4*1000+8 = 4008 byte packet -- against a
// 1472 byte max frame. Nothing can traverse the link.
//   constraint: 4*PL + 8 <= 1472  =>  PL <= 366
// 352 = 16*22, so a packet is a whole number of 16-channel frames.
// payload_length only sets packet boundaries and eob_tag; count_cycle passes
// tdata through untouched, so sample values are unaffected by this change.
static const uint32_t CFG_PKT_SIZE = 352;

static std::vector<std::complex<int16_t>> load_stimulus(const std::string& path)
{
    std::ifstream f(path, std::ios::binary);
    if (!f) throw std::runtime_error("cannot open stimulus: " + path);
    f.seekg(0, std::ios::end);
    const size_t nbytes = size_t(f.tellg());
    f.seekg(0, std::ios::beg);
    std::vector<uint8_t> raw(nbytes);
    f.read(reinterpret_cast<char*>(raw.data()), nbytes);

    const size_t n = nbytes / 4;
    std::vector<std::complex<int16_t>> out(n);
    for (size_t i = 0; i < n; i++) {
        // big-endian I then big-endian Q
        const int16_t I = int16_t((uint16_t(raw[4*i + 0]) << 8) | raw[4*i + 1]);
        const int16_t Q = int16_t((uint16_t(raw[4*i + 2]) << 8) | raw[4*i + 3]);
        out[i] = std::complex<int16_t>(I, Q);
    }
    return out;
}

// Load the 2048-bit channel mask into downselect_2048.
//
// CRITICAL: downselect_2048.v:62 is
//     assign s_axis_tready = ~almost_full & load_done_d1;
// so until a beat arrives with tlast (which sets load_done, line 117-119) the
// downselect holds tready LOW and backpressures the whole chain. No mask =>
// no data movement at all, and no output.
//
// select_addr 0 fills select_reg[31:0], addr 1 fills [63:32], ... so bit n
// is channel n. 64 words of 32 bits = 2048 channels.
// Load the 65,536-word PFB coefficient set into pfb_2x's tap ROMs.
//
// mem_ctrl_pfb_2x_...v drives a 16-bit linear write counter:
//     taps_addr      = taps_addr_d3        -> addr[10:0]  = PHASE  (0..2047)
//     taps_we <- case(taps_addr_d2[15:11]) -> addr[15:11] = TAP    (0..31)
// so the stream is tap-major, phase-minor: word i -> tap i>>11, phase i&0x7FF.
// That is exactly what channelizer.py's gen_tap_vec() emits (each tap's M
// coefficients followed by max_M-M zeros), written as big-endian int32.
static std::vector<int32_t> load_tap_file(const std::string& path)
{
    std::ifstream f(path, std::ios::binary);
    if (!f) throw std::runtime_error("cannot open taps: " + path);
    std::vector<int32_t> v;
    uint8_t b[4];
    while (f.read(reinterpret_cast<char*>(b), 4))
        v.push_back(int32_t((uint32_t(b[0]) << 24) | (uint32_t(b[1]) << 16)
                          | (uint32_t(b[2]) << 8)  |  uint32_t(b[3])));
    return v;
}

static std::vector<uint32_t> load_mask_file(const std::string& path)
{
    std::ifstream f(path, std::ios::binary);
    if (!f) throw std::runtime_error("cannot open mask: " + path);
    std::vector<uint32_t> w;
    uint8_t b[4];
    while (f.read(reinterpret_cast<char*>(b), 4))
        w.push_back((uint32_t(b[0]) << 24) | (uint32_t(b[1]) << 16)
                  | (uint32_t(b[2]) << 8)  |  uint32_t(b[3]));
    return w;
}

int UHD_SAFE_MAIN(int argc, char* argv[])
{
    setvbuf(stdout, NULL, _IOLBF, 0);
    const std::string dev_args = (argc > 1) ? argv[1] : "type=x300,addr=192.168.10.2";
    const std::string in_path  = (argc > 2) ? argv[2] : "/home/avgarde/MyAV/sig_ch6_tb.bin";
    const std::string out_path = (argc > 3) ? argv[3] : "/home/avgarde/MyAV/chan_hw_ch6.bin";
    const size_t max_in        = (argc > 4) ? std::stoul(argv[4]) : 0;  // 0 = all
    const int    inst          = (argc > 5) ? std::stoi(argv[5]) : 0;   // pfbchannelizer_<inst>
    // The 1:16 gated core SELF-CONFIGURES: taps self-load from ROM at reset and
    // the channel mask defaults to 0xFFFF, so neither is needed any more.  They
    // stay as optional legacy args only.  NEVER pass the old 65536-word tap file:
    // the ROM is 512 words / 9-bit addr and it would wrap 128x and corrupt it.
    const std::string mask_path = (argc > 6) ? argv[6] : "";
    const std::string tap_path  = (argc > 7) ? argv[7] : "";   // "" = leave the
                                                               // default 2048-channel
                                                               // prototype in place

    std::printf("\n=====================================================================\n");
    std::printf(" STAGE 3 -- HOST-FED LOOPBACK   host -> pfbchannelizer_0 -> host\n");
    std::printf("=====================================================================\n");
    std::printf("  device    : %s\n", dev_args.c_str());
    std::printf("  stimulus  : %s\n", in_path.c_str());
    std::printf("  output    : %s\n", out_path.c_str());

    auto stim = load_stimulus(in_path);
    if (max_in && max_in < stim.size()) stim.resize(max_in);
    std::printf("  input samples : %zu\n", stim.size());
    std::printf("  first 4 (I,Q) : ");
    for (size_t i = 0; i < 4 && i < stim.size(); i++)
        std::printf("(%d,%d) ", stim[i].real(), stim[i].imag());
    std::printf("\n\n");

    // ------------------------------------------------------------------ device
    uhd::device3::sptr dev = uhd::device3::make(dev_args);
    const uhd::rfnoc::block_id_t bid("0/pfbchannelizer_" + std::to_string(inst));
    if (!dev->has_block(bid)) { std::printf("  *** block missing\n"); return EXIT_FAILURE; }
    auto blk = dev->get_block_ctrl(bid);

    uhd::rfnoc::graph::sptr graph = dev->create_graph("stage3");
    try { blk->clear(); } catch (const std::exception& e) {
        std::printf("  (blk->clear() threw, continuing: %s)\n", e.what());
    }

    // ------------------------------------------------------- configure the block
    std::printf("---------------------------------------------------------------------\n");
    std::printf("CONFIGURE  (matching the Phase 0 testbench)\n");
    std::printf("---------------------------------------------------------------------\n");
    blk->sr_write(SR_FFT_SIZE, CFG_FFT_SIZE);
    blk->sr_write(SR_PKT_SIZE, CFG_PKT_SIZE);
    // C7: no setreg in the XML, but the RTL axi_setting_reg listens on raw
    // set_addr 130 regardless. Writing by numeric address should work.
    blk->sr_write(SR_AVG_LEN, CFG_AVG_LEN);

    const uint64_t rb_fft = blk->user_reg_read64(RB_FFT_SIZE);
    const uint64_t rb_avg = blk->user_reg_read64(RB_AVG_LEN);
    const uint64_t rb_pkt = blk->user_reg_read64(RB_PKT_SIZE);
    std::printf("  fft_size  wrote %-6u read %-6lu %s   (TB used 16)\n",
                CFG_FFT_SIZE, rb_fft, rb_fft == CFG_FFT_SIZE ? "OK" : "MISMATCH");
    std::printf("  avg_len   wrote %-6u read %-6lu %s   (TB used 128)\n",
                CFG_AVG_LEN, rb_avg, rb_avg == CFG_AVG_LEN ? "OK" : "MISMATCH <- C7 confirmed unwritable");
    std::printf("  pkt_size  wrote %-6u read %-6lu %s   (TB used 1000, impossible: MTU)\n",
                CFG_PKT_SIZE, rb_pkt, rb_pkt == CFG_PKT_SIZE ? "OK" : "MISMATCH");
    std::printf("\n");

    // ------------------------------------------------------------- LOAD TAPS
    std::printf("---------------------------------------------------------------------\n");
    std::printf("LOAD PFB COEFFICIENTS\n");
    std::printf("---------------------------------------------------------------------\n");
    if (tap_path.empty()) {
        std::printf("  no tap file given -- correct: the ROM holds the BAKED M=16 taps,\n");
        std::printf("  prototype filter in the ROM (empty channels will sit at\n");
        std::printf("  -6..-16 dB, not -60 dB).\n\n");
    } else {
        auto taps = load_tap_file(tap_path);
        std::printf("  tap file : %s\n", tap_path.c_str());
        std::printf("  words    : %zu  (expect 65536 = 32 taps x 2048 phases)\n", taps.size());
        size_t nz = 0; int64_t sum = 0; int32_t mn = 0, mx = 0;
        for (size_t i = 0; i < taps.size(); i++) {
            if (taps[i]) nz++;
            sum += taps[i];
            if (taps[i] < mn) mn = taps[i];
            if (taps[i] > mx) mx = taps[i];
        }
        std::printf("  nonzero  : %zu   min/max %d/%d   sum %ld\n", nz, mn, mx, (long)sum);
        // structural guard: nothing may be nonzero at phase >= fft_size
        size_t badphase = 0;
        for (size_t i = 0; i < taps.size(); i++)
            if (taps[i] && (i & 0x7FF) >= CFG_FFT_SIZE) badphase++;
        std::printf("  nonzero at phase >= %u : %zu  %s\n", CFG_FFT_SIZE, badphase,
                    badphase ? "*** WRONG for this fft_size ***" : "OK");
        std::printf("  sum/M    : %.2f   (expect ~2**24-1 = %d, unity DC gain per phase)\n",
                    double(sum)/double(CFG_FFT_SIZE), (1<<24)-1);

        const auto tt0 = std::chrono::steady_clock::now();
        for (size_t i = 0; i < taps.size(); i++) {
            const bool last = (i + 1 == taps.size());
            blk->sr_write(last ? SR_RELOAD_LAST : SR_RELOAD, uint32_t(taps[i]));
        }
        const double dt = std::chrono::duration<double>(
            std::chrono::steady_clock::now() - tt0).count();
        std::printf("  wrote %zu words in %.2f s  (%.0f writes/s)\n",
                    taps.size(), dt, taps.size()/dt);
        const uint64_t rb_nt = blk->user_reg_read64(128);
        std::printf("  RB_NUM_TAPS still reads %lu (a hard constant, unchanged by loading)\n\n", rb_nt);
    }

    // ------------------------------------------------------------- LOAD MASK
    std::printf("---------------------------------------------------------------------\n");
    std::printf("LOAD CHANNEL MASK  (downselect_2048 gates s_axis_tready on this)\n");
    std::printf("---------------------------------------------------------------------\n");
    if (mask_path.empty()) {
        std::printf("  mask: SKIPPED -- downselect defaults to 0xFFFF (all 16 channels)\n");
    } else {
    auto mask = load_mask_file(mask_path);
    std::printf("  mask file : %s\n", mask_path.c_str());
    std::printf("  words     : %zu  (expect 64 = 2048 bits)\n", mask.size());
    if (mask.size() != 64) std::printf("  *** WARNING: not 64 words\n");
    size_t bits = 0;
    for (auto v : mask) bits += size_t(__builtin_popcount(v));
    std::printf("  bits set  : %zu   w[0]=0x%08X (channels 0-31)\n", bits, mask.empty()?0:mask[0]);
    for (size_t i = 0; i < mask.size(); i++) {
        const bool last = (i + 1 == mask.size());
        blk->sr_write(last ? SR_MASK_RELOAD_LAST : SR_MASK_RELOAD, mask[i]);
    }
    std::printf("  wrote %zu words to SR_MASK_RELOAD(%u), last to SR_MASK_RELOAD_LAST(%u)\n",
                mask.size(), SR_MASK_RELOAD, SR_MASK_RELOAD_LAST);
    std::printf("  -> load_done should now be high, s_axis_tready released\n\n");
    }   // end optional mask load

    // ---------------------------------------------------------------- streamers
    uhd::stream_args_t sa("sc16", "sc16");
    sa.args["block_id"]   = bid.to_string();
    sa.args["block_port"] = "0";

    std::printf("  creating streamers ...\n");
    uhd::rx_streamer::sptr rx = dev->get_rx_stream(sa);
    uhd::tx_streamer::sptr tx = dev->get_tx_stream(sa);
    const size_t tx_spp = tx->get_max_num_samps();
    const size_t rx_spp = rx->get_max_num_samps();
    std::printf("  tx/rx max samps per packet : %zu / %zu\n\n", tx_spp, rx_spp);

    try { rx->issue_stream_cmd(uhd::stream_cmd_t::STREAM_MODE_START_CONTINUOUS); }
    catch (const std::exception& e) {
        std::printf("  (issue_stream_cmd threw, harmless for a CE: %s)\n", e.what());
    }

    std::vector<std::complex<int16_t>> buf(rx_spp);
    uhd::rx_metadata_t rmd;

    // ------------------------------------------------------------------- FLUSH
    // A previous failed run may have left samples stuck in the block's input
    // FIFO. Now that tready is released they will flow. Discard them so the
    // captured stream starts at a known point.
    std::printf("---------------------------------------------------------------------\n");
    std::printf("FLUSH  (discard anything left from an earlier run)\n");
    std::printf("---------------------------------------------------------------------\n");
    size_t flushed = 0, quiet = 0;
    const auto tf = std::chrono::steady_clock::now();
    while (quiet < 3) {
        const size_t n = rx->recv(&buf.front(), buf.size(), rmd, 0.4, false);
        if (n == 0 || rmd.error_code == uhd::rx_metadata_t::ERROR_CODE_TIMEOUT) { quiet++; continue; }
        quiet = 0; flushed += n;
        if (std::chrono::steady_clock::now() - tf > std::chrono::seconds(10)) break;
    }
    std::printf("  flushed %zu stale records\n\n", flushed);

    // ------------------------------------------------------------------ CAPTURE
    std::printf("---------------------------------------------------------------------\n");
    std::printf("CAPTURE\n");
    std::printf("---------------------------------------------------------------------\n");
    std::atomic<bool> tx_done(false);
    std::atomic<size_t> tx_sent(0);
    std::thread tx_thread([&]() {
        uhd::tx_metadata_t md;
        md.start_of_burst = true;
        md.end_of_burst   = false;
        md.has_time_spec  = false;
        size_t off = 0;
        while (off < stim.size()) {
            const size_t n = std::min(tx_spp, stim.size() - off);
            md.end_of_burst = (off + n >= stim.size());
            const size_t sent = tx->send(&stim[off], n, md, 5.0);
            md.start_of_burst = false;
            if (sent == 0) { std::printf("  TX: send() returned 0 at %zu\n", off); break; }
            off += sent; tx_sent = off;
        }
        tx_done = true;
        std::printf("  TX: finished, %zu samples sent\n", off);
    });

    std::ofstream fout(out_path, std::ios::binary);
    size_t total_rx = 0, timeouts = 0, errors = 0;
    const auto t0 = std::chrono::steady_clock::now();
    const int WALL_CAP_S = 40;
    while (true) {
        if (std::chrono::steady_clock::now() - t0 > std::chrono::seconds(WALL_CAP_S)) {
            std::printf("  RX: %d s cap (tx_done=%d rx=%zu timeouts=%zu)\n",
                        WALL_CAP_S, int(tx_done.load()), total_rx, timeouts);
            break;
        }
        const size_t n = rx->recv(&buf.front(), buf.size(), rmd, 1.0, false);
        if (rmd.error_code == uhd::rx_metadata_t::ERROR_CODE_TIMEOUT) {
            if (++timeouts >= 3 && tx_done) break;
            continue;
        }
        if (rmd.error_code != uhd::rx_metadata_t::ERROR_CODE_NONE) {
            if (errors < 5) std::printf("  rx error: %s\n", rmd.strerror().c_str());
            if (++errors > 500) break;
        }
        timeouts = 0;
        for (size_t i = 0; i < n; i++) {
            const uint16_t I = uint16_t(buf[i].real());
            const uint16_t Q = uint16_t(buf[i].imag());
            const uint8_t w[4] = { uint8_t(I >> 8), uint8_t(I & 0xFF),
                                   uint8_t(Q >> 8), uint8_t(Q & 0xFF) };
            fout.write(reinterpret_cast<const char*>(w), 4);
        }
        total_rx += n;
        if (tx_done && total_rx >= 2 * stim.size()) break;
    }
    try { rx->issue_stream_cmd(uhd::stream_cmd_t::STREAM_MODE_STOP_CONTINUOUS); }
    catch (const std::exception&) {}
    if (tx_thread.joinable()) {
        for (int i = 0; i < 60 && !tx_done; i++)
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
        if (tx_done) tx_thread.join();
        else { std::printf("  (tx thread wedged, detaching)\n"); tx_thread.detach(); }
    }
    fout.close();

    // ------------------------------------------------------------------ report
    std::printf("\n---------------------------------------------------------------------\n");
    std::printf("RESULT\n");
    std::printf("---------------------------------------------------------------------\n");
    std::printf("  input  samples sent     : %zu\n", tx_sent.load());
    std::printf("  output records received : %zu\n", total_rx);
    std::printf("  rx errors               : %zu\n", errors);
    if (tx_sent > 0)
        std::printf("  ratio out/in            : %.4f   (expect 2.0000, M/2 oversampled)\n",
                    double(total_rx) / double(tx_sent));
    std::printf("  records / 16            : %.4f   (whole number => complete frames)\n",
                double(total_rx) / 16.0);
    std::printf("  wrote %s  (%zu bytes)\n", out_path.c_str(), total_rx * 4);
    std::printf("=====================================================================\n\n");
    return (total_rx > 0) ? EXIT_SUCCESS : EXIT_FAILURE;
}
