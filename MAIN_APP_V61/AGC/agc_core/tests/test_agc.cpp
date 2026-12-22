// Parity with the Python reference (tests/fixtures/agc_cases.csv, written by tools/make_fixtures.py)
// plus a few hand-checked cases from the bench notes.
#include "agc/agc.hpp"
#include "test_framework.hpp"

#include <fstream>
#include <sstream>
#include <string>
#include <vector>

using namespace agc;

namespace {
const std::string kRoot = AGC_PROJECT_ROOT;

CompTable comp() { return CompTable::loadCsv(kRoot + "/config/gain_compensation.csv"); }

// dBFS for a level at the ADC (Params::fs_dbm = 10): dBFS = ADC dBm - 10
double fdbfs(double adc_dbm) { return adc_dbm - 10.0; }

std::vector<std::string> split(const std::string& line) {
    std::vector<std::string> out;
    std::stringstream ss(line);
    std::string f;
    while (std::getline(ss, f, ',')) out.push_back(f);
    if (!line.empty() && line.back() == ',') out.push_back("");
    return out;
}
}  // namespace

AGC_TEST(comp_table_loads_35_measured_6_nearest) {
    const auto t = comp();
    EXPECT_EQ(t.size(), 41u);
    EXPECT_EQ(t.measuredCount(), 35u);
    EXPECT_NEAR(*t.lookup(446e6), 26, 0);
    EXPECT_TRUE(t.isMeasured(446e6));
    EXPECT_NEAR(*t.lookup(5.795e9), 51, 0);
    // Search look centres: value of the nearest measured frequency
    const double look[] = {155e6, 354e6, 394e6, 434e6, 474e6, 514e6};
    const double from[] = {161.975e6, 420e6, 420e6, 433.92e6, 450e6, 450e6};
    const double expect[] = {24, 25, 25, 26, 26, 26};
    for (int i = 0; i < 6; ++i) {
        EXPECT_NEAR(*t.lookup(look[i]), expect[i], 0);
        EXPECT_FALSE(t.isMeasured(look[i]));
        double f = 0;
        EXPECT_NEAR(*t.calculate(look[i], &f), expect[i], 0);
        EXPECT_NEAR(f, from[i], 0);
    }
}

AGC_TEST(comp_new_frequency_takes_nearest_and_is_added) {
    CompTable t = comp();
    EXPECT_NEAR(*t.lookup(600e6), 26, 0);                  // 450 (150 away) nearer than 780.5 (180.5)
    EXPECT_NEAR(*t.lookup(700e6), 31, 0);                  // 780.5 (80.5 away) nearer than 450 (250)
    EXPECT_EQ(t.size(), 41u);                              // lookup alone does not add
    bool added = false;
    EXPECT_NEAR(*t.lookupOrAdd(600e6, &added), 26, 0);
    EXPECT_TRUE(added);
    EXPECT_EQ(t.size(), 42u);
    EXPECT_NEAR(*t.lookupOrAdd(600e6, &added), 26, 0);
    EXPECT_FALSE(added);                                   // second time: already in the table
    t.set(600e6, 99, false);                               // a nearest point is never used for others
    EXPECT_NEAR(*t.calculate(601e6), 26, 0);
    EXPECT_NEAR(*t.lookup(100e6), 24, 0);                  // below the table: lowest point (131.55)
    EXPECT_NEAR(*t.lookup(6e9), 51, 0);                    // above: highest point (5.795 GHz)
    EXPECT_FALSE(CompTable{}.lookup(446e6).has_value());   // nothing measured at all
}

AGC_TEST(agc_new_frequency_saved_to_csv) {
    const std::string path = std::string(AGC_TEST_TMP) + "/comp_save_test.csv";
    comp().saveCsv(path);
    RffeAgc a(CompTable::loadCsv(path));
    a.setCompSavePath(path);
    const Command c = a.firstFrame(1.0e9);                 // nearest 0.9475 GHz (35)
    EXPECT_NEAR(c.comp_db, 35, 0);
    EXPECT_TRUE(c.comp_calculated);
    EXPECT_NEAR(c.comp_from_hz, 0.9475e9, 1);
    EXPECT_NEAR(c.usrp_gain_setting, 35, 0);
    const CompTable back = CompTable::loadCsv(path);       // written to the file
    EXPECT_EQ(back.size(), 42u);
    EXPECT_EQ(back.measuredCount(), 35u);
    EXPECT_NEAR(*back.lookup(1.0e9), 35, 0);
    EXPECT_FALSE(back.isMeasured(1.0e9));
    const Command m = a.firstFrame(446e6);
    EXPECT_FALSE(m.comp_calculated);
    EXPECT_NEAR(m.comp_from_hz, 446e6, 0);
}

AGC_TEST(agc_runs_fully_at_new_frequency_354) {
    // 354 MHz (UHF 1, comp 25 from 420 MHz). Lookup in use, then a measurement:
    RffeAgc a(comp());
    const Command l = a.firstFrame(354e6);
    EXPECT_NEAR(l.comp_db, 25, 0);
    EXPECT_NEAR(l.usrp_gain_setting, 25, 0);
    // -90 dBm at the antenna with G_lookup in use, U = 0: ADC = -90 - 3 + G; dBFS = ADC - 10
    const double dbfs = -90 - 3 + l.rffe_gain_db - 10;
    const Command c = a.update(354e6, dbfs);
    EXPECT_NEAR(*c.input_power_dbm, -90, 1e-9);            // P
    EXPECT_NEAR(c.rffe_gain_db, 83, 0);                    // T = -10 + 90 + 3 = 83 -> all RFFE
    EXPECT_EQ(c.lna_word, std::string("1111"));
    EXPECT_NEAR(c.dca_db, 5, 0);
    EXPECT_NEAR(c.usrp_gain_setting, 25, 0);               // comp 25 + U 0
    EXPECT_TRUE(c.comp_calculated);
}

AGC_TEST(bench_example_minus90_at_446) {
    RffeAgc a(comp());
    Command c0 = a.update(446e6, -999);                  // first visit: lookup, dBFS ignored
    EXPECT_TRUE(c0.action == Action::Lookup);
    EXPECT_NEAR(c0.rffe_gain_db, 26.5, 0);
    EXPECT_EQ(c0.lna_word, std::string("0110"));
    EXPECT_NEAR(c0.usrp_gain_setting, 26, 0);

    Command c1 = a.update(446e6, fdbfs(-66.5));          // measured with G 26.5: ADC -66.5 dBm
    EXPECT_NEAR(*c1.input_power_dbm, -90, 1e-9);
    EXPECT_NEAR(c1.rffe_gain_db, 83, 0);
    EXPECT_EQ(c1.lna_word, std::string("1111"));
    EXPECT_EQ(c1.lna_bits, 0xF);
    EXPECT_NEAR(c1.dca_db, 5, 0);
    EXPECT_EQ(c1.dca_code, 10);
    EXPECT_EQ(c1.dca_word, std::string("001010"));
    EXPECT_NEAR(c1.usrp_gain_setting, 26, 0);

    Command c2 = a.update(446e6, fdbfs(-10.0));          // measured with G 83: on target (-20 dBFS)
    EXPECT_TRUE(c2.action == Action::Keep);
}

AGC_TEST(minus100_needs_extra_2945_gain) {
    RffeAgc a(comp());
    Command c = a.update(446e6, fdbfs(-100 - 3 + 12), 12, 26);   // G 12 in use, 2945 at comp
    EXPECT_TRUE(c.action == Action::ExtraUsrp);
    EXPECT_NEAR(c.rffe_gain_db, 88, 0);
    EXPECT_NEAR(c.usrp_extra_db, 5, 0);
    EXPECT_NEAR(c.usrp_gain_setting, 31, 0);
}

AGC_TEST(parity_with_python) {
    std::ifstream in(kRoot + "/tests/fixtures/agc_cases.csv");
    EXPECT_TRUE(in.good());
    std::string line;
    std::getline(in, line);                              // header
    Params p;
    p.fs_dbm = 10.0;                                     // same as the Python monitor (FFT dBFS + 10)
    RffeAgc a(comp(), p);
    int n = 0;
    while (std::getline(in, line)) {
        const auto f = split(line);
        if (f.size() < 15) continue;
        const double hz = std::stod(f[1]);
        Command c;
        if (f[0] == "lookup") {
            a.reset();
            c = a.firstFrame(hz);
        } else {
            c = a.update(hz, std::stod(f[2]), std::stod(f[3]), std::stod(f[4]));
            EXPECT_EQ(int(c.usrp_limit), std::stoi(f[14]));
        }
        const bool ok = std::string(toString(c.action)) == f[5] && c.rffe_gain_db == std::stod(f[6]) &&
                        c.lna_word == f[7] && c.dca_db == std::stod(f[8]) && c.dca_word == f[9] &&
                        c.usrp_gain_setting == std::stod(f[10]) && c.usrp_extra_db == std::stod(f[11]);
        if (!ok) agc::test::reportFailure(__FILE__, __LINE__, "row " + std::to_string(n + 2) + ": " + line);
        const double p = c.input_power_dbm ? *c.input_power_dbm : *c.lookup_power_dbm;
        EXPECT_NEAR(p, std::stod(f[12]), 1e-9);
        EXPECT_NEAR(c.adc_dbm_expected, std::stod(f[13]), 1e-9);
        ++n;
    }
    EXPECT_EQ(n, 489);
}

// ---- first-visit lookup table ("AGC gain table.xlsx") ----
namespace {
LookupTable lookupTable() { return LookupTable::loadCsv(kRoot + "/config/lookup_table.csv"); }
std::vector<std::vector<double>> excelRows(const std::string& name) {   // tests/fixtures/excel_gain_table_*.csv
    std::ifstream in(kRoot + "/tests/fixtures/" + name);
    std::vector<std::vector<double>> rows;
    std::string line;
    while (std::getline(in, line)) {
        if (line.empty() || line[0] == '#' || line[0] == 'f') continue;
        std::vector<double> r;
        std::stringstream ss(line);
        std::string c;
        while (std::getline(ss, c, ',')) r.push_back(std::stod(c));
        rows.push_back(r);
    }
    return rows;
}
// frequencies the user took out of the lookup table (2026-12-16); 131.55 and 1090 MHz stay
const double kRemoved[] = {145e6, 161.975e6, 420e6, 446e6, 446.00625e6, 450e6, 868.4e6};
bool isRemoved(double f_hz) {
    for (double r : kRemoved) if (std::fabs(r - f_hz) < 1e3) return true;
    return false;
}
// gain adjustable and power adjustable as the AGC calculates them for a given Pr
std::pair<double, double> adjFor(RffeAgc& a, double f_hz, double prx) {
    const double c = *a.compTable().lookup(f_hz);
    const auto s = a.allocate(prx, c);
    const Command k = a.makeCommand(f_hz, s.g, s.u, c, Action::Lookup, s.limit, prx);
    return {k.rffe_gain_db + k.usrp_extra_db, k.adc_dbm_expected};
}
}  // namespace

AGC_TEST(lookup_matches_excel_100m_sheet) {
    // every row: Pr (link budget at 0.1 km), gain adjustable, power adjustable, gain compensation
    const auto rows = excelRows("excel_gain_table_100m.csv");
    EXPECT_EQ(rows.size(), 35u);
    RffeAgc a(comp());
    for (const auto& r : rows) {
        const double f = r[0] * 1e9;
        EXPECT_NEAR(a.linkBudgetDbm(f), r[3], 1e-6);
        const auto adj = adjFor(a, f, r[3]);
        EXPECT_NEAR(adj.first, r[4], 0);
        EXPECT_NEAR(adj.second, r[5], 1e-6);
        EXPECT_NEAR(*a.compTable().lookup(f), r[6], 0);
    }
    // config/lookup_table.csv: the Excel rows minus the 7 removed by the user + the 6 look centres = 34
    const LookupTable t = lookupTable();
    EXPECT_EQ(t.size(), 34u);
    for (const auto& r : rows) {
        const auto* row = t.find(r[0] * 1e9);
        if (isRemoved(r[0] * 1e9)) { EXPECT_TRUE(row == nullptr); continue; }
        EXPECT_TRUE(row != nullptr);
        if (row) { EXPECT_NEAR(row->prx_dbm, r[3], 1e-5); EXPECT_EQ(row->source, std::string("excel")); }
    }
}

AGC_TEST(lookup_removed_frequencies_are_calculated_again) {
    // 145, 161.975, 420, 446, 446.00625, 450, 868.4 MHz were taken out of the table (user, 2026-12-16).
    // Visiting one calculates it with the same formula (same values as the Excel) and adds it as calc.
    RffeAgc a(comp(), lookupTable());
    for (double f : kRemoved) EXPECT_TRUE(a.lookupTable().find(f) == nullptr);
    const Command c = a.firstFrame(446e6);
    EXPECT_FALSE(c.lookup_from_table);
    EXPECT_NEAR(*c.lookup_power_dbm, -33.42669717, 1e-5);
    EXPECT_NEAR(c.rffe_gain_db, 26.5, 0);
    EXPECT_NEAR(c.comp_db, 26, 0);                         // compensation table unchanged (measured at 446)
    EXPECT_EQ(a.lookupTable().size(), 35u);
    EXPECT_EQ(a.lookupTable().find(446e6)->source, std::string("calc"));
}

AGC_TEST(lookup_matches_excel_5km_sheet) {
    const auto rows = excelRows("excel_gain_table_5km.csv");
    EXPECT_EQ(rows.size(), 35u);
    Params p;
    p.lookup_distance_km = 5.0;
    RffeAgc a(comp(), p);
    for (const auto& r : rows) {
        const double f = r[0] * 1e9;
        EXPECT_NEAR(a.linkBudgetDbm(f), r[3], 1e-6);
        const auto adj = adjFor(a, f, r[3]);
        EXPECT_NEAR(adj.first, r[4], 0);
        EXPECT_NEAR(adj.second, r[5], 1e-6);
    }
}

AGC_TEST(lookup_first_visit_uses_table_row) {
    RffeAgc a(comp(), lookupTable());
    const Command c = a.firstFrame(1090e6);
    EXPECT_TRUE(c.lookup_from_table);
    EXPECT_NEAR(*c.lookup_power_dbm, -41.18853, 1e-5);
    EXPECT_NEAR(c.rffe_gain_db, 34, 0);
    EXPECT_EQ(c.lna_word, std::string("0110"));
    EXPECT_NEAR(c.dca_db, 10, 0);
    EXPECT_NEAR(c.usrp_gain_setting, 35, 0);
    EXPECT_EQ(a.lookupTable().size(), 34u);                // nothing added
}

AGC_TEST(lookup_has_the_6_look_centres) {
    const LookupTable t = lookupTable();
    const double f[] = {155e6, 354e6, 394e6, 434e6, 474e6, 514e6};
    const double gadj[] = {17, 24.5, 25.5, 26, 27, 27.5};
    RffeAgc a(comp(), lookupTable());
    for (int i = 0; i < 6; ++i) {
        const auto* r = t.find(f[i]);
        EXPECT_TRUE(r != nullptr);
        if (!r) continue;
        EXPECT_EQ(r->source, std::string("calc"));
        EXPECT_NEAR(r->prx_dbm, a.linkBudgetDbm(f[i]), 1e-5);
        const Command c = a.firstFrame(f[i]);
        EXPECT_TRUE(c.lookup_from_table);
        EXPECT_NEAR(c.rffe_gain_db, gadj[i], 0);
    }
    EXPECT_EQ(a.lookupTable().size(), 34u);
}

AGC_TEST(lookup_new_frequency_calculated_and_added) {
    const std::string path = std::string(AGC_TEST_TMP) + "/lookup_save_test.csv";
    RffeAgc a(comp(), lookupTable());
    a.saveLookupCsv(path);
    RffeAgc b(comp(), LookupTable::loadCsv(path));
    b.setLookupSavePath(path);
    const Command c = b.firstFrame(600e6);                 // not in the table
    EXPECT_FALSE(c.lookup_from_table);
    EXPECT_NEAR(*c.lookup_power_dbm, 32 - (92.44 + 20 * std::log10(0.6) + 20 * std::log10(0.1)), 1e-9);
    EXPECT_NEAR(c.rffe_gain_db, 29, 0);                    // gain adjustable = -10 + 36.00 + 3 = 29.00 -> 29
    EXPECT_NEAR(c.adc_dbm_expected, *c.lookup_power_dbm - 3 + 29, 1e-9);   // power adjustable = Pr - 3 + gain adj
    EXPECT_NEAR(c.comp_db, 26, 0);                         // nearest measured (450 MHz)
    const LookupTable back = LookupTable::loadCsv(path);   // written to the file
    EXPECT_EQ(back.size(), 35u);
    const auto* r = back.find(600e6);
    EXPECT_TRUE(r != nullptr);
    if (r) {
        EXPECT_EQ(r->source, std::string("calc"));
        EXPECT_NEAR(r->distance_km, 0.1, 0);
        EXPECT_NEAR(r->prx_dbm, *c.lookup_power_dbm, 1e-5);
    }
    EXPECT_TRUE(b.firstFrame(600e6).lookup_from_table);    // second time: from the table
    EXPECT_EQ(b.lookupTable().size(), 35u);
}
