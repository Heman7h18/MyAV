#include "v6_taps.hpp"
#include <cstdio>
#include <cstdlib>
int main(int, char** argv) {
    const v6::Taps h = v6::design_taps(std::atof(argv[2]));
    FILE* f = std::fopen(argv[1], "r"); if (!f) return 2; char b[64]; size_t i = 0, d = 0;
    while (std::fgets(b, sizeof b, f)) { const unsigned v = unsigned(std::strtoul(b, nullptr, 16)); if (i < h.size() && v != (uint32_t(h[i]) & 0x1FFFFFFu)) ++d; ++i; }
    std::printf("RTL tap file %zu values, C++ %zu, %zu differ, checksum %08x\n", i, h.size(), d, v6::tw_checksum(h));
    return (d || i != h.size()) ? 1 : 0;
}
