// chan_regs.cpp -- Stage 2 hardware validation of the 1:16 PFB channelizer.
//
// PURPOSE
//   Prove the complete host -> Ethernet -> crossbar -> noc_shell -> set_stb ->
//   axi_setting_reg -> RTL control path, with no RF and no streaming.
//
// METHOD
//   The DSP core drives five hard-wired constants out of chan_top_2x_2048M
//   (lines 177-181) onto the readback bus. Their values exist nowhere except
//   inside that Verilog. Reading them back over Ethernet therefore proves the
//   whole chain, not just that a link is up.
//
//   Register map from noc_block_channelizer.v lines 134-151.
//
// BUILD
//   g++ -std=c++14 chan_regs.cpp -o chan_regs \
//       -I$CONDA_PREFIX/include -L$CONDA_PREFIX/lib -luhd \
//       -Wl,-rpath,$CONDA_PREFIX/lib

#include <uhd/device3.hpp>
#include <uhd/rfnoc/block_ctrl_base.hpp>
#include <uhd/rfnoc/block_id.hpp>
#include <uhd/utils/safe_main.hpp>

#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

// ---- register map, from noc_block_channelizer.v -------------------------
static const uint32_t RB_NUM_TAPS   = 128;
static const uint32_t SR_FFT_SIZE   = 129;
static const uint32_t RB_FFT_SIZE   = 129;
static const uint32_t RB_AVG_LEN    = 130;
static const uint32_t RB_PKT_SIZE   = 135;
static const uint32_t RB_FFT_MAX    = 137;
static const uint32_t RB_PFB_MSB    = 138;
static const uint32_t RB_FIL_K      = 139;
static const uint32_t RB_FIL_OFFSET = 140;
static const uint32_t RB_UNMAPPED   = 200;   // hits the RTL 'default' arm

static const uint64_t BADCODE = 0x0BADC0DE0BADC0DEULL;

static int g_pass = 0, g_fail = 0;

static uint64_t rd(uhd::rfnoc::block_ctrl_base::sptr blk,
                   uint32_t addr, bool& ok)
{
    ok = true;
    try {
        return blk->user_reg_read64(addr);
    } catch (const std::exception& e) {
        std::printf("      read of addr %u threw: %s\n", addr, e.what());
        ok = false;
        return 0;
    }
}

static void check(uhd::rfnoc::block_ctrl_base::sptr blk,
                  const char* name, uint32_t addr,
                  uint64_t expect, bool have_expect)
{
    bool ok;
    const uint64_t got = rd(blk, addr, ok);
    if (!ok) { g_fail++; return; }

    if (!have_expect) {
        std::printf("  %-14s %3u   0x%016lX  %20lu   (informational)\n",
                    name, addr, got, got);
        return;
    }
    const bool good = (got == expect);
    good ? g_pass++ : g_fail++;
    std::printf("  %-14s %3u   0x%016lX  %20lu   expect %-12lu %s\n",
                name, addr, got, got, expect, good ? "PASS" : "*** FAIL ***");
}

int UHD_SAFE_MAIN(int argc, char* argv[])
{
    const std::string args =
        (argc > 1) ? argv[1] : "type=x300,addr=192.168.10.2";

    std::printf("\n");
    std::printf("=====================================================================\n");
    std::printf(" STAGE 2 -- CONTROL PATH VALIDATION  (no RF, no streaming)\n");
    std::printf("=====================================================================\n");
    std::printf("  device args : %s\n\n", args.c_str());

    uhd::device3::sptr dev = uhd::device3::make(args);

    std::printf("  RFNoC blocks found:\n");
    for (const auto& id : dev->find_blocks("")) {
        std::printf("      %s\n", id.to_string().c_str());
    }
    std::printf("\n");

    const uhd::rfnoc::block_id_t bid("0/pfbchannelizer_0");
    if (!dev->has_block(bid)) {
        std::printf("  *** block %s NOT PRESENT -- aborting\n",
                    bid.to_string().c_str());
        return EXIT_FAILURE;
    }
    uhd::rfnoc::block_ctrl_base::sptr blk = dev->get_block_ctrl(bid);
    std::printf("  block ctrl  : %s\n", blk->get_block_id().to_string().c_str());
    std::printf("  NOC ID      : matched -- the block resolved to name\n");
    std::printf("                'pfbchannelizer_0', which happens only when the\n");
    std::printf("                FPGA's NOC_ID F2A3373CFBFB4BFA matched the XML.\n\n");

    // ---------------------------------------------------------------- A
    std::printf("---------------------------------------------------------------------\n");
    std::printf("A. HARD-WIRED CORE CONSTANTS  (chan_top_2x_2048M lines 177-181)\n");
    std::printf("---------------------------------------------------------------------\n");
    std::printf("  %-14s %3s   %-18s %20s\n", "register", "addr", "raw", "decimal");
    check(blk, "RB_NUM_TAPS",   RB_NUM_TAPS,   65536,     true);
    check(blk, "RB_FFT_MAX",    RB_FFT_MAX,    2048,      true);
    check(blk, "RB_PFB_MSB",    RB_PFB_MSB,    39,        true);
    check(blk, "RB_FIL_K",      RB_FIL_K,      179626102, true);
    check(blk, "RB_FIL_OFFSET", RB_FIL_OFFSET, 8357151,   true);

    bool ok;
    const uint64_t k   = rd(blk, RB_FIL_K, ok);
    const uint64_t off = rd(blk, RB_FIL_OFFSET, ok);
    std::printf("\n    FIL_K      as unsigned(32,24) = %.6f\n",
                double(k) / 16777216.0);
    std::printf("    FIL_OFFSET as unsigned(32,24) = %.6f\n",
                double(off) / 16777216.0);

    // ---------------------------------------------------------------- B
    std::printf("\n---------------------------------------------------------------------\n");
    std::printf("B. UNMAPPED ADDRESS  (proves we reach the RTL 'default' arm)\n");
    std::printf("---------------------------------------------------------------------\n");
    check(blk, "unmapped", RB_UNMAPPED, BADCODE, true);

    // ---------------------------------------------------------------- C
    std::printf("\n---------------------------------------------------------------------\n");
    std::printf("C. RESET / CURRENT VALUES\n");
    std::printf("---------------------------------------------------------------------\n");
    std::printf("  %-14s %3s   %-18s %20s\n", "register", "addr", "raw", "decimal");
    // NOTE: the RTL reset values are at_reset(767) for SR_PKT_SIZE and 0 for
    // fft_size, but UHD applies the <args> defaults from
    // share/uhd/rfnoc/blocks/pfb_channelizer_m2.xml during block init:
    //     fft_size = 128,  pkt_size = 255
    // So these are the XML defaults, not the RTL reset values.
    check(blk, "RB_PKT_SIZE", RB_PKT_SIZE, 255, true);   // XML arg default
    check(blk, "RB_FFT_SIZE", RB_FFT_SIZE, 128, true);   // XML arg default <<< 128, NOT 16
    check(blk, "RB_AVG_LEN",  RB_AVG_LEN,  0, false);
    std::printf("\n    NOTE: RB_AVG_LEN is readable but the shipped XML has NO\n");
    std::printf("          setreg for SR_AVG_LEN (addr 130) -- correction C7.\n");
    std::printf("          The host cannot write it. Value above is the reset value.\n");

    // ---------------------------------------------------------------- D
    std::printf("\n---------------------------------------------------------------------\n");
    std::printf("D. WRITE ROUND TRIP  -- SR_FFT_SIZE = 16, then read it back\n");
    std::printf("---------------------------------------------------------------------\n");
    const uint64_t before = rd(blk, RB_FFT_SIZE, ok);
    std::printf("  before write : %lu\n", before);
    try {
        blk->sr_write(SR_FFT_SIZE, 16);
        std::printf("  sr_write(%u, 16) issued\n", SR_FFT_SIZE);
    } catch (const std::exception& e) {
        std::printf("  *** sr_write threw: %s\n", e.what());
        g_fail++;
    }
    const uint64_t after = rd(blk, RB_FFT_SIZE, ok);
    std::printf("  after write  : %lu\n", after);
    if (after == 16) { g_pass++; std::printf("  -> PASS   host write reached the RTL register\n"); }
    else             { g_fail++; std::printf("  -> *** FAIL *** expected 16, got %lu\n", after); }

    // ---------------------------------------------------------------- verdict
    // ---------------------------------------------------------------- E
    std::printf("\n---------------------------------------------------------------------\n");
    std::printf("E. OPERATIONAL WARNING\n");
    std::printf("---------------------------------------------------------------------\n");
    std::printf("  fft_size read %lu at init, i.e. the block boots as a 1:%lu\n",
                before, before);
    std::printf("  channelizer. It must be told 16 on EVERY run -- the XML default\n");
    std::printf("  is re-applied at each block init, so a value set by a previous\n");
    std::printf("  process does NOT persist. Run this program twice: section D\n");
    std::printf("  'before write' reads 128 both times.\n");

    std::printf("\n=====================================================================\n");
    std::printf(" STAGE 2 RESULT :  %d passed, %d failed\n", g_pass, g_fail);
    std::printf("=====================================================================\n\n");
    return (g_fail == 0) ? EXIT_SUCCESS : EXIT_FAILURE;
}
