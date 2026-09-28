// chan_regs4 -- validate ALL channelizer instances in a multi-instance image.
//
// Proves each pfbchannelizer_N is the new self-configuring 1:16 gated core:
//     RB_NUM_TAPS  = 512   (old 2048-core reads 65536)
//     RB_FFT_MAX   = 16    (old 2048-core reads 2048)
//     RB_PFB_MSB   = 39
//     RB_OVERFLOW  = 0     (sticky output-FIFO overflow, new in the gated core)
//
// Build (rfnoc3 env, UHD 3.15):
//   g++ -std=c++14 chan_regs4.cpp -o chan_regs4 \
//       -I$CONDA_PREFIX/include -L$CONDA_PREFIX/lib -luhd -Wl,-rpath,$CONDA_PREFIX/lib
#include <uhd/device3.hpp>
#include <uhd/rfnoc/block_ctrl_base.hpp>
#include <uhd/rfnoc/block_id.hpp>
#include <cstdio>
#include <string>
#include <vector>

static const uint32_t RB_NUM_TAPS = 128;
static const uint32_t RB_FFT_MAX  = 137;
static const uint32_t RB_PFB_MSB  = 138;
static const uint32_t RB_OVERFLOW = 141;   // added with the gated wrapper

int main(int argc, char** argv)
{
    std::string args = (argc > 1) ? argv[1] : "type=x300,addr=192.168.10.2";
    uhd::device3::sptr dev = uhd::device3::make(args);

    std::vector<uhd::rfnoc::block_id_t> chans;
    std::printf("\nRFNoC blocks on device:\n");
    for (const auto& id : dev->find_blocks("")) {
        std::printf("    %s\n", id.to_string().c_str());
        if (id.to_string().find("pfbchannelizer") != std::string::npos)
            chans.push_back(id);
    }
    std::printf("\nFound %zu channelizer instance(s)\n\n", chans.size());
    if (chans.empty()) { std::printf("FAIL: no channelizer found\n"); return 1; }

    std::printf("  %-26s %10s %10s %10s %10s   verdict\n",
                "instance","NUM_TAPS","FFT_MAX","PFB_MSB","OVERFLOW");
    std::printf("  %s\n", std::string(88,'-').c_str());

    int fails = 0;
    for (const auto& bid : chans) {
        auto blk = dev->get_block_ctrl(bid);
        uint64_t taps=0, fmax=0, msb=0, ovf=0;
        bool readok = true;
        try {
            taps = blk->user_reg_read64(RB_NUM_TAPS);
            fmax = blk->user_reg_read64(RB_FFT_MAX);
            msb  = blk->user_reg_read64(RB_PFB_MSB);
            ovf  = blk->user_reg_read64(RB_OVERFLOW);
        } catch (const std::exception& e) {
            readok = false;
            std::printf("  %-26s  read error: %s\n", bid.to_string().c_str(), e.what());
        }
        if (!readok) { fails++; continue; }

        bool ok = (taps == 512) && (fmax == 16) && (msb == 39) && (ovf == 0);
        if (!ok) fails++;
        std::printf("  %-26s %10llu %10llu %10llu %10llu   %s\n",
                    bid.to_string().c_str(),
                    (unsigned long long)taps, (unsigned long long)fmax,
                    (unsigned long long)msb,  (unsigned long long)ovf,
                    ok ? "PASS" : "*** FAIL ***");
    }
    std::printf("\n  expect: NUM_TAPS=512  FFT_MAX=16  PFB_MSB=39  OVERFLOW=0\n");
    std::printf("  (old 2048 core reads NUM_TAPS=65536, FFT_MAX=2048)\n");
    std::printf("\n  RESULT: %d of %zu instance(s) failed\n\n", fails, chans.size());
    return fails ? 1 : 0;
}
