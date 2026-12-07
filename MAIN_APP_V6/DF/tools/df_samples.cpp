// df_samples <dir> - writes the fixed sample packets (tests/sample_set.hpp) as <dir>/<name>.bin
// Used by the C++ <-> Python byte-for-byte cross-check.
#include "df_packets.hpp"
#include "sample_set.hpp"

#include <cstdio>
#include <string>

int main(int argc, char** argv) {
    if (argc != 2) { std::fprintf(stderr, "usage: %s <out_dir>\n", argv[0]); return 2; }
    for (const auto& s : df_test::sample_set()) {
        auto b = df::encode(s.body, s.hdr);
        std::string path = std::string(argv[1]) + "/" + s.name + ".bin";
        FILE* f = std::fopen(path.c_str(), "wb");
        if (!f || std::fwrite(b.data(), 1, b.size(), f) != b.size()) {
            std::perror(path.c_str());
            return 1;
        }
        std::fclose(f);
        std::printf("%-10s %4zu bytes -> %s\n", s.name.c_str(), b.size(), path.c_str());
    }
    return 0;
}
