// replay_v6.cpp -- offline replay of REAL RTL packets through the v6 host's parser + per-channel demux (DESIGN 9 step 3).
// Input: a block 7 gate capture log_r<i>.txt (what the testbench received from noc_block_channelizer_v6 through the
// Ettus crossbar: "P <chdr length> <seq> <has_time> <eob>" then the payload as 64-bit hex lines, high word first;
// format of v6/rtl/noc/model/gen_noc.py received()). Each packet goes through v6::LaneOut exactly as the host's work
// thread does (sc16 output, every channel subscribed, messages captured). Writes <out>_c<ch>.sc16 (int16 I, Q pairs)
// and prints one line: packets, rejected per reason, frames, partial words, samples per channel.
// Usage: replay_v6 <log_r file> <lane/antenna> <fcap> <out prefix> [v61]. Local only, 2026-11-16.
// v61 (2026-12-14): the v6.1 packet format (A6 / A7, W3, W4); also prints raw packets, index checks, dBFS code checks.
#include "v6_stream.hpp"
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

int main(int argc, char** argv) {
    if (argc < 5) { std::fprintf(stderr, "usage: replay_v6 <log_r> <ant> <fcap> <out prefix> [v61]\n"); return 2; }
    const int pfmt = (argc > 5 && std::string(argv[5]) == "v61") ? v6::FMT_V61 : v6::FMT_V60;
    const int ant = std::atoi(argv[2]), fcap = std::atoi(argv[3]);
    const std::string pre = argv[4];
    std::FILE* f[4];
    for (int c = 0; c < 4; ++c) { f[c] = std::fopen((pre + "_c" + std::to_string(c) + ".sc16").c_str(), "wb"); if (!f[c]) return 1; }
    uint64_t samples[4] = { 0, 0, 0, 0 };
    v6::LaneOut out(ant, fcap, v6::Z_SC16, 1u << 20, [&](int c, const void* p, size_t len) {
        std::fwrite(p, 1, len, f[c]); samples[c] += len / 4; }, pfmt);
    for (int c = 0; c < 4; ++c) out.set_subscribed(c, true);
    v6::LaneStats st;
    std::ifstream in(argv[1]);
    std::string ln; long len = -1; std::vector<uint32_t> w; uint64_t pk = 0, bad_len = 0, ht_or_eob = 0;
    auto done = [&]() {
        if (len < 0) return;
        const size_t nw = size_t((len - 8) / 4);
        if (len < 8 || (len - 8) % 4 || nw > w.size()) { ++bad_len; return; }
        out.packet(w.data(), nw, 0, st); ++pk;
    };
    while (std::getline(in, ln)) {
        std::istringstream is(ln); std::string t; is >> t;
        if (t == "P") { done(); int seq, ht, eob; is >> len >> seq >> ht >> eob; if (ht || eob) ++ht_or_eob; w.clear(); continue; }
        const unsigned long long x = std::strtoull(t.c_str(), nullptr, 16);
        w.push_back(uint32_t(x >> 32)); w.push_back(uint32_t(x & 0xFFFFFFFFu));
    }
    done();
    out.flush_all();
    for (int c = 0; c < 4; ++c) std::fclose(f[c]);
    uint64_t rej = 0; std::string rs;
    for (int r = 1; r < v6::REJ_NUM; ++r) { rej += st.rejected[r]; if (st.rejected[r]) rs += std::string(" ") + v6::reject_name(r) + "=" + std::to_string(st.rejected[r].load()); }
    std::printf("REPLAY packets %llu accepted %llu rejected %llu%s bad_length %llu has_time_or_eob %llu frames %llu partial %llu lo_half_last %08x samples %llu %llu %llu %llu\n",
                (unsigned long long)pk, (unsigned long long)st.pkts.load(), (unsigned long long)rej, rs.c_str(), (unsigned long long)bad_len,
                (unsigned long long)ht_or_eob, (unsigned long long)st.frames.load(), (unsigned long long)st.partial_words.load(), 0u,
                (unsigned long long)samples[0], (unsigned long long)samples[1], (unsigned long long)samples[2], (unsigned long long)samples[3]);
    if (pfmt == v6::FMT_V61)
        std::printf("V61 raw_pkts %llu raw_samples %llu idx_back %llu raw_gap %llu dbfs_checked %llu dbfs_bad %llu\n",
                    (unsigned long long)st.raw_pkts.load(), (unsigned long long)st.raw_samples.load(), (unsigned long long)st.idx_back.load(),
                    (unsigned long long)st.raw_gap.load(), (unsigned long long)st.dbfs_checked.load(), (unsigned long long)st.dbfs_bad.load());
    return 0;
}
