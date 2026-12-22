// agc_service - the RFFE AGC (AGC/agc_core, unchanged) as its own program, connected to the scheduler the way the AoA is
// (2026-12-21). The core (mon_scheduler: monitoring + the DF scheduler inside) listens on its AGC port (default 5806); this
// program connects, says HELLO, and answers every INPUT with one DECISION (AGC/include/agc_wire.hpp):
//
//   core -> AGC   INPUT     after each monitoring look / DF capture: the v6.1 packet(s) of the capture (IQ) + the gains that
//                           were really in effect (2945 setting, RFFE gain)
//   AGC -> core   DECISION  the three 6-byte packets LNA, DCA, GAIN (one seq, the agreed format) + a JSON diagnostic
//
// Monitoring: one RffeAgc per lane (antenna / RFFE chain), as the AGC guide says (SCHEDULER_INTEGRATION.md 3.4: the packet's
// lane picks the AGC; rule 4: one AGC per receive chain); each lane works its own frequencies with its own words.
// DF (user, 2026-12-21: DF works on one frequency, so the gain is the same): ONE common decision for the four lanes, set by
// the strongest antenna, the same LNA / DCA words and 2945 gain on all four (the AoA phases stay matched). DF has its own AGC
// memory because DF switches to the DF antennas (rule 5), so monitoring's memory survives DF. (--df lane: each DF lane its own.)
// Compensation tables (rule 4): the measured table (RF1 RX1) is lane 2's (host lane map: lane l = Radio_<l/2> port l%2, so
// RF1 RX1 = Radio_1 port 0 = lane 2; HemP 2026-12-22, was lane 3 in 2nd cuts); lanes 0, 1, 3 use it until their
// own are measured (the loop still settles; P and the ADC level are off by the chains' difference, guide rule 2).
// The AGC keeps its state per frequency across reconnects of the core (rule 5: only RESET forgets).
//
//   agc_service [--core 127.0.0.1:5806] [--comp FILE] [--comp-is-lane L] [--comp-lane L=FILE] [--lookup FILE] [--save-tables]
//               [--df common|lane] [--policy strongest|total] [--quiet]
//     --comp / --lookup   the compensation and first-visit lookup tables (default: AGC/agc_core/config/*.csv)
//     --comp-is-lane L    the lane whose chain --comp was measured on (default 2: RF1 RX1 = lane 2)
//     --comp-lane L=FILE  lane L's own compensation table (rule 4). Default: gain_compensation_lane<L>.csv next to --comp if it
//                         exists, else --comp
//     --save-tables       a new frequency's row is written back into those files (agc.setCompSavePath / setLookupSavePath)
//     --df                common (default): one decision for the four DF lanes (the strongest antenna's), with the table of
//                         the --comp-is-lane lane; lane: each DF lane its own AGC and decision
//     --policy            which channel of a lane sets the gain (default strongest, as decided; total = sum of the slots)
//     --quiet             no line per changed decision (the summary every 10 s stays)
#include "agc/agc.hpp"
#include "agc/packet.hpp"
#include "agc/v61_packet.hpp"
#include "agc_wire.hpp"

#include <arpa/inet.h>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <csignal>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <memory>
#include <optional>
#include <sstream>
#include <string>
#include <thread>

namespace {

std::atomic<bool> g_stop{false};
void on_sig(int) { g_stop = true; }

void log(const char* fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    std::printf("[agc] ");
    std::vprintf(fmt, ap);
    std::printf("\n");
    std::fflush(stdout);
    va_end(ap);
}

std::string jnum(double v, const char* f = "%.2f") {
    if (!std::isfinite(v)) return "null";
    char b[48];
    std::snprintf(b, sizeof b, f, v);
    return b;
}
std::string jopt(const std::optional<double>& v) { return v ? jnum(*v) : "null"; }
std::string jstr(const std::string& s) { return "\"" + s + "\""; }   // only our own words: no escaping needed

int connect_to(const std::string& host, int port) {
    addrinfo hints{}, *res = nullptr;
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo(host.c_str(), std::to_string(port).c_str(), &hints, &res) != 0 || !res) return -1;
    int fd = ::socket(AF_INET, SOCK_STREAM, 0);
    if (fd >= 0 && ::connect(fd, res->ai_addr, res->ai_addrlen) != 0) { ::close(fd); fd = -1; }
    freeaddrinfo(res);
    if (fd >= 0) { int one = 1; setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one); }
    return fd;
}

bool send_all(int fd, const std::vector<uint8_t>& b) {
    size_t off = 0;
    while (off < b.size()) {
        const ssize_t n = ::send(fd, b.data() + off, b.size() - off, MSG_NOSIGNAL);
        if (n <= 0) return false;
        off += size_t(n);
    }
    return true;
}

struct Options {
    std::string host = "127.0.0.1";
    int port = agcw::DEFAULT_PORT;
    std::string comp = std::string(AGC_ROOT) + "/agc_core/config/gain_compensation.csv";
    int comp_of = 2;                         // the lane whose chain `comp` was measured on (RF1 RX1 = lane 2)
    std::array<std::string, 4> comp_lane;   // "" = gain_compensation_lane<L>.csv next to comp if it exists, else comp
    std::string lookup = std::string(AGC_ROOT) + "/agc_core/config/lookup_table.csv";
    bool save = false, quiet = false, df_common = true;
    agc::SlotPolicy policy = agc::SlotPolicy::Strongest;
};

bool file_exists(const std::string& p) {
    FILE* f = std::fopen(p.c_str(), "r");
    if (f) std::fclose(f);
    return f != nullptr;
}

class Service {
public:
    explicit Service(Options o) : o_(std::move(o)) {
        const size_t slash = o_.comp.rfind('/');
        const std::string dir = slash == std::string::npos ? "." : o_.comp.substr(0, slash);
        for (int l = 0; l < 4; l++) {   // rule 4: one table per receive chain; lane comp_of's table until a lane has its own
            if (o_.comp_lane[l].empty()) {
                const std::string own = dir + "/gain_compensation_lane" + std::to_string(l) + ".csv";
                o_.comp_lane[l] = file_exists(own) ? own : o_.comp;
            }
            own_[l] = o_.comp_lane[l] != o_.comp || l == o_.comp_of;
        }
        auto make = [&](const std::string& comp) {
            std::unique_ptr<agc::RffeAgc> a(new agc::RffeAgc(agc::CompTable::loadCsv(comp), agc::LookupTable::loadCsv(o_.lookup)));
            if (o_.save) { a->setCompSavePath(comp); a->setLookupSavePath(o_.lookup); }
            return a;
        };
        for (int l = 0; l < 4; l++) {
            mon_[l] = make(o_.comp_lane[l]);
            df_[l] = make(o_.comp_lane[l]);
            char lane_of[96];
            std::snprintf(lane_of, sizeof lane_of, " (lane %d's table: not measured on this lane's chain, AGC guide rule 4)", o_.comp_of);
            log("lane %d: compensation %zu rows (%zu measured) from %s%s", l, mon_[l]->compTable().size(),
                mon_[l]->compTable().measuredCount(), o_.comp_lane[l].c_str(),
                own_[l] ? (o_.comp_lane[l] == o_.comp ? " (measured on this lane's chain)" : " (its own)") : lane_of);
        }
        dfc_ = make(o_.comp_lane[o_.comp_of]);
        log("lookup %zu rows from %s%s; DF: %s", dfc_->lookupTable().size(), o_.lookup.c_str(), o_.save ? " (new rows written back)" : "",
            o_.df_common ? "one common decision for the four lanes (the strongest antenna's)" : "each lane its own AGC");
    }

    std::string hello() const {
        std::ostringstream s;
        s << "{\"name\":\"agc_service\",\"version\":2,\"policy\":" << jstr(agc::toString(o_.policy)) << ",\"df\":"
          << jstr(o_.df_common ? "common" : "lane") << ",\"comp\":[";
        for (int l = 0; l < 4; l++) s << (l ? "," : "") << jstr(own_[l] ? std::string("own") : "lane" + std::to_string(o_.comp_of));
        s << "],\"lookup_rows\":" << dfc_->lookupTable().size() << ",\"target_dbm\":" << jnum(dfc_->params().target_dbm)
          << ",\"tol_db\":" << jnum(dfc_->params().tol_db) << "}";
        return s.str();
    }

    // one INPUT -> its DECISION frame(s), encoded (empty: refused and logged, or a DF input waiting for its other lanes)
    std::vector<uint8_t> on_input(const agcw::Frame& f) {
        agcw::Input in;
        std::string err;
        if (!agcw::decode_input(f.payload, &in, &err)) return refuse(f, err);
        if (f.scope != agcw::MON && f.scope != agcw::DF) return refuse(f, "unknown scope " + std::to_string(f.scope));
        if (f.lane > 3) return refuse(f, "input for lane " + std::to_string(f.lane));
        if (in.packets.size() != 1) return refuse(f, "input with " + std::to_string(in.packets.size()) + " packets (1 expected)");
        const agc::V61Parse r = agc::parseV61Bytes(in.packets[0].data(), in.packets[0].size());
        if (!r.packet) return refuse(f, "v6.1 packet: " + r.error);
        if (r.packet->lane != f.lane)
            return refuse(f, "v6.1 packet for lane " + std::to_string(r.packet->lane) + " in a lane " + std::to_string(f.lane) + " input");
        Pending p{in, agc::agcInputFromV61(*r.packet, o_.policy), r.packet->loHz()};
        if (f.scope == agcw::MON) return answer(f, f.lane, *mon_[f.lane], p);
        if (!o_.df_common) return answer(f, f.lane, *df_[f.lane], p);
        // --df common: the core sends a capture's four lanes together (one tag); the strongest sets one decision for the four
        if (pend_tag_ != f.tag || pend_.empty()) {
            if (!pend_.empty()) log("DF capture %u: only %zu of 4 lanes came - not answered", pend_tag_, pend_.size());
            pend_.clear();
            pend_tag_ = f.tag;
        }
        pend_[f.lane] = p;
        if (pend_.size() < 4) return {};
        const Pending* best = nullptr;
        for (const auto& kv : pend_) {
            if (kv.second.lo != pend_.begin()->second.lo) { pend_.clear(); return refuse(f, "DF lanes with different LOs"); }
            const auto& lv = kv.second.a.level;
            if (!best || (lv.dbfs && (!best->a.level.dbfs || *lv.dbfs > *best->a.level.dbfs))) best = &kv.second;
        }
        const Pending chosen = *best;
        pend_.clear();
        agc::Command cmd;
        try {
            cmd = decide(*dfc_, chosen.lo, chosen.a.level, chosen.in);
        } catch (const std::exception& e) {
            return refuse(f, std::string("AGC: ") + e.what());
        }
        std::vector<uint8_t> out;
        for (uint8_t l = 0; l < 4; l++) {   // the same command to every lane, one seq each (the core keeps one decision per lane)
            const std::vector<uint8_t> b = emit(f, l, cmd, chosen.a, l == 0);
            out.insert(out.end(), b.begin(), b.end());
        }
        return out;
    }

    void on_reset(const agcw::Frame& f) {
        if (f.scope == agcw::DF) {
            for (int l = 0; l < 4; l++)
                if (f.lane == agcw::LANE_ALL || f.lane == l) df_[l]->reset();
            if (f.lane == agcw::LANE_ALL) dfc_->reset();
            pend_.clear();
            log("RESET: DF state cleared%s (next visit of every frequency = lookup)",
                f.lane == agcw::LANE_ALL ? "" : (" for lane " + std::to_string(f.lane)).c_str());
            return;
        }
        for (int l = 0; l < 4; l++)
            if (f.lane == agcw::LANE_ALL || f.lane == l) mon_[l]->reset();
        if (f.lane == agcw::LANE_ALL) log("RESET: monitoring state of every lane cleared");
        else log("RESET: monitoring lane %d state cleared", f.lane);
    }

    void summary() {
        std::string s;
        for (const auto& [a, n] : count_) s += std::string(s.empty() ? "" : ", ") + agc::toString(a) + " " + std::to_string(n);
        log("%llu decisions (%s), %llu refused", (unsigned long long)decisions_, s.empty() ? "none" : s.c_str(), (unsigned long long)refused_);
    }

private:
    struct Pending {
        agcw::Input in;          // the gains the core reports as applied
        agc::AgcInput a;         // the level from the packet's IQ
        double lo = 0;
    };

    std::vector<uint8_t> answer(const agcw::Frame& f, uint8_t lane, agc::RffeAgc& A, const Pending& p) {
        agc::Command cmd;
        try {
            cmd = decide(A, p.lo, p.a.level, p.in);
        } catch (const std::exception& e) {
            return refuse(f, std::string("AGC: ") + e.what());
        }
        return emit(f, lane, cmd, p.a, true);
    }

    // one DECISION frame: the three agreed packets (next seq) + the JSON diagnostic
    std::vector<uint8_t> emit(const agcw::Frame& f, uint8_t lane, const agc::Command& cmd, const agc::AgcInput& in, bool say) {
        seq_ = agc::nextSeq(seq_);
        const agc::DecisionPackets dp = agc::encodeDecision(cmd, seq_);
        count_[cmd.action]++;
        decisions_++;
        std::ostringstream j;
        j << "{\"action\":" << jstr(agc::toString(cmd.action)) << ",\"freq_hz\":" << jnum(cmd.freq_hz, "%.0f")
          << ",\"seq\":" << int(seq_) << ",\"dbfs\":" << jopt(in.level.dbfs) << ",\"peak_dbfs\":"
          << (in.level.dbfs ? jnum(in.level.peak_dbfs) : "null") << ",\"clipped\":" << (in.level.clipped ? "true" : "false")
          << ",\"n\":" << in.level.n << ",\"p_dbm\":" << jopt(cmd.input_power_dbm) << ",\"lookup_p_dbm\":" << jopt(cmd.lookup_power_dbm)
          << ",\"lookup_from_table\":" << (cmd.lookup_from_table ? "true" : "false") << ",\"lna\":" << jstr(cmd.lna_word)
          << ",\"dca_db\":" << jnum(cmd.dca_db, "%.1f") << ",\"rffe_gain_db\":" << jnum(cmd.rffe_gain_db, "%.1f")
          << ",\"gain\":" << jnum(cmd.usrp_gain_setting, "%.1f") << ",\"comp_db\":" << jnum(cmd.comp_db, "%.1f")
          << ",\"comp_calculated\":" << (cmd.comp_calculated ? "true" : "false") << ",\"usrp_limit\":" << (cmd.usrp_limit ? "true" : "false")
          << ",\"adc_dbm_expected\":" << jnum(cmd.adc_dbm_expected) << ",\"lane_used\":" << int(in.lane)
          << ",\"slot_used\":" << in.slot_used << "}";
        agcw::Frame out;
        out.type = agcw::DECISION;
        out.scope = f.scope;
        out.lane = lane;
        out.tag = f.tag;
        for (const auto& b : dp.bytes) out.payload.insert(out.payload.end(), b.begin(), b.end());
        const std::string js = j.str();
        out.payload.insert(out.payload.end(), js.begin(), js.end());
        if (say && !o_.quiet && cmd.action != agc::Action::Keep) {
            char who[40];
            if (f.scope == agcw::MON) std::snprintf(who, sizeof who, "MON lane %d", lane);
            else if (o_.df_common) std::snprintf(who, sizeof who, "DF all lanes (lane %d)", in.lane);
            else std::snprintf(who, sizeof who, "DF lane %d", lane);
            log("%s %.4f MHz: %-10s dBFS %s P %s dBm -> LNA %s DCA %4.1f dB 2945 %4.1f dB (seq %d, look %u)%s", who, cmd.freq_hz / 1e6,
                agc::toString(cmd.action), in.level.dbfs ? jnum(*in.level.dbfs, "%.1f").c_str() : "-",
                cmd.input_power_dbm ? jnum(*cmd.input_power_dbm, "%.1f").c_str() : jnum(cmd.lookup_power_dbm.value_or(NAN), "%.1f (lookup)").c_str(),
                cmd.lna_word.c_str(), cmd.dca_db, cmd.usrp_gain_setting, seq_, f.tag, in.level.clipped ? " CLIPPED" : "");
        }
        return agcw::encode(out);
    }

    // SCHEDULER_INTEGRATION.md sections 3.2 and 5: first visit = lookup; no IQ = keep; otherwise update() with the gains
    // that were REALLY in effect during the capture (what the core reports; the last command where it reports nothing)
    static agc::Command decide(agc::RffeAgc& A, double f, const agc::IqMeasurement& level, const agcw::Input& in) {
        if (!A.hasState(f)) return A.firstFrame(f);
        if (!level.dbfs) return agc::updateWithIq(A, f, level);
        const agc::Command last = *A.lastCommand(f);
        const double g = in.rffe_valid ? double(in.rffe_applied) : last.rffe_gain_db;
        const double u = in.usrp_valid ? double(in.usrp_applied) : last.usrp_gain_setting;
        return A.update(f, *level.dbfs, g, u);
    }

    std::vector<uint8_t> refuse(const agcw::Frame& f, const std::string& why) {
        refused_++;
        log("input refused (scope %s lane %d look %u): %s", f.scope == agcw::DF ? "DF" : "MON", f.lane, f.tag, why.c_str());
        return {};
    }

    Options o_;
    std::array<bool, 4> own_{};                              // lane L has its own compensation table
    std::array<std::unique_ptr<agc::RffeAgc>, 4> mon_, df_;  // one AGC per lane: monitoring, DF
    std::unique_ptr<agc::RffeAgc> dfc_;                      // --df common
    std::map<uint8_t, Pending> pend_;                        // --df common: the lanes of capture pend_tag_ so far
    uint32_t pend_tag_ = 0;
    uint8_t seq_ = 0;
    uint64_t decisions_ = 0, refused_ = 0;
    std::map<agc::Action, uint64_t> count_;
};

}  // namespace

int main(int argc, char** argv) {
    Options o;
    for (int i = 1; i < argc; i++) {
        auto arg = [&](const char* n) { return !std::strcmp(argv[i], n) && i + 1 < argc; };
        if (arg("--core")) {
            const std::string v = argv[++i];
            const size_t c = v.rfind(':');
            if (c == std::string::npos) { std::fprintf(stderr, "--core HOST:PORT\n"); return 2; }
            o.host = v.substr(0, c);
            o.port = std::atoi(v.c_str() + c + 1);
        } else if (arg("--comp")) o.comp = argv[++i];
        else if (arg("--comp-is-lane")) {
            o.comp_of = std::atoi(argv[++i]);
            if (o.comp_of < 0 || o.comp_of > 3) { std::fprintf(stderr, "--comp-is-lane 0..3\n"); return 2; }
        } else if (arg("--comp-lane")) {
            const std::string v = argv[++i];
            if (v.size() < 3 || v[0] < '0' || v[0] > '3' || v[1] != '=') { std::fprintf(stderr, "--comp-lane L=FILE (L 0..3)\n"); return 2; }
            o.comp_lane[v[0] - '0'] = v.substr(2);
        } else if (arg("--df")) {
            const std::string m = argv[++i];
            if (m == "lane") o.df_common = false;
            else if (m == "common") o.df_common = true;
            else { std::fprintf(stderr, "--df common|lane\n"); return 2; }
        }
        else if (arg("--lookup")) o.lookup = argv[++i];
        else if (!std::strcmp(argv[i], "--save-tables")) o.save = true;
        else if (!std::strcmp(argv[i], "--quiet")) o.quiet = true;
        else if (arg("--policy")) {
            const std::string p = argv[++i];
            if (p == "strongest") o.policy = agc::SlotPolicy::Strongest;
            else if (p == "total") o.policy = agc::SlotPolicy::Total;
            else { std::fprintf(stderr, "--policy strongest|total\n"); return 2; }
        } else {
            std::fprintf(stderr, "usage: agc_service [--core HOST:PORT] [--comp FILE] [--comp-is-lane L] [--comp-lane L=FILE] [--lookup FILE] "
                                 "[--save-tables] [--df common|lane] [--policy strongest|total] [--quiet]\n");
            return 2;
        }
    }
    std::signal(SIGINT, on_sig);
    std::signal(SIGTERM, on_sig);
    std::unique_ptr<Service> svc;
    try {
        svc.reset(new Service(o));
    } catch (const std::exception& e) {
        std::fprintf(stderr, "[agc] tables: %s\n", e.what());
        return 1;
    }
    log("connecting to the scheduler's AGC port %s:%d", o.host.c_str(), o.port);
    auto last_sum = std::chrono::steady_clock::now();
    bool said_wait = false;
    while (!g_stop) {
        const int fd = connect_to(o.host, o.port);
        if (fd < 0) {
            if (!said_wait) { log("scheduler not reachable on %s:%d - retrying every second", o.host.c_str(), o.port); said_wait = true; }
            for (int i = 0; i < 10 && !g_stop; i++) std::this_thread::sleep_for(std::chrono::milliseconds(100));
            continue;
        }
        said_wait = false;
        agcw::Frame h;
        h.type = agcw::HELLO;
        const std::string hs = svc->hello();
        h.payload.assign(hs.begin(), hs.end());
        if (!send_all(fd, agcw::encode(h))) { ::close(fd); continue; }
        log("connected to the scheduler (%s:%d)", o.host.c_str(), o.port);
        agcw::Framer fr;
        std::vector<uint8_t> buf(65536);
        while (!g_stop) {
            pollfd p{fd, POLLIN, 0};
            const int r = ::poll(&p, 1, 200);
            if (std::chrono::steady_clock::now() - last_sum > std::chrono::seconds(10)) { svc->summary(); last_sum = std::chrono::steady_clock::now(); }
            if (r < 0) break;
            if (r == 0) continue;
            const ssize_t n = ::recv(fd, buf.data(), buf.size(), 0);
            if (n <= 0) { log("scheduler closed the AGC link - reconnecting"); break; }
            fr.push(buf.data(), size_t(n));
            agcw::Frame f;
            bool ok = true;
            while (ok && fr.next(&f)) {
                if (f.type == agcw::INPUT) {
                    const std::vector<uint8_t> d = svc->on_input(f);
                    if (!d.empty()) ok = send_all(fd, d);
                } else if (f.type == agcw::RESET) {
                    svc->on_reset(f);
                } else {
                    log("frame type %d from the scheduler ignored", f.type);
                }
            }
            if (!fr.error().empty()) { log("broken stream from the scheduler (%s) - reconnecting", fr.error().c_str()); break; }
            if (!ok) { log("send to the scheduler failed - reconnecting"); break; }
        }
        ::close(fd);
    }
    svc->summary();
    log("stopped");
    return 0;
}
