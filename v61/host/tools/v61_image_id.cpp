// v61_image_id.cpp (2026-12-15): READ-ONLY check of which channelizer image is on the USRP. Opens the device, reads per
// lane RB_VERSION (142) / RB_INST_ID (136) / RB_FFT_MAX (137) of pfbquad_0..3 (the same identity check as
// rx_channelize_v6.cpp:1131-1143), writes nothing, prints v6.0 / v6.1 / unknown. uhd_usrp_probe cannot tell v6.0 from
// v6.1 (same git hash 9647d3c-dirty). Exit 0 = all 4 lanes v6.1, 1 = all v6.0, 2 = anything else.
//   v61_image_id [addr] [lanes]      (default 192.168.40.2, 4 lanes; the 1-lane 2942 image: 192.168.10.2 1)
#include <uhd/device3.hpp>
#include <uhd/rfnoc/block_ctrl_base.hpp>
#include <cstdio>
#include <cstdlib>
#include <string>
int main(int argc, char** argv) {
    const std::string addr = argc > 1 ? argv[1] : "192.168.40.2";
    const int NL = argc > 2 ? std::atoi(argv[2]) : 4;
    const uint64_t V60 = 0x5636000400000001ull, V61 = 0x5636000400000002ull;
    auto dev = uhd::device3::make(uhd::device_addr_t("type=x300,addr=" + addr));
    int n60 = 0, n61 = 0;
    for (int l = 0; l < NL; ++l) {
        auto q = dev->get_block_ctrl(uhd::rfnoc::block_id_t("0/pfbquad_" + std::to_string(l)));
        const uint64_t ver = q->user_reg_read64(142), iid = q->user_reg_read64(136), fm = q->user_reg_read64(137);
        const bool ok = iid == uint64_t(l) && fm == 4;
        const char* what = !ok ? "UNKNOWN" : ver == V61 ? "v6.1 (register map 2)" : ver == V60 ? "v6.0 (register map 1)" : "UNKNOWN";
        std::printf("pfbquad_%d  RB_VERSION %016llx  INST_ID %llu  FFT_MAX %llu  -> %s\n", l, (unsigned long long)ver,
                    (unsigned long long)iid, (unsigned long long)fm, what);
        n60 += ok && ver == V60; n61 += ok && ver == V61;
    }
    std::printf("IMAGE: %s (%d lane%s)\n", n61 == NL ? "v6.1 on all lanes" : n60 == NL ? "v6.0 on all lanes" : "NOT a consistent v6 / v6.1 image", NL, NL == 1 ? "" : "s");
    return n61 == NL ? 0 : n60 == NL ? 1 : 2;
}
