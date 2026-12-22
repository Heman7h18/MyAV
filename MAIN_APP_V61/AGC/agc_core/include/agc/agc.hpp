#pragma once

// RFFE AGC - C++17 port of the AGC logic in ../../rx_level_monitor.py (class RffeAGC + the
// "RFFE connected" input-power step) and ../../agc.py (constants, link budget, gain split).
//
// Per frame and per frequency:
//   dBFS (from the IQ, see iq_power.hpp)  ->  ADC dBm = dBFS + 10
//                         ->  P = ADC dBm + IL - G_in_use - U_in_use        (U = 2945 setting - compensation)
//                         ->  T = TARGET - P + IL   (capped at TARGET - NOISE_FLOOR + IL = 128)
//                         ->  RFFE gain G = T within -31.5 .. 88; the 2945 only gives the rest
//                         ->  outputs: LNA word (4 bits), DCA word (6 bits), 2945 gain setting (dB)
//
// No dependencies (no UHD, no Qt). Sending the outputs to the hardware is the scheduler's job.

#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <vector>

namespace agc {

// ---------------- constants (agc.py) ----------------
struct Params {
    double target_dbm = -10.0;        // level wanted at the ADC
    double tol_db = 1.0;              // no change while the ADC level is within +/- tol of the target
    double il_db = 3.0;               // RFFE insertion loss before LNA1
    double lna_gain_db = 22.0;        // per LNA
    int n_lna = 4;
    double dca_max_db = 31.5;         // DCA range 0 .. 31.5 dB
    double dca_step_db = 0.5;         // DCA LSB
    double noise_floor_dbm = -135.0;  // caps the total gain at target - noise_floor + IL = 128 dB
    // dBFS -> dBm at the ADC: ADC dBm = dBFS + fs_dbm. Decided: fs_dbm = 10 with
    // dBFS = 10 log10(mean(I^2+Q^2) / 2^31) (iq_power.hpp). Note: with 2^31 a full-scale sine reads
    // -3.01 dBFS, so these dBm are 3.01 dB below the bench calibration (+10 dBm = full-scale sine).
    double fs_dbm = 10.0;
    double usrp_gain_min = 0.0;       // 2945 gain setting range (UHD reports 0 .. 99, step 0.5)
    double usrp_gain_max = 99.0;
    // link budget for the first-frame lookup (agc.py prx_estimate)
    double lookup_distance_km = 0.1;
    double pt_dbm = 26.0;
    double gtx_dbi = 3.0;
    double grx_dbi = 3.0;
    double fspl_k = 92.44;            // f in GHz, d in km

    double gMin() const { return -dca_max_db; }                 // all LNAs bypassed, DCA full
    double gMax() const { return n_lna * lna_gain_db; }         // all LNAs on, DCA 0 (88 dB)
};

// ---------------- compensation table ----------------
// 2945 gain setting at which the 2945's net gain is 0 dB, per frequency. Real 2945 gain U = setting - comp.
// Measured points come from the user's table (gain_compensation.csv). A frequency that is not in the
// table takes the compensation of the NEAREST MEASURED frequency and is added to the table marked
// "nearest" (only measured points are used for this). The AGC then calculates P, T, G and U as usual.
class CompTable {
public:
    struct Entry { double comp_db = 0; bool measured = true; };

    // CSV: "freq_ghz,compensation_db[,source]" lines, source = measured (default) or nearest;
    // '#' comments and a header line are skipped.
    static CompTable loadCsv(const std::string& path);
    // Writes the whole table (measured + nearest) in the same format.
    void saveCsv(const std::string& path) const;

    void set(double freq_hz, double comp_db, bool measured = true);
    // Entry within 1 kHz, else the nearest measured value (not stored). Empty only if nothing is measured.
    std::optional<double> lookup(double freq_hz) const;
    // Same, and the nearest value is added to the table. Returns true in *added when it added one.
    std::optional<double> lookupOrAdd(double freq_hz, bool* added = nullptr);
    // The nearest measured point's compensation; *from_hz = that point's frequency.
    std::optional<double> calculate(double freq_hz, double* from_hz = nullptr) const;
    bool isMeasured(double freq_hz) const;           // an entry within 1 kHz that was measured

    std::size_t size() const { return table_.size(); }
    std::size_t measuredCount() const;
    const std::map<double, Entry>& entries() const { return table_; }   // freq Hz -> entry

private:
    const Entry* find(double freq_hz) const;
    std::map<double, Entry> table_;
};

// ---------------- first-visit lookup table ----------------
// The user's "AGC gain table.xlsx", sheet "gain table for 100m" (Pt 26 dBm, Gtx 3, Grx 3, 0.1 km):
//   power received   Pr = Pt + Gtx + Grx - FSPL,  FSPL = 92.44 + 20 log10(f GHz) + 20 log10(d km)
//   gain adjustable  = -10 - Pr + 3, rounded to 0.5 dB
//   power adjustable = Pr - 3 + gain adjustable          (level expected at the ADC)
//   gain compensation (from the compensation table)
// The first visit of a frequency takes Pr from its row. A frequency not in the table is calculated the
// same way (Params: Pt, Gtx, Grx, lookup_distance_km) and added as a "calc" row.
class LookupTable {
public:
    struct Row {
        double freq_hz = 0;
        double distance_km = 0;
        double prx_dbm = 0;            // power received (Pr)
        std::string source = "excel";  // excel | calc
    };
    // CSV with a header line; the AGC reads the columns freq_ghz and power_received_dbm (distance_km and
    // source if present). Other columns (gain adjustable, power adjustable, ...) are for reading only:
    // the AGC recalculates them. '#' lines are comments.
    static LookupTable loadCsv(const std::string& path);
    // Generic writer: comment lines, header, one line of cells per row (RffeAgc::saveLookupCsv fills them).
    static void writeCsv(const std::string& path, const std::vector<std::string>& comments,
                         const std::vector<std::string>& header, const std::vector<std::vector<std::string>>& lines);
    void add(const Row& r) { rows_.push_back(r); }
    const Row* find(double freq_hz) const;   // within 1 kHz (strongest Pr if a frequency is listed twice)
    const std::vector<Row>& rows() const { return rows_; }
    std::size_t size() const { return rows_.size(); }

private:
    std::vector<Row> rows_;
};

// ---------------- output ----------------
enum class Action {
    Lookup,      // first frame on this frequency: link-budget gain, no measurement used
    Keep,        // ADC level within +/- tol of the target: nothing changes
    RffeOnly,    // RFFE gives all of T, the 2945 stays at its compensation gain
    ExtraUsrp,   // T > 88: all LNAs on, DCA 0, the 2945 adds T - 88
    LessUsrp,    // T < -31.5: all LNAs bypassed, DCA full, the 2945 gives T + 31.5 (negative)
};
const char* toString(Action a);

struct Command {
    double freq_hz = 0;
    Action action = Action::Lookup;
    bool usrp_limit = false;          // the 2945 could not give all it was asked for

    // RFFE
    double rffe_gain_db = 0;          // G = n_lna * 22 - dca_db
    int lnas_on = 0;
    std::uint8_t lna_bits = 0;        // bit 3 = LNA1 ... bit 0 = LNA4, 1 = ON
    std::string lna_word;             // "LNA1 LNA2 LNA3 LNA4", e.g. "0111"
    double dca_db = 0;
    std::uint8_t dca_code = 0;        // 0 .. 63 steps of 0.5 dB
    std::string dca_word;             // 6-bit binary, e.g. "001010"

    // 2945
    double comp_db = 0;               // compensation for this frequency
    bool comp_calculated = false;     // comp_db not measured here: taken from the nearest measured frequency
    double comp_from_hz = 0;          // the measured frequency comp_db comes from (= freq if measured)
    double usrp_extra_db = 0;         // U: gain above (or below) the compensation gain
    double usrp_gain_setting = 0;     // what to send to the 2945: comp + U

    // diagnostics
    std::optional<double> input_power_dbm;   // P (empty on Lookup: estimate in lookup_power_dbm)
    std::optional<double> lookup_power_dbm;  // link-budget P used on Lookup
    bool lookup_from_table = false;          // Lookup: Pr from a lookup-table row (false: calculated, row added)
    double adc_dbm_expected = 0;             // P - IL + G + U with this command
};

// ---------------- the AGC ----------------
class RffeAgc {
public:
    RffeAgc(CompTable comp, Params p = {});
    RffeAgc(CompTable comp, LookupTable lookup, Params p = {});

    // First visit of a frequency (or after reset): lookup gain. A frequency not in the compensation
    // table takes the nearest measured frequency's compensation (see CompTable).
    Command firstFrame(double freq_hz);

    // One measurement at freq_hz. Uses the last command returned for this frequency as the
    // gain that was in use when dbfs was measured (the scheduler must have applied it).
    // On the first visit (no command yet) this returns firstFrame(freq_hz) and ignores dbfs.
    Command update(double freq_hz, double dbfs);

    // Same, but with the gains that were really applied during the capture (use this when the
    // scheduler could not apply the last command, e.g. a write failed).
    Command update(double freq_hz, double dbfs, double rffe_gain_applied_db, double usrp_setting_applied);

    bool hasState(double freq_hz) const;
    std::optional<Command> lastCommand(double freq_hz) const;   // the command now in use for freq_hz
    void reset();                     // forget all frequencies (next visit = lookup)
    void reset(double freq_hz);

    const Params& params() const { return p_; }
    const CompTable& compTable() const { return comp_; }
    const LookupTable& lookupTable() const { return lookup_; }
    // A new frequency's lookup row is added to the table; with a path set the table is written there too.
    void setLookupSavePath(const std::string& path) { lookup_save_path_ = path; }
    // Writes the lookup table with all columns (same as the Excel sheet + LNA / DCA / 2945 setting).
    void saveLookupCsv(const std::string& path) const;
    // When a frequency not in the table is first used, its (nearest) compensation is added to the
    // table; with a path set, the whole table is then written to that CSV (usually the file it was
    // loaded from), so the next start has it too.
    void setCompSavePath(const std::string& path) { comp_save_path_ = path; }

    // building blocks (public for tests)
    static double roundHalf(double x);
    double linkBudgetDbm(double freq_hz) const;
    struct Split { double g; double u; Action action; bool limit; };
    Split allocate(double p_dbm, double comp_db) const;
    Command makeCommand(double freq_hz, double g, double u, double comp, Action a, bool limit,
                        std::optional<double> p_dbm) const;

private:
    double compOrThrow(double freq_hz);
    double lookupPower(double freq_hz, bool* from_table);
    static long long key(double freq_hz);   // frequency key, 1 Hz resolution

    CompTable comp_;
    std::string comp_save_path_;              // where new (nearest) frequencies are written (empty = not saved)
    LookupTable lookup_;
    std::string lookup_save_path_;
    Params p_;
    std::map<long long, Command> last_;       // last command per frequency = what is in use
};

}  // namespace agc
