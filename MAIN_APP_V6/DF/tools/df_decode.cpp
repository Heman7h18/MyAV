// df_decode <file>... - decodes files holding one or more DF packets back to back and
// prints every field. Exit 1 if any file has a bad packet. Handy for checking what a
// module or the AoA team sends (save their stream to a file, then run this).
#include "df_packets.hpp"

#include <cstdio>
#include <fstream>
#include <iterator>

static void print_iq(const std::vector<df::cf32>& iq, unsigned n_ant, uint32_t n_samples) {
    if (n_samples == 0) { std::printf("    (no IQ)\n"); return; }
    for (unsigned a = 0; a < n_ant; ++a) {
        std::printf("    ant row %u:", a);
        for (uint32_t k = 0; k < n_samples && k < 4; ++k) {
            auto c = iq[size_t(a) * n_samples + k];
            std::printf(" (%g,%g)", c.real(), c.imag());
        }
        std::printf("%s\n", n_samples > 4 ? " ..." : "");
    }
}

static void print(const df::Packet& p) {
    const auto& h = p.hdr;
    std::printf("%s  req_id=%u seq=%u time_ns=%llu payload_len=%u\n", df::type_name(h.type),
                h.req_id, h.seq, (unsigned long long)h.time_ns, h.payload_len);
    if (auto m = std::get_if<df::ModuleRequest>(&p.body)) {
        std::printf("  cf_hz=%.6f src=%u(%s) velocity=%s\n", m->cf_hz, m->src, df::src_name(m->src),
                    std::isnan(m->velocity) ? "null" : (std::to_string(m->velocity) + " m/s").c_str());
    } else if (auto m = std::get_if<df::P1>(&p.body)) {
        std::printf("  cf_hz=%.6f bw_hz=%.3f gain_db=%g cycles=%u threshold_db=%g\n", m->cf_hz,
                    m->bw_hz, m->gain_db, m->cycles, m->threshold_db);
    } else if (auto m = std::get_if<df::P2>(&p.body)) {
        std::printf("  cf_hz=%.6f src=%u(%s) cycle=%u ant_mask=0x%X n_ant=%u samp_rate_hz=%.3f "
                    "n_samples=%u velocity=%g\n", m->cf_hz, m->src, df::src_name(m->src), m->cycle,
                    m->ant_mask, m->n_ant, m->samp_rate_hz, m->n_samples, m->velocity);
        print_iq(m->iq, m->n_ant, m->n_samples);
    } else if (auto m = std::get_if<df::P3>(&p.body)) {
        std::printf("  cf_hz=%.6f n_sources=%zu source_no=[", m->cf_hz, m->source_no.size());
        for (size_t i = 0; i < m->source_no.size(); ++i) std::printf("%s%u", i ? "," : "", m->source_no[i]);
        std::printf("]\n");
    } else if (auto m = std::get_if<df::P4>(&p.body)) {
        std::printf("  cf_hz=%.6f src=%u(%s) source_no=%u ant_mask=0x%X n_ant=%u samp_rate_hz=%.3f "
                    "n_samples=%u velocity=%g az_deg=%s el_deg=%s\n", m->cf_hz, m->src,
                    df::src_name(m->src), m->source_no, m->ant_mask, m->n_ant, m->samp_rate_hz,
                    m->n_samples, m->velocity,
                    df::is_null(m->az_deg) ? "null" : std::to_string(m->az_deg).c_str(),
                    df::is_null(m->el_deg) ? "null" : std::to_string(m->el_deg).c_str());
        print_iq(m->iq, m->n_ant, m->n_samples);
    } else if (auto m = std::get_if<df::CycleStart>(&p.body)) {
        std::printf("  cycle_no=%u n_freq=%zu cf_hz=[", m->cycle_no, m->cf_hz.size());
        for (size_t i = 0; i < m->cf_hz.size(); ++i) std::printf("%s%.6f", i ? "," : "", m->cf_hz[i]);
        std::printf("]\n");
    }
}

int main(int argc, char** argv) {
    if (argc < 2) { std::fprintf(stderr, "usage: %s <file>...\n", argv[0]); return 2; }
    int rc = 0;
    for (int i = 1; i < argc; ++i) {
        std::ifstream in(argv[i], std::ios::binary);
        if (!in) { std::perror(argv[i]); rc = 1; continue; }
        std::vector<uint8_t> data((std::istreambuf_iterator<char>(in)), {});
        std::printf("== %s (%zu bytes)\n", argv[i], data.size());
        df::Framer f;
        f.push(data.data(), data.size());
        try {
            while (auto p = f.next()) print(*p);
            if (f.buffered()) { std::printf("  ERROR: %zu trailing bytes (incomplete packet)\n", f.buffered()); rc = 1; }
        } catch (const df::PacketError& e) {
            std::printf("  ERROR: %s\n", e.what());
            rc = 1;
        }
    }
    return rc;
}
