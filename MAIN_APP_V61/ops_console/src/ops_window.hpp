// ops_window.hpp - the Operations tab (user 2026-12-01: "MON and DF work I should see in 1 tab ... there only I should get the
// request ... everything in 1 tab, I need every information"; "change the search bandwidth of all modules in the UI; disable the
// modules channel-wise" - per lane since the FPGA naming, docs/NAMING.md).
//
// Every value shown comes from a real source, with its age; nothing is filled in:
//   core feed   127.0.0.1:5310  JSON lines: plan, status (gain, lock, disabled, DF active), every look, module clients;
//                               control lines back: DISABLE / ENABLE / GAIN / PIN / UNPIN
//   DF gate     127.0.0.1:5812  list | approve ID | reject ID | end ID   (the requests waiting for the user's Approve)
//   DF results  127.0.0.1:5803  P4 packets (AZ / EL from the AoA)
//   core log    cpp/mon_scheduler.log  the DF steps (scan frame, P3, track round, lost, finished) and the control answers
//   /proc       which module processes run; the running core's own options (rates, disabled lanes)
//   config/lanes.conf  the bandwidth / lane settings (written here, used by run_all.sh restart-core)
#pragma once
#include <QFile>
#include <QJsonArray>
#include <QJsonObject>
#include <QMap>
#include <QStringList>
#include <QTcpSocket>
#include <QTimer>
#include <QWidget>
#include <array>
#include <vector>

class QCheckBox;
class QComboBox;
class QLineEdit;
class QDoubleSpinBox;
class QLabel;
class QPlainTextEdit;
class QPushButton;
class QTableWidget;
class PolarView;

struct OpsConfig {
    QString root;                 // MAIN_APP
    QString host = "127.0.0.1";
    quint16 feed_port = 5310, gate_port = 5812, sub_port = 5803;
    QString core_log, conf, runall;
};

class OpsWindow : public QWidget {
public:
    explicit OpsWindow(const OpsConfig& cfg, QWidget* p = nullptr);
    ~OpsWindow() override;
    // test / automation: the same code paths as the buttons
    void action(const QStringList& w);

private:
    struct LaneView {                // one v6 FPGA lane 0..3 as the core feed reports it
        QString name, port;
        QStringList bands;
        bool plan = false;
        QString band;
        double cf = 0, peak = NAN, floor = NAN, span = NAN;
        bool active = false, power_on = false;
        qint64 look_ms = 0;
        double gain = NAN, plan_gain = NAN;
        QString pin, hold;
        int disabled = -1;          // -1 unknown (no status yet / old core without DISABLE)
        bool off = false;           // --off: the radio sends no monitoring stream for this lane (core status "off")
        bool driven = false, following = false;   // --module-driven lane / its module is asking right now
        QString clients;
    };
    struct Module { QString label; int lane; QStringList procs; QString runall; };   // lane -1 = none

    void buildUi();
    void feedRead();
    void onFeedLine(const QJsonObject& o);
    void subRead();
    void gateRead();
    void pollLog(bool initial);
    void onLogLine(const QString& line, bool history);
    void pollProcs();
    void tick();
    void refreshLanes();
    void refreshHeader();
    void refreshGate();
    void refreshSettings();
    void loadSettings();
    bool saveSettings(QString* err);
    void applySettings();
    double rateOf(int i, QString* problem) const;   // lane i (0..3): the rate it delivers (lane BW / 2; raw: = BW) from the typed lane BW, NaN + why when not possible
    bool isRaw(int i) const;                        // lanes.conf laneL_raw = 1 (channelizer bypassed)
    void findSetupLine();
    void sendCtl(const QString& line);
    void gateCmd(const QString& cmd, const QString& why);
    void runAll(const QStringList& args, const QString& what);
    void event(const QString& text, const QString& color = QString());
    int selectedLane() const;     // -1 = none
    int selectedReq() const;

    OpsConfig cfg_;
    QTcpSocket feed_, gate_, sub_;
    QByteArray feed_buf_, gate_buf_, sub_buf_;
    QTimer reconnect_, tick_, gate_poll_, log_poll_, proc_poll_;
    std::array<LaneView, 4> lanes_;
    qint64 status_ms_ = 0;
    double uptime_ = NAN;
    qint64 overflows_ = -1;
    bool df_active_ = false;
    double df_cf_ = 0;
    // gate
    QJsonArray reqs_;
    qint64 gate_ms_ = 0;
    QMap<int, QString> req_state_;
    // DF run (from the core log) + answers (sub port)
    QString stage_ = "no DF step seen yet";
    qint64 stage_ms_ = 0;
    int answers_ = 0;
    int results_ = 0;
    // core log tail
    QFile log_;
    qint64 log_pos_ = 0;
    quint64 log_ino_ = 0;
    QByteArray log_part_;
    // processes
    std::vector<Module> mods_;
    QMap<QString, QList<int>> procs_;
    QMap<QString, QString> core_opts_;       // from the running mon_scheduler's command line
    bool core_running_ = false;
    // settings (config/lanes.conf)
    QMap<QString, QString> conf_;
    bool conf_ok_ = false;                    // the settings file was read (otherwise nothing is shown or saved)
    bool busy_ = false;                       // a restart-core is running
    bool updating_ = false;

    // widgets
    QLabel* header_;
    QTableWidget* lanetab_;
    QDoubleSpinBox* gain_;
    QComboBox* band_;
    QPushButton *gain_set_, *gain_auto_, *lock_, *unlock_, *on_, *off_;
    std::array<QCheckBox*, 4> en_{};
    std::array<QLineEdit*, 4> rate_{};          // typed: "20 MHz", "200 kHz", "2.5M", "500k", "1000000" (Hz)
    std::array<QLabel*, 4> rate_chk_{};
    std::array<QComboBox*, 4> sched_{};          // core plan / the module's own schedule (chN_schedule)
    std::array<double, 4> run_rate_{{NAN, NAN, NAN, NAN}};   // what the radio really streams (the core's [setup] line)
    std::array<QLabel*, 4> need_{}, run_{};
    QLabel* link_;
    QPushButton *save_, *apply_;
    QTableWidget* modtab_;
    QTableWidget* reqtab_;
    QLabel* gate_lbl_;
    QPushButton *approve_, *reject_, *end_;
    QLabel* stage_lbl_;
    QTableWidget* restab_;
    PolarView* polar_;
    QPlainTextEdit* log_view_;
    QCheckBox* show_det_;
};
