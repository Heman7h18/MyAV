#include "agc/agc.hpp"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <sstream>
#include <stdexcept>

namespace agc {

// ---------------- CompTable ----------------
CompTable CompTable::loadCsv(const std::string& path) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error("cannot open compensation table: " + path);
    CompTable t;
    std::string line;
    while (std::getline(in, line)) {
        const auto first = line.find_first_not_of(" \t\r");
        if (first == std::string::npos || line[first] == '#') continue;
        std::stringstream ss(line);
        std::string f, c, src;
        if (!std::getline(ss, f, ',') || !std::getline(ss, c, ',')) continue;
        std::getline(ss, src, ',');
        src.erase(std::remove_if(src.begin(), src.end(), [](unsigned char ch) { return std::isspace(ch); }), src.end());
        try {
            t.set(std::stod(f) * 1e9, std::stod(c), src.empty() || src == "measured");
        } catch (const std::invalid_argument&) {   // header line ("freq_ghz,compensation_db")
            continue;
        }
    }
    return t;
}

void CompTable::saveCsv(const std::string& path) const {
    const std::string tmp = path + ".tmp";
    {
        std::ofstream out(tmp);
        if (!out) throw std::runtime_error("cannot write compensation table: " + tmp);
        out << "# 2945 gain compensation. measured = user's measurement (generator -30 dBm into RF1 RX1;\n"
               "# compensation = 2945 gain setting at which the reading equals the input, net gain 0 dB).\n"
               "# nearest = not measured: the AGC uses the value of the nearest measured frequency.\n"
               "# Measure a nearest point and change its source to measured.\n"
               "# Real 2945 gain = setting - compensation.\n"
               "freq_ghz,compensation_db,source\n";
        char buf[96];
        for (const auto& [f, e] : table_) {
            std::snprintf(buf, sizeof buf, "%.9g,%g,%s\n", f / 1e9, e.comp_db, e.measured ? "measured" : "nearest");
            out << buf;
        }
        if (!out) throw std::runtime_error("cannot write compensation table: " + tmp);
    }
    if (std::rename(tmp.c_str(), path.c_str()) != 0) throw std::runtime_error("cannot replace " + path);
}

void CompTable::set(double freq_hz, double comp_db, bool measured) { table_[freq_hz] = Entry{comp_db, measured}; }

const CompTable::Entry* CompTable::find(double freq_hz) const {
    for (const auto& [f, e] : table_)
        if (std::fabs(f - freq_hz) < 1e3) return &e;
    return nullptr;
}

bool CompTable::isMeasured(double freq_hz) const {
    const Entry* e = find(freq_hz);
    return e && e->measured;
}

std::size_t CompTable::measuredCount() const {
    std::size_t n = 0;
    for (const auto& [f, e] : table_) n += e.measured ? 1 : 0;
    return n;
}

std::optional<double> CompTable::calculate(double freq_hz, double* from_hz) const {
    // the compensation of the nearest MEASURED frequency (equal distance: the lower frequency)
    const std::pair<const double, Entry>* best = nullptr;
    for (const auto& kv : table_) {
        if (!kv.second.measured) continue;
        if (!best || std::fabs(kv.first - freq_hz) < std::fabs(best->first - freq_hz)) best = &kv;
    }
    if (!best) return std::nullopt;                            // no measured point at all
    if (from_hz) *from_hz = best->first;
    return best->second.comp_db;
}

std::optional<double> CompTable::lookup(double freq_hz) const {
    if (const Entry* e = find(freq_hz)) return e->comp_db;
    return calculate(freq_hz);
}

std::optional<double> CompTable::lookupOrAdd(double freq_hz, bool* added) {
    if (added) *added = false;
    if (const Entry* e = find(freq_hz)) return e->comp_db;
    const auto c = calculate(freq_hz);
    if (c) {
        set(freq_hz, *c, false);
        if (added) *added = true;
    }
    return c;
}

// ---------------- LookupTable ----------------
namespace {
std::vector<std::string> splitCsv(const std::string& line) {
    std::vector<std::string> v;
    std::stringstream ss(line);
    std::string cell;
    while (std::getline(ss, cell, ',')) {
        cell.erase(std::remove_if(cell.begin(), cell.end(), [](unsigned char ch) { return std::isspace(ch); }), cell.end());
        v.push_back(cell);
    }
    return v;
}
}  // namespace

LookupTable LookupTable::loadCsv(const std::string& path) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error("cannot open lookup table: " + path);
    LookupTable t;
    std::string line;
    int c_f = -1, c_p = -1, c_d = -1, c_s = -1;
    while (std::getline(in, line)) {
        const auto first = line.find_first_not_of(" \t\r");
        if (first == std::string::npos || line[first] == '#') continue;
        const std::vector<std::string> v = splitCsv(line);
        if (c_f < 0) {                                       // header line
            for (int i = 0; i < static_cast<int>(v.size()); ++i) {
                if (v[i] == "freq_ghz") c_f = i;
                else if (v[i] == "power_received_dbm") c_p = i;
                else if (v[i] == "distance_km") c_d = i;
                else if (v[i] == "source") c_s = i;
            }
            if (c_f < 0 || c_p < 0)
                throw std::runtime_error("lookup table needs columns freq_ghz and power_received_dbm: " + path);
            continue;
        }
        if (static_cast<int>(v.size()) <= std::max(c_f, c_p)) continue;
        Row r;
        r.freq_hz = std::stod(v[c_f]) * 1e9;
        r.prx_dbm = std::stod(v[c_p]);
        if (c_d >= 0 && c_d < static_cast<int>(v.size()) && !v[c_d].empty()) r.distance_km = std::stod(v[c_d]);
        if (c_s >= 0 && c_s < static_cast<int>(v.size()) && !v[c_s].empty()) r.source = v[c_s];
        t.add(r);
    }
    return t;
}

void LookupTable::writeCsv(const std::string& path, const std::vector<std::string>& comments,
                           const std::vector<std::string>& header, const std::vector<std::vector<std::string>>& lines) {
    const std::string tmp = path + ".tmp";
    {
        std::ofstream out(tmp);
        if (!out) throw std::runtime_error("cannot write lookup table: " + tmp);
        for (const auto& c : comments) out << "# " << c << '\n';
        for (std::size_t i = 0; i < header.size(); ++i) out << (i ? "," : "") << header[i];
        out << '\n';
        for (const auto& l : lines) {
            for (std::size_t i = 0; i < l.size(); ++i) out << (i ? "," : "") << l[i];
            out << '\n';
        }
        if (!out) throw std::runtime_error("cannot write lookup table: " + tmp);
    }
    if (std::rename(tmp.c_str(), path.c_str()) != 0) throw std::runtime_error("cannot replace " + path);
}

const LookupTable::Row* LookupTable::find(double freq_hz) const {
    const Row* best = nullptr;
    for (const Row& r : rows_)
        if (std::fabs(r.freq_hz - freq_hz) < 1e3 && (!best || r.prx_dbm > best->prx_dbm)) best = &r;
    return best;
}

// ---------------- helpers ----------------
const char* toString(Action a) {
    switch (a) {
        case Action::Lookup: return "lookup";
        case Action::Keep: return "keep";
        case Action::RffeOnly: return "rffe_only";
        case Action::ExtraUsrp: return "extra_usrp";
        case Action::LessUsrp: return "less_usrp";
    }
    return "?";
}

double RffeAgc::roundHalf(double x) { return std::floor(x * 2.0 + 0.5) / 2.0; }   // agc.round_half

long long RffeAgc::key(double freq_hz) { return std::llround(freq_hz); }

RffeAgc::RffeAgc(CompTable comp, Params p) : comp_(std::move(comp)), p_(p) {}
RffeAgc::RffeAgc(CompTable comp, LookupTable lookup, Params p)
    : comp_(std::move(comp)), lookup_(std::move(lookup)), p_(p) {}

double RffeAgc::compOrThrow(double freq_hz) {
    bool added = false;
    const auto c = comp_.lookupOrAdd(freq_hz, &added);
    if (!c) throw std::out_of_range("compensation table has no measured point: " + std::to_string(freq_hz) + " Hz");
    if (added && !comp_save_path_.empty()) comp_.saveCsv(comp_save_path_);
    return *c;
}

double RffeAgc::lookupPower(double freq_hz, bool* from_table) {
    if (const LookupTable::Row* r = lookup_.find(freq_hz)) {
        *from_table = true;
        return r->prx_dbm;
    }
    *from_table = false;
    LookupTable::Row r;
    r.freq_hz = freq_hz;
    r.distance_km = p_.lookup_distance_km;
    r.prx_dbm = linkBudgetDbm(freq_hz);
    r.source = "calc";
    lookup_.add(r);
    if (!lookup_save_path_.empty()) saveLookupCsv(lookup_save_path_);
    return r.prx_dbm;
}

void RffeAgc::saveLookupCsv(const std::string& path) const {
    auto num = [](const char* fmt, double x) { char b[40]; std::snprintf(b, sizeof b, fmt, x); return std::string(b); };
    std::vector<LookupTable::Row> rows = lookup_.rows();
    std::stable_sort(rows.begin(), rows.end(), [](const auto& a, const auto& b) { return a.freq_hz < b.freq_hz; });
    std::vector<std::vector<std::string>> lines;
    for (const LookupTable::Row& r : rows) {
        std::vector<std::string> l = {num("%.9g", r.freq_hz / 1e9), num("%g", r.distance_km), num("%g", p_.il_db),
                                      num("%g", p_.gMax()), num("%.6f", r.prx_dbm)};
        const auto c = comp_.lookup(r.freq_hz);
        if (c) {
            const Split s = allocate(r.prx_dbm, *c);
            const Command k = makeCommand(r.freq_hz, s.g, s.u, *c, Action::Lookup, s.limit, r.prx_dbm);
            l.push_back(num("%g", k.rffe_gain_db + k.usrp_extra_db));       // gain adjustable (total)
            l.push_back(num("%.6f", k.adc_dbm_expected));                   // power adjustable
            l.push_back(num("%g", k.comp_db));
            l.push_back(k.lna_word);
            l.push_back(num("%g", k.dca_db));
            l.push_back(k.dca_word);
            l.push_back(num("%g", k.usrp_gain_setting));
        } else {
            l.insert(l.end(), 7, "");
        }
        l.push_back(r.source);
        lines.push_back(l);
    }
    char hdr[200];
    std::snprintf(hdr, sizeof hdr, "Pt %g dBm, Gtx %g dBi, Grx %g dBi; Pr = Pt + Gtx + Grx - FSPL, FSPL = 92.44 + 20log10(f GHz) + 20log10(d km)",
                  p_.pt_dbm, p_.gtx_dbi, p_.grx_dbi);
    LookupTable::writeCsv(path,
        {"First-visit lookup table (AGC gain table.xlsx, sheet \"gain table for 100m\").", hdr,
         "gain adjustable = -10 - Pr + 3 (0.5 dB); power adjustable = Pr - 3 + gain adjustable (ADC level).",
         "excel = row from the Excel; calc = added by the AGC for a new frequency (same formula).",
         "The AGC reads freq_ghz and power_received_dbm; the other columns are recalculated (for reading)."},
        {"freq_ghz", "distance_km", "insertion_loss_db", "gain_max_db", "power_received_dbm", "gain_adjustable_db",
         "power_adjustable_dbm", "gain_compensation_db", "lna_word", "dca_db", "dca_word", "usrp_setting", "source"},
        lines);
}

double RffeAgc::linkBudgetDbm(double freq_hz) const {   // agc.prx_estimate
    const double fspl = p_.fspl_k + 20.0 * std::log10(freq_hz / 1e9) + 20.0 * std::log10(p_.lookup_distance_km);
    return p_.pt_dbm + p_.gtx_dbi + p_.grx_dbi - fspl;
}

// RFFE first, the 2945 only for what the RFFE cannot give (rx_level_monitor.RffeAGC.alloc)
RffeAgc::Split RffeAgc::allocate(double p_dbm, double comp_db) const {
    const double t = roundHalf(std::min(p_.target_dbm - p_dbm + p_.il_db,
                                        p_.target_dbm - p_.noise_floor_dbm + p_.il_db));
    Split s{};
    if (t > p_.gMax()) {
        s.u = t - p_.gMax();
        s.action = Action::ExtraUsrp;
    } else if (t < p_.gMin()) {
        s.u = t - p_.gMin();
        s.action = Action::LessUsrp;
    } else {
        s.u = 0.0;
        s.action = Action::RffeOnly;
    }
    const double u_min = p_.usrp_gain_min - comp_db, u_max = p_.usrp_gain_max - comp_db;
    s.u = std::clamp(s.u, u_min, u_max);
    s.g = std::clamp(t - s.u, p_.gMin(), p_.gMax());
    s.limit = (s.u != t - s.g);
    return s;
}

Command RffeAgc::makeCommand(double freq_hz, double g, double u, double comp, Action a, bool limit,
                             std::optional<double> p_dbm) const {
    // agc.split_gain: N = ceil(G / 22) (0 when G <= 0), DCA = N*22 - G
    int n = 0;
    if (g > 0) n = std::min(p_.n_lna, static_cast<int>(std::ceil(g / p_.lna_gain_db - 1e-9)));
    const double dca = roundHalf(n * p_.lna_gain_db - g);
    if (dca < 0 || dca > p_.dca_max_db) throw std::logic_error("DCA out of range");

    static const char* kLnaWords[] = {"0000", "0100", "0110", "0111", "1111"};   // agc.LNA_WORDS
    Command c;
    c.freq_hz = freq_hz;
    c.action = a;
    c.usrp_limit = limit;
    c.rffe_gain_db = g;
    c.lnas_on = n;
    c.lna_word = kLnaWords[n];
    c.lna_bits = static_cast<std::uint8_t>(std::stoi(c.lna_word, nullptr, 2));
    c.dca_db = dca;
    c.dca_code = static_cast<std::uint8_t>(std::lround(dca / p_.dca_step_db));
    for (int b = 5; b >= 0; --b) c.dca_word += ((c.dca_code >> b) & 1) ? '1' : '0';
    c.comp_db = comp;
    c.comp_calculated = !comp_.isMeasured(freq_hz);
    c.comp_from_hz = freq_hz;
    if (c.comp_calculated) comp_.calculate(freq_hz, &c.comp_from_hz);
    c.usrp_extra_db = u;
    c.usrp_gain_setting = comp + u;
    if (a == Action::Lookup) c.lookup_power_dbm = p_dbm; else c.input_power_dbm = p_dbm;
    c.adc_dbm_expected = p_dbm.value_or(0.0) - p_.il_db + n * p_.lna_gain_db - dca + u;
    return c;
}

// ---------------- AGC ----------------
Command RffeAgc::firstFrame(double freq_hz) {
    const double comp = compOrThrow(freq_hz);
    bool from_table = false;
    const double p_est = lookupPower(freq_hz, &from_table);
    const Split s = allocate(p_est, comp);
    Command c = makeCommand(freq_hz, s.g, s.u, comp, Action::Lookup, s.limit, p_est);
    c.lookup_from_table = from_table;
    last_[key(freq_hz)] = c;
    return c;
}

Command RffeAgc::update(double freq_hz, double dbfs) {
    const auto it = last_.find(key(freq_hz));
    if (it == last_.end()) return firstFrame(freq_hz);
    return update(freq_hz, dbfs, it->second.rffe_gain_db, it->second.usrp_gain_setting);
}

Command RffeAgc::update(double freq_hz, double dbfs, double g_now, double usrp_setting_now) {
    const double comp = compOrThrow(freq_hz);
    const double u_now = usrp_setting_now - comp;                     // real 2945 gain in use
    const double adc_dbm = dbfs + p_.fs_dbm;                          // dBFS -> dBm at the ADC
    const double p = adc_dbm + p_.il_db - g_now - u_now;              // input power P

    Command c;
    if (std::fabs(p - p_.il_db + g_now + u_now - p_.target_dbm) <= p_.tol_db) {
        c = makeCommand(freq_hz, g_now, u_now, comp, Action::Keep, false, p);
    } else {
        const Split s = allocate(p, comp);
        c = makeCommand(freq_hz, s.g, s.u, comp, s.action, s.limit, p);
    }
    last_[key(freq_hz)] = c;
    return c;
}

bool RffeAgc::hasState(double freq_hz) const { return last_.count(key(freq_hz)) != 0; }
std::optional<Command> RffeAgc::lastCommand(double freq_hz) const {
    const auto it = last_.find(key(freq_hz));
    if (it == last_.end()) return std::nullopt;
    return it->second;
}
void RffeAgc::reset() { last_.clear(); }
void RffeAgc::reset(double freq_hz) { last_.erase(key(freq_hz)); }

}  // namespace agc
