#include "ops_window.hpp"

#include "df_packets.hpp"
#include "polar.hpp"

#include <QApplication>
#include <QCheckBox>
#include <QComboBox>
#include <QDateTime>
#include <QDir>
#include <QDoubleSpinBox>
#include <QFileInfo>
#include <QFontDatabase>
#include <QGridLayout>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QJsonDocument>
#include <QLabel>
#include <QLineEdit>
#include <QMessageBox>
#include <QPlainTextEdit>
#include <QProcess>
#include <QPushButton>
#include <QRegularExpression>
#include <QSaveFile>
#include <QScrollBar>
#include <QSplitter>
#include <QTableWidget>
#include <QTextStream>
#include <QVBoxLayout>
#include <cmath>
#include <sys/stat.h>

namespace {
// indexed by the FPGA lane (docs/NAMING.md): 0 drone, 1 terrestrial + air/maritime, 2 radar, 3 cellular / IMSI
const char* NEED_TXT[4] = {"drone: >= 20 MHz", "terrestrial: 200 kHz; ADS-B: >= 2 MHz", "radar (no module)", "cellular: >= 20 MHz"};
const double NEED_HZ[4] = {20e6, 200e3, 0, 20e6};

qint64 now_ms() { return QDateTime::currentMSecsSinceEpoch(); }
QString age(qint64 ms) {
    if (ms <= 0) return "never";
    const double s = (now_ms() - ms) / 1000.0;
    return s < 60 ? QString::number(s, 'f', 1) + " s" : QString::number(s / 60, 'f', 1) + " min";
}
QString mhz(double hz) {
    if (!std::isfinite(hz) || hz <= 0) return "?";
    return hz >= 1e6 ? QString::number(hz / 1e6, 'f', hz == std::round(hz / 1e6) * 1e6 ? 0 : 3) + " MHz"
                     : QString::number(hz / 1e3, 'f', 0) + " kHz";
}
QString num(double v, int d = 1) { return std::isfinite(v) ? QString::number(v, 'f', d) : QString("—"); }
double jnum(const QJsonValue& v) { return v.isDouble() ? v.toDouble() : NAN; }
QTableWidgetItem* item(const QString& t, const QColor& bg = QColor()) {
    auto* it = new QTableWidgetItem(t);
    it->setFlags(it->flags() & ~Qt::ItemIsEditable);
    if (bg.isValid()) it->setBackground(bg);
    return it;
}
bool next_packet(QByteArray& buf, df::Packet* out) {
    if (buf.size() < int(df::kHeaderSize)) return false;
    const auto* p = reinterpret_cast<const uint8_t*>(buf.constData());
    df::Header h = df::decode_header(p, size_t(buf.size()));
    const size_t total = df::kHeaderSize + h.payload_len;
    if (size_t(buf.size()) < total) return false;
    *out = df::decode(p, total);
    buf.remove(0, int(total));
    return true;
}
// "20 MHz", "200 kHz", "2.5M", "500k", "1e6", "1000000" -> Hz. No unit = Hz. false if it is not a number with a known unit.
bool parse_rate(const QString& t, double* hz) {
    static const QRegularExpression re(R"(^\s*([0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*(hz|khz|k|mhz|m)?\s*$)",
                                       QRegularExpression::CaseInsensitiveOption);
    const auto m = re.match(t);
    if (!m.hasMatch()) return false;
    const QString u = m.captured(2).toLower();
    *hz = m.captured(1).toDouble() * (u.startsWith('k') ? 1e3 : u.startsWith('m') ? 1e6 : 1.0);
    return *hz > 0;
}
// MAIN_APP_V6, 2026-12-07 (user: no decimator / software channelizer on the host): the field is the LANE BANDWIDTH of the FPGA.
// Channelized lane: pfbquad channel 0 = BW / 2 goes to the core and the modules unchanged (lanes.conf laneL_rate = BW / 2), BW
// 100 kS/s .. 80 MS/s (TwinRX analog band). Raw (bypassed) lane: the DDC output itself, BW = rate = 100 MHz / N, N 4..1000.
// The same rule as run_all.sh; rx_channelize_v6 checks each lane BW against its 2 x 10 GbE budget when it starts.
QString v6_bw_problem(double bw, bool raw) {
    if (raw) {
        const double n = 100e6 / bw;
        if (std::fabs(n - std::round(n)) > 1e-6 || n < 3.5 || n > 1000.5)
            return "raw lane: must be 100 MHz / N, N 4..1000 (e.g. 20 MHz = N 5, 25 MHz = N 4)";
        return QString();
    }
    if (bw < 100e3) return "below 100 kHz (lane BW 100 kS/s .. 80 MS/s)";
    if (bw > 80e6) return "above 80 MHz (the TwinRX analog band; lane BW 100 kS/s .. 80 MS/s)";
    return QString();
}
const QColor RED(255, 205, 200), GREEN(205, 240, 205), ORANGE(255, 230, 190), GREY(225, 225, 225);
}  // namespace

OpsWindow::OpsWindow(const OpsConfig& cfg, QWidget* p) : QWidget(p), cfg_(cfg) {
    mods_ = {{"Drone", 0, {"rf_monitor_gui"}, "drone"},                      // lane (-1 = no lane)
             {"Terrestrial", 1, {"securecom_terr_"}, "terrestrial"},
             {"Terrestrial DF requests", 1, {"terr_df_request"}, "terr_df"},
             {"Air-Maritime", 1, {"securecom_air_b", "securecom_air_d"}, "air_maritime"},
             {"Cellular / IMSI", 3, {"list_monitor", "imsi_dashboard_"}, "cellular"},
             {"GNSS", -1, {"gnss_desktop"}, ""},
             {"AoA bridge", -1, {"aoa_bridge"}, ""},
             {"DF request gate", -1, {"df_gate"}, ""}};
    buildUi();
    loadSettings();

    connect(&feed_, &QTcpSocket::readyRead, this, [this] { feedRead(); });
    connect(&feed_, &QTcpSocket::connected, this, [this] { feed_buf_.clear(); event("core feed connected"); });
    connect(&feed_, &QTcpSocket::disconnected, this, [this] { event("core feed LOST", "#b00000"); });
    connect(&gate_, &QTcpSocket::readyRead, this, [this] { gateRead(); });
    connect(&gate_, &QTcpSocket::connected, this, [this] { gate_buf_.clear(); event("DF request gate connected"); });
    connect(&gate_, &QTcpSocket::disconnected, this, [this] { reqs_ = {}; event("DF request gate LOST", "#b00000"); });
    connect(&sub_, &QTcpSocket::readyRead, this, [this] { subRead(); });
    connect(&sub_, &QTcpSocket::connected, this, [this] { sub_buf_.clear(); event("DF results (sub port) connected"); });
    auto reconnect = [this] {
        if (feed_.state() == QAbstractSocket::UnconnectedState) feed_.connectToHost(cfg_.host, cfg_.feed_port);
        if (gate_.state() == QAbstractSocket::UnconnectedState) gate_.connectToHost(cfg_.host, cfg_.gate_port);
        if (sub_.state() == QAbstractSocket::UnconnectedState) sub_.connectToHost(cfg_.host, cfg_.sub_port);
    };
    connect(&reconnect_, &QTimer::timeout, this, reconnect);
    connect(&gate_poll_, &QTimer::timeout, this, [this] {
        if (gate_.state() == QAbstractSocket::ConnectedState) gate_.write("list\n");
    });
    connect(&log_poll_, &QTimer::timeout, this, [this] { pollLog(false); });
    connect(&proc_poll_, &QTimer::timeout, this, [this] { pollProcs(); });
    connect(&tick_, &QTimer::timeout, this, [this] { tick(); });
    reconnect_.start(2000);
    gate_poll_.start(1000);
    log_poll_.start(300);
    proc_poll_.start(2000);
    tick_.start(500);
    reconnect();
    findSetupLine();
    pollLog(true);
    pollProcs();
    tick();
}

// The sockets are members and die before the widgets and the other members: their 'disconnected' handlers must not run then
// (they write to members already destroyed - a heap corruption at quit, found by the offline test).
OpsWindow::~OpsWindow() {
    for (QTcpSocket* s : {&feed_, &gate_, &sub_}) {
        s->disconnect(this);
        s->abort();
    }
    for (QTimer* t : {&reconnect_, &tick_, &gate_poll_, &log_poll_, &proc_poll_}) t->stop();
}

// ------------------------------------------------------------------------------------------------------------------ UI
void OpsWindow::buildUi() {
    auto* root = new QVBoxLayout(this);
    root->setContentsMargins(6, 6, 6, 6);
    header_ = new QLabel;
    header_->setTextFormat(Qt::RichText);
    header_->setWordWrap(true);
    root->addWidget(header_);

    auto* split = new QSplitter(Qt::Horizontal);
    // ---------------- left: monitoring
    auto* left = new QWidget;
    auto* lv = new QVBoxLayout(left);
    lv->setContentsMargins(0, 0, 0, 0);
    auto* gch = new QGroupBox("Monitoring - lanes (live)");
    auto* gchl = new QVBoxLayout(gch);
    lanetab_ = new QTableWidget(4, 9);
    lanetab_->setHorizontalHeaderLabels({"Lane", "State", "Now scanning", "Level / floor dBFS", "Detection", "Last look",
                                       "Look span", "Gain dB / lock", "Modules on its buffer (sent / dropped)"});
    lanetab_->verticalHeader()->setVisible(false);
    lanetab_->setSelectionBehavior(QAbstractItemView::SelectRows);
    lanetab_->setSelectionMode(QAbstractItemView::SingleSelection);
    lanetab_->horizontalHeader()->setSectionResizeMode(QHeaderView::ResizeToContents);
    lanetab_->horizontalHeader()->setStretchLastSection(true);
    lanetab_->verticalHeader()->setDefaultSectionSize(lanetab_->fontMetrics().height() + 8);
    lanetab_->setMinimumHeight(lanetab_->horizontalHeader()->sizeHint().height() + 4 * (lanetab_->fontMetrics().height() + 8) +
                               lanetab_->horizontalScrollBar()->sizeHint().height() + 6);   // all 4 lanes, above the scrollbar
    gchl->addWidget(lanetab_);
    auto* ctl = new QHBoxLayout;
    on_ = new QPushButton("Enable lane");
    off_ = new QPushButton("Disable lane");
    gain_ = new QDoubleSpinBox;
    gain_->setRange(0, 90);
    gain_->setDecimals(1);
    gain_set_ = new QPushButton("Set gain");
    gain_auto_ = new QPushButton("Plan gain");
    band_ = new QComboBox;
    band_->setMinimumContentsLength(18);
    lock_ = new QPushButton("Lock band");
    unlock_ = new QPushButton("Unlock");
    ctl->addWidget(new QLabel("Selected lane:"));
    for (QWidget* w : std::initializer_list<QWidget*>{on_, off_, new QLabel("gain"), gain_, gain_set_, gain_auto_, band_, lock_, unlock_}) ctl->addWidget(w);
    ctl->addStretch(1);
    gchl->addLayout(ctl);
    lv->addWidget(gch, 3);
    connect(on_, &QPushButton::clicked, this, [this] { if (int c = selectedLane(); c >= 0) action({"enable", QString::number(c)}); });
    connect(off_, &QPushButton::clicked, this, [this] { if (int c = selectedLane(); c >= 0) action({"disable", QString::number(c)}); });
    connect(gain_set_, &QPushButton::clicked, this, [this] { if (int c = selectedLane(); c >= 0) action({"gain", QString::number(c), QString::number(gain_->value())}); });
    connect(gain_auto_, &QPushButton::clicked, this, [this] { if (int c = selectedLane(); c >= 0) action({"gain", QString::number(c), "AUTO"}); });
    connect(lock_, &QPushButton::clicked, this, [this] { if (int c = selectedLane(); c >= 0) action({"lock", QString::number(c), band_->currentText()}); });
    connect(unlock_, &QPushButton::clicked, this, [this] { if (int c = selectedLane(); c >= 0) action({"unlock", QString::number(c)}); });
    connect(lanetab_, &QTableWidget::itemSelectionChanged, this, [this] {
        const int c = selectedLane();
        band_->clear();
        if (c >= 0) {
            band_->addItems(lanes_[size_t(c)].bands);
            if (std::isfinite(lanes_[size_t(c)].gain)) gain_->setValue(lanes_[size_t(c)].gain);
        }
        refreshLanes();
    });

    // bandwidth / lane settings
    auto* gs = new QGroupBox("Lane bandwidth (FPGA) + lanes at the core start (config/lanes.conf; no host DSP: the modules get the FPGA samples unchanged)");
    auto* gsl = new QGridLayout(gs);
    gsl->addWidget(new QLabel("<b>Lane</b>"), 0, 0);
    gsl->addWidget(new QLabel("<b>On at start</b>"), 0, 1);
    gsl->addWidget(new QLabel("<b>Lane BW, FPGA (type kHz / MHz)</b>"), 0, 2);
    gsl->addWidget(new QLabel("<b>Radio check</b>"), 0, 3);
    gsl->addWidget(new QLabel("<b>Module need</b>"), 0, 4);
    gsl->addWidget(new QLabel("<b>Radio streams now</b>"), 0, 5);
    gsl->addWidget(new QLabel("<b>Schedule</b>"), 0, 6);
    for (int i = 0; i < 4; i++) {
        gsl->addWidget(new QLabel(QString("Lane %1").arg(i)), i + 1, 0);
        en_[i] = new QCheckBox;
        rate_[i] = new QLineEdit;
        rate_[i]->setPlaceholderText("e.g. 80 MHz or 800 kHz");
        rate_[i]->setMaximumWidth(150);
        rate_chk_[i] = new QLabel;
        need_[i] = new QLabel(NEED_TXT[i]);
        run_[i] = new QLabel("—");
        // 2026-12-04 (user: UI sizes): these texts wrap instead of setting the window's minimum width (unwrapped, this grid
        // alone was ~1,600 px wide and the DF column on the right ran off a 1920 px screen)
        for (QLabel* l : {rate_chk_[i], need_[i], run_[i]}) {
            l->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Preferred);
            l->setWordWrap(true);             // after the policy: setSizePolicy() would drop the height-for-width flag
            // room for 2 lines: the splitters around this group drop the labels' height-for-width, so the window's minimum
            // would otherwise count one line and a wrapped second line was cut off
            l->setMinimumHeight(2 * l->fontMetrics().height() + 2);
        }
        if (i == 1) need_[i]->setMinimumHeight(3 * need_[i]->fontMetrics().height() + 2);   // + the ADS-B note
        gsl->addWidget(en_[i], i + 1, 1);
        gsl->addWidget(rate_[i], i + 1, 2);
        gsl->addWidget(rate_chk_[i], i + 1, 3);
        gsl->addWidget(need_[i], i + 1, 4);
        gsl->addWidget(run_[i], i + 1, 5);
        sched_[i] = new QComboBox;
        sched_[i]->addItem("core plan", "core");
        sched_[i]->addItem("the module's own", "module");
        gsl->addWidget(sched_[i], i + 1, 6);
        connect(en_[i], &QCheckBox::toggled, this, [this] { if (!updating_) refreshSettings(); });
        connect(rate_[i], &QLineEdit::textChanged, this, [this] { if (!updating_) refreshSettings(); });
    }
    link_ = new QLabel;
    link_->setWordWrap(true);
    link_->setMinimumHeight(3 * link_->fontMetrics().height() + 2);   // 3 lines (see the labels above)
    save_ = new QPushButton("Save");
    apply_ = new QPushButton("Save + restart core");
    auto* sb = new QHBoxLayout;
    sb->addWidget(link_, 1);
    sb->addWidget(save_);
    sb->addWidget(apply_);
    gsl->addLayout(sb, 5, 0, 1, 7);
    gsl->setColumnStretch(3, 2);
    gsl->setColumnStretch(4, 3);
    gsl->setColumnStretch(5, 2);
    lv->addWidget(gs, 0);
    connect(save_, &QPushButton::clicked, this, [this] { action({"save"}); });
    connect(apply_, &QPushButton::clicked, this, [this] { applySettings(); });

    // modules
    auto* gm = new QGroupBox("Modules (processes)");
    auto* gml = new QVBoxLayout(gm);
    modtab_ = new QTableWidget(int(mods_.size()), 4);
    modtab_->setHorizontalHeaderLabels({"Module", "Lane", "Process", "Switch"});
    modtab_->verticalHeader()->setVisible(false);
    modtab_->horizontalHeader()->setSectionResizeMode(QHeaderView::ResizeToContents);
    modtab_->horizontalHeader()->setStretchLastSection(true);
    for (int r = 0; r < int(mods_.size()); r++) {
        const Module& m = mods_[size_t(r)];
        modtab_->setItem(r, 0, item(m.label));
        modtab_->setItem(r, 1, item(m.lane >= 0 ? QString("lane %1").arg(m.lane) : QString("—")));
        if (!m.runall.isEmpty()) {
            auto* w = new QWidget;
            auto* h = new QHBoxLayout(w);
            h->setContentsMargins(2, 0, 2, 0);
            auto* a = new QPushButton("Start");
            auto* b = new QPushButton("Stop");
            a->setMaximumWidth(80);
            b->setMaximumWidth(80);
            h->addWidget(a);
            h->addWidget(b);
            h->addStretch(1);
            connect(a, &QPushButton::clicked, this, [this, m] { action({"module", m.runall, "start"}); });
            connect(b, &QPushButton::clicked, this, [this, m] { action({"module", m.runall, "stop"}); });
            modtab_->setCellWidget(r, 3, w);
        } else {
            modtab_->setItem(r, 3, item("(started with the application)"));
        }
    }
    modtab_->resizeRowsToContents();
    modtab_->setMinimumHeight(modtab_->horizontalHeader()->sizeHint().height() + 4 * (modtab_->rowCount() ? modtab_->rowHeight(0) : 30) + 4);
    gml->addWidget(modtab_);
    lv->addWidget(gm, 2);
    split->addWidget(left);

    // ---------------- right: DF
    auto* right = new QWidget;
    auto* rv = new QVBoxLayout(right);
    rv->setContentsMargins(0, 0, 0, 0);
    auto* gr = new QGroupBox("DF requests - nothing switches to DF before Approve");
    auto* grl = new QVBoxLayout(gr);
    gate_lbl_ = new QLabel;
    gate_lbl_->setWordWrap(true);
    grl->addWidget(gate_lbl_);
    reqtab_ = new QTableWidget(0, 8);
    reqtab_->setHorizontalHeaderLabels({"#", "State", "From", "CF MHz", "Answers", "AZ", "EL", "Repeats"});
    reqtab_->verticalHeader()->setVisible(false);
    reqtab_->setSelectionBehavior(QAbstractItemView::SelectRows);
    reqtab_->setSelectionMode(QAbstractItemView::SingleSelection);
    reqtab_->horizontalHeader()->setSectionResizeMode(QHeaderView::ResizeToContents);
    reqtab_->horizontalHeader()->setStretchLastSection(true);
    reqtab_->setMinimumHeight(110);
    grl->addWidget(reqtab_);
    auto* rb = new QHBoxLayout;
    approve_ = new QPushButton("APPROVE: switch to DF");
    reject_ = new QPushButton("Reject");
    end_ = new QPushButton("End DF");
    QFont bf = approve_->font();
    bf.setBold(true);
    approve_->setFont(bf);
    rb->addWidget(approve_);
    rb->addWidget(reject_);
    rb->addWidget(end_);
    rb->addStretch(1);
    grl->addLayout(rb);
    rv->addWidget(gr, 2);
    connect(approve_, &QPushButton::clicked, this, [this] { if (int id = selectedReq()) action({"approve", QString::number(id)}); });
    connect(reject_, &QPushButton::clicked, this, [this] { if (int id = selectedReq()) action({"reject", QString::number(id)}); });
    connect(end_, &QPushButton::clicked, this, [this] { if (int id = selectedReq()) action({"end", QString::number(id)}); });
    connect(reqtab_, &QTableWidget::itemSelectionChanged, this, [this] { refreshGate(); });

    auto* gd = new QGroupBox("DF run (DF plan steps, from the core) + AoA answers");
    auto* gdl = new QGridLayout(gd);
    stage_lbl_ = new QLabel;
    stage_lbl_->setTextFormat(Qt::RichText);
    stage_lbl_->setWordWrap(true);
    gdl->addWidget(stage_lbl_, 0, 0, 1, 2);
    polar_ = new PolarView;
    gdl->addWidget(polar_, 1, 0);
    restab_ = new QTableWidget(0, 6);
    restab_->setHorizontalHeaderLabels({"Time", "Source", "AZ deg", "EL deg", "CF MHz", "req"});
    restab_->verticalHeader()->setVisible(false);
    restab_->horizontalHeader()->setSectionResizeMode(QHeaderView::ResizeToContents);
    restab_->horizontalHeader()->setStretchLastSection(true);
    gdl->addWidget(restab_, 1, 1);
    gdl->setColumnStretch(0, 2);
    gdl->setColumnStretch(1, 3);
    rv->addWidget(gd, 3);
    split->addWidget(right);
    split->setStretchFactor(0, 3);
    split->setStretchFactor(1, 2);
    split->setSizes({1100, 560});

    auto* vsplit = new QSplitter(Qt::Vertical);
    vsplit->addWidget(split);
    auto* gl = new QGroupBox("Event log (core control, DF steps, requests, actions)");
    auto* gll = new QVBoxLayout(gl);
    show_det_ = new QCheckBox("also show every detection ([ACTIVE] lines)");
    gll->addWidget(show_det_);
    log_view_ = new QPlainTextEdit;
    log_view_->setReadOnly(true);
    log_view_->setMaximumBlockCount(3000);
    log_view_->setFont(QFontDatabase::systemFont(QFontDatabase::FixedFont));
    gll->addWidget(log_view_);
    vsplit->addWidget(gl);
    vsplit->setStretchFactor(0, 4);
    vsplit->setStretchFactor(1, 1);
    root->addWidget(vsplit, 1);
}

int OpsWindow::selectedLane() const {                 // the selected row = the lane 0..3; -1 = none
    const auto rows = lanetab_->selectionModel()->selectedRows();
    return rows.isEmpty() ? -1 : rows.first().row();
}

int OpsWindow::selectedReq() const {
    const auto rows = reqtab_->selectionModel()->selectedRows();
    if (rows.isEmpty() || !reqtab_->item(rows.first().row(), 0)) return 0;
    return reqtab_->item(rows.first().row(), 0)->text().toInt();
}

void OpsWindow::event(const QString& text, const QString& color) {
    const QString t = QDateTime::currentDateTime().toString("HH:mm:ss") + "  " + text;
    static const bool echo = qEnvironmentVariableIsSet("OPS_ECHO");     // tests read the event log on stdout
    if (echo) { printf("EVENT %s\n", qPrintable(t)); fflush(stdout); }
    if (color.isEmpty()) log_view_->appendPlainText(t);
    else log_view_->appendHtml(QString("<span style='color:%1'>%2</span>").arg(color, t.toHtmlEscaped()));
}

// ------------------------------------------------------------------------------------------------------------- actions
void OpsWindow::action(const QStringList& w) {
    if (w.isEmpty()) return;
    const QString a = w[0];
    auto lane_arg = [&](int i) { bool ok = false; const int c = w.size() > i ? w[i].toInt(&ok) : -1; return (ok && c >= 0 && c <= 3) ? c : -1; };   // lane 0..3, -1 = bad
    if (a == "enable" || a == "disable") {
        if (int c = lane_arg(1); c >= 0) {
            if (lanes_[size_t(c)].disabled < 0 && status_ms_) { event("the running core does not report lane on/off (old core?)", "#b00000"); return; }
            sendCtl(QString("%1 %2").arg(a.toUpper()).arg(c));
        }
    } else if (a == "gain" && w.size() == 3) {
        if (int c = lane_arg(1); c >= 0) sendCtl(QString("GAIN %1 %2").arg(c).arg(w[2]));
    } else if (a == "lock" && w.size() >= 3) {
        if (int c = lane_arg(1); c >= 0) sendCtl(QString("PIN %1 %2").arg(c).arg(w.mid(2).join(' ')));
    } else if (a == "unlock") {
        if (int c = lane_arg(1); c >= 0) sendCtl(QString("UNPIN %1").arg(c));
    } else if ((a == "approve" || a == "reject" || a == "end") && w.size() == 2) {
        gateCmd(a + " " + w[1], a);
    } else if ((a == "approve-first" || a == "reject-first") && !reqs_.isEmpty()) {
        for (const auto& v : reqs_) {
            const QJsonObject r = v.toObject();
            if (r["state"].toString() == "WAITING") { action({a.section('-', 0, 0), QString::number(r["id"].toInt())}); return; }
        }
        event("no WAITING request to " + a.section('-', 0, 0));
    } else if (a == "module" && w.size() == 3) {
        runAll({"module", w[1], w[2]}, QString("%1 %2").arg(w[1], w[2]));
    } else if (a == "set-rate" && w.size() >= 3) {
        if (int c = lane_arg(1); c >= 0) rate_[c]->setText(w.mid(2).join(' '));
    } else if (a == "set-on" && w.size() == 3) {
        if (int c = lane_arg(1); c >= 0) en_[c]->setChecked(w[2] == "1");
    } else if (a == "save") {
        QString err;
        if (saveSettings(&err)) event("settings saved to " + cfg_.conf + " (used at the next core start / restart)", "#006000");
        else event("settings NOT saved: " + err, "#b00000");
    } else if (a == "select-lane" && lane_arg(1) >= 0) {
        lanetab_->selectRow(lane_arg(1));
    } else {
        event("unknown action: " + w.join(' '), "#b00000");
    }
}

void OpsWindow::sendCtl(const QString& line) {
    if (feed_.state() != QAbstractSocket::ConnectedState) { event("NOT sent (core feed not connected): " + line, "#b00000"); return; }
    feed_.write((line + "\n").toUtf8());
    event("-> core: " + line + "   (the core's answer appears below as a [ctl] line)");
}

void OpsWindow::gateCmd(const QString& cmd, const QString& why) {
    if (gate_.state() != QAbstractSocket::ConnectedState) { event("NOT sent (DF request gate not running): " + cmd, "#b00000"); return; }
    gate_.write((cmd + "\n").toUtf8());
    event("-> gate: " + cmd + " (" + why + ")");
}

void OpsWindow::runAll(const QStringList& args, const QString& what) {
    auto* p = new QProcess(this);
    p->setProcessChannelMode(QProcess::MergedChannels);
    connect(p, &QProcess::readyRead, this, [this, p] {
        while (p->canReadLine()) event("run_all: " + QString::fromUtf8(p->readLine()).trimmed());
    });
    connect(p, QOverload<int, QProcess::ExitStatus>::of(&QProcess::finished), this, [this, p, what](int rc, QProcess::ExitStatus) {
        const QString rest = QString::fromUtf8(p->readAll()).trimmed();
        if (!rest.isEmpty()) for (const QString& l : rest.split('\n')) event("run_all: " + l);
        event(QString("%1: %2").arg(what, rc == 0 ? "done" : QString("FAILED (exit %1)").arg(rc)), rc == 0 ? "#006000" : "#b00000");
        if (what == "restart core") { busy_ = false; refreshSettings(); }
        p->deleteLater();
        pollProcs();
    });
    event("run_all.sh " + args.join(' ') + " ...");
    p->start(cfg_.runall, args);
}

// ------------------------------------------------------------------------------------------------------------- core feed
void OpsWindow::feedRead() {
    feed_buf_.append(feed_.readAll());
    int nl;
    while ((nl = feed_buf_.indexOf('\n')) >= 0) {
        const QByteArray line = feed_buf_.left(nl);
        feed_buf_.remove(0, nl + 1);
        const QJsonDocument d = QJsonDocument::fromJson(line);
        if (d.isObject()) onFeedLine(d.object());
    }
}

void OpsWindow::onFeedLine(const QJsonObject& o) {
    const QString t = o["type"].toString();
    const int c = o["lane"].toInt(-1);                   // the FPGA lane 0..3 (feed protocol 2)
    if (t == "plan" && c >= 0 && c <= 3) {
        LaneView& h = lanes_[size_t(c)];
        h.name = o["name"].toString();
        h.port = o["port"].toString();
        h.bands.clear();
        for (const auto& b : o["bands"].toArray()) h.bands << b.toObject()["name"].toString();
        h.plan = true;
        if (selectedLane() == c && band_->count() == 0) band_->addItems(h.bands);
    } else if (t == "look" && c >= 0 && c <= 3) {
        LaneView& h = lanes_[size_t(c)];
        h.band = o["band"].toString();
        h.cf = jnum(o["cf"]);
        h.peak = jnum(o["peak"]);
        h.floor = jnum(o["floor"]);
        h.active = o["active"].toBool();
        h.power_on = o["power_on"].toBool();
        h.span = jnum(o["span_hz"]);
        h.look_ms = now_ms();
    } else if (t == "status") {
        status_ms_ = now_ms();
        uptime_ = jnum(o["uptime"]);
        overflows_ = qint64(jnum(o["overflows"]));
        const bool was = df_active_;
        df_active_ = o["df_active"].toBool();
        df_cf_ = jnum(o["df_cf"]);
        if (was != df_active_) event(df_active_ ? QString("MONITORING PAUSED: DF has the radio (%1 MHz)").arg(num(df_cf_ / 1e6, 6))
                                               : QString("MONITORING RESUMED"), df_active_ ? "#b06000" : "#006000");
        const QJsonArray g = o["gain"].toArray(), pg = o["plan_gain"].toArray(), pin = o["pin"].toArray(), hold = o["hold"].toArray();
        const QJsonValue dis = o["disabled"];
        const QJsonArray drv = o["module_driven"].toArray(), fol = o["following_module"].toArray(), offa = o["off"].toArray();
        for (int i = 0; i < 4; i++) {                    // status arrays are in lane order
            LaneView& h = lanes_[size_t(i)];
            h.gain = jnum(g.at(i));
            h.plan_gain = jnum(pg.at(i));
            h.pin = pin.at(i).toString();
            h.hold = hold.at(i).toString();
            const int nd = dis.isArray() ? (dis.toArray().at(i).toBool() ? 1 : 0) : -1;
            if (h.disabled >= 0 && nd >= 0 && nd != h.disabled)
                event(QString("lane %1 %2").arg(i).arg(nd ? "DISABLED: not monitored" : "ENABLED: monitored again"), nd ? "#b00000" : "#006000");
            h.disabled = nd;
            h.off = offa.at(i).toBool();
            const bool nf = fol.at(i).toBool();
            if (h.driven && nf != h.following && status_ms_)
                event(QString("lane %1 %2").arg(i).arg(nf ? "follows its module's own schedule" : "module silent: back to the core plan"), nf ? "#0050b0" : "#b06000");
            h.driven = drv.at(i).toBool();
            h.following = nf;
        }
    } else if (t == "modules" && c >= 0 && c <= 3) {
        QStringList s;
        for (const auto& v : o["clients"].toArray()) {
            const QJsonObject m = v.toObject();
            s << QString("%1 (%2 / %3)").arg(m["name"].toString()).arg(qint64(jnum(m["sent"]))).arg(qint64(jnum(m["drops"])));
        }
        lanes_[size_t(c)].clients = s.isEmpty() ? QString("none connected") : s.join(", ");
    }
}

// ------------------------------------------------------------------------------------------------------------- DF sub
void OpsWindow::subRead() {
    sub_buf_.append(sub_.readAll());
    try {
        df::Packet pk;
        while (next_packet(sub_buf_, &pk)) {
            const auto* m = std::get_if<df::P4>(&pk.body);
            if (!m) continue;
            ++results_;
            ++answers_;
            const qint64 t = now_ms();
            polar_->add(m->az_deg, m->el_deg, m->source_no, t);
            restab_->insertRow(0);
            restab_->setItem(0, 0, item(QDateTime::fromMSecsSinceEpoch(t).toString("HH:mm:ss")));
            restab_->setItem(0, 1, item(QString("S%1").arg(m->source_no)));
            restab_->setItem(0, 2, item(num(m->az_deg)));
            restab_->setItem(0, 3, item(num(m->el_deg)));
            restab_->setItem(0, 4, item(QString::number(m->cf_hz / 1e6, 'f', 6)));
            restab_->setItem(0, 5, item(QString::number(pk.hdr.req_id)));
            while (restab_->rowCount() > 200) restab_->removeRow(restab_->rowCount() - 1);
        }
    } catch (const df::PacketError& e) {
        event(QString("bad packet on the DF sub port: %1 - reconnecting").arg(e.what()), "#b00000");
        sub_.abort();
        sub_buf_.clear();
    }
}

// ------------------------------------------------------------------------------------------------------------- gate
void OpsWindow::gateRead() {
    gate_buf_.append(gate_.readAll());
    int nl;
    while ((nl = gate_buf_.indexOf('\n')) >= 0) {
        const QJsonDocument d = QJsonDocument::fromJson(gate_buf_.left(nl));
        gate_buf_.remove(0, nl + 1);
        if (!d.isObject()) continue;
        const QJsonObject o = d.object();
        if (o.contains("requests")) {
            gate_ms_ = now_ms();
            reqs_ = o["requests"].toArray();
            for (const auto& v : reqs_) {
                const QJsonObject r = v.toObject();
                const int id = r["id"].toInt();
                const QString st = r["state"].toString();
                if (req_state_.value(id) != st) {
                    const bool fresh = !req_state_.contains(id);
                    event(QString("request #%1 from %2, %3 MHz: %4").arg(id).arg(r["from"].toString())
                              .arg(QString::number(r["cf_hz"].toDouble() / 1e6, 'f', 4)).arg(st),
                          st == "WAITING" ? "#b06000" : st == "DF RUNNING" ? "#0050b0" : QString());
                    if (fresh && st == "WAITING") QApplication::beep();
                    req_state_[id] = st;
                }
            }
            refreshGate();
        } else if (o.contains("error") || o.contains("id")) {
            event(QString("gate answer: %1").arg(QString::fromUtf8(QJsonDocument(o).toJson(QJsonDocument::Compact))),
                  o["ok"].toBool() ? "#006000" : "#b00000");
        }
    }
}

void OpsWindow::refreshGate() {
    const bool on = gate_.state() == QAbstractSocket::ConnectedState;
    int waiting = 0;
    const int keep = selectedReq();
    reqtab_->setRowCount(reqs_.size());
    for (int i = 0; i < reqs_.size(); i++) {
        const QJsonObject r = reqs_[reqs_.size() - 1 - i].toObject();     // newest first
        const QString st = r["state"].toString();
        if (st == "WAITING") ++waiting;
        const QColor bg = st == "WAITING" ? ORANGE : st == "DF RUNNING" || st == "CONNECTING" ? QColor(205, 225, 255)
                        : st == "DONE" ? GREEN : QColor();
        reqtab_->setItem(i, 0, item(QString::number(r["id"].toInt()), bg));
        reqtab_->setItem(i, 1, item(st, bg));
        reqtab_->setItem(i, 2, item(r["from"].toString(), bg));
        reqtab_->setItem(i, 3, item(QString::number(r["cf_hz"].toDouble() / 1e6, 'f', 6), bg));
        reqtab_->setItem(i, 4, item(QString::number(r["answers"].toInt()), bg));
        reqtab_->setItem(i, 5, item(num(jnum(r["az"])), bg));
        reqtab_->setItem(i, 6, item(num(jnum(r["el"])), bg));
        reqtab_->setItem(i, 7, item(QString::number(r["requests"].toInt()), bg));
        if (r["id"].toInt() == keep) reqtab_->selectRow(i);
    }
    gate_lbl_->setText(!on ? "<b style='color:#b00000'>DF request gate NOT running: no request can be approved</b>"
                           : waiting ? QString("<b style='color:#b06000'>%1 request(s) WAITING for your Approve</b>").arg(waiting)
                                     : QString("gate running, no request waiting (list %1 old)").arg(age(gate_ms_)));
    QString st;
    for (const auto& v : reqs_) if (v.toObject()["id"].toInt() == selectedReq()) st = v.toObject()["state"].toString();
    approve_->setEnabled(on && st == "WAITING");
    reject_->setEnabled(on && st == "WAITING");
    end_->setEnabled(on && (st == "DF RUNNING" || st == "CONNECTING"));
}

// ------------------------------------------------------------------------------------------------------------- core log
// The rates the lanes deliver are printed once per core start ("[v6] lane L (...): ... delivered R MS/s"), near the top of a long
// log that the follower below reads only the last 256 kB of: find them (2026-12-04: this still looked for the v5 "[setup] Single
// USRP" line, so "Radio streams now" always said "?").
void OpsWindow::findSetupLine() {
    QFile f(cfg_.core_log);
    if (!f.open(QIODevice::ReadOnly)) return;
    while (!f.atEnd()) {
        const QByteArray l = f.readLine();
        if (l.startsWith("[v6] lane ")) onLogLine(QString::fromUtf8(l).trimmed(), true);   // the last one per lane wins
    }
}

void OpsWindow::pollLog(bool initial) {
    struct stat sb {};
    if (::stat(cfg_.core_log.toLocal8Bit().constData(), &sb) != 0) {
        if (log_.isOpen()) { log_.close(); event("core log gone: " + cfg_.core_log, "#b00000"); }
        return;
    }
    if (!log_.isOpen() || quint64(sb.st_ino) != log_ino_ || sb.st_size < log_pos_) {   // new core run (the log was moved / restarted)
        if (log_.isOpen()) { log_.close(); event("new core log (core restarted)"); }
        log_.setFileName(cfg_.core_log);
        if (!log_.open(QIODevice::ReadOnly)) return;
        log_ino_ = quint64(sb.st_ino);
        log_pos_ = initial ? std::max<qint64>(0, sb.st_size - 256 * 1024) : 0;
        log_part_.clear();
        if (initial && log_pos_ > 0) {       // start at a line
            log_.seek(log_pos_);
            log_.readLine();
            log_pos_ = log_.pos();
        }
    }
    if (sb.st_size <= log_pos_) return;
    log_.seek(log_pos_);
    QByteArray d = log_.read(std::min<qint64>(sb.st_size - log_pos_, 4 * 1024 * 1024));
    log_pos_ += d.size();
    log_part_.append(d);
    int nl;
    while ((nl = log_part_.indexOf('\n')) >= 0) {
        const QString line = QString::fromUtf8(log_part_.left(nl)).trimmed();
        log_part_.remove(0, nl + 1);
        if (!line.isEmpty()) onLogLine(line, initial);
    }
}

void OpsWindow::onLogLine(const QString& line, bool history) {
    static const QRegularExpression re_req(R"(step 1: module request req_id=(\d+) CF ([\d.]+) MHz.* from (\S+))"),
        re_scan(R"(cycle (\d+) frame (\d+)/(\d+) req_id=(\d+): P1 -> radio\s+CF ([\d.]+) MHz)"),
        re_p3(R"(req_id=(\d+) P3 from AoA: CF ([\d.]+) MHz, (\d+) source)"),
        re_track(R"(cycle (\d+) track round (\d+))"),
        re_ans(R"(req_id=(\d+) P4 S(\d+) from AoA: AZ (\S+), EL (\S+))"),
        re_fin(R"(req_id=(\d+) finished: (.*))"),
        re_end(R"(cycle (\d+) end: (.*))");
    QRegularExpressionMatch m;
    QString st;
    {   // V6Radio: "[v6] lane 0 (A/RX1): lane BW 80.000 MS/s, channel 0 at 40.000 MS/s, delivered 20.000 MS/s" = what the lane really
        // delivers (before 2026-12-03 the UhdRadio line "[setup] Single USRP ... CH1 20000000 (A/RX1), ..." was read here)
        static const QRegularExpression re_rate(R"(^\[v6\] lane (\d) \(.*delivered ([0-9.]+) MS/s)");
        const auto r = re_rate.match(line);
        if (r.hasMatch()) { const int c = r.captured(1).toInt(); if (c >= 0 && c <= 3) run_rate_[size_t(c)] = r.captured(2).toDouble() * 1e6; }
    }
    if ((m = re_req.match(line)).hasMatch()) st = QString("request req_id %1 from %2, CF %3 MHz: starting").arg(m.captured(1), m.captured(3), m.captured(2));
    else if ((m = re_scan.match(line)).hasMatch()) st = QString("<b>SCAN</b> frame %1/%2 at %3 MHz (req_id %4)").arg(m.captured(2), m.captured(3), m.captured(5), m.captured(4));
    else if (line.contains("scan period done")) st = "scan done: waiting for the AoA's P3 (number of sources)";
    else if ((m = re_p3.match(line)).hasMatch()) st = QString("<b>P3: %1 source(s)</b> at %2 MHz: tracking starts").arg(m.captured(3), m.captured(2));
    else if ((m = re_track.match(line)).hasMatch()) st = QString("<b>TRACK</b> round %1 (cycle %2)").arg(m.captured(2), m.captured(1));
    else if (line.contains("NO SIGNAL")) st = "<b style='color:#b06000'>track look: NO SIGNAL</b> (a miss)";
    else if ((m = re_fin.match(line)).hasMatch()) st = QString("request req_id %1 FINISHED: %2").arg(m.captured(1), m.captured(2).toHtmlEscaped());
    else if ((m = re_end.match(line)).hasMatch()) st = QString("cycle %1 end: %2").arg(m.captured(1), m.captured(2).toHtmlEscaped());
    else if (line.contains("MONITORING RESUMED")) st = "<b style='color:#006000'>back to MONITORING</b>";
    else if (line.contains("MONITORING PAUSED")) st = "<b style='color:#b06000'>MONITORING PAUSED</b>: DF has the radio";
    if (!st.isEmpty()) { stage_ = st; stage_ms_ = history ? 0 : now_ms(); }

    // which lines go to the event log
    const bool df = line.contains("[df]");
    bool show = false;
    if (df) show = !QRegularExpression(R"(step (3|4|7|8|9|11|12):)").match(line).hasMatch();
    else if (line.contains("[ACTIVE]")) show = show_det_->isChecked();
    else show = line.contains("[ctl]") || line.contains("[pin]") || line.contains("[hold]") || line.contains("[plan]") ||
                line.contains("[server]") || line.contains("[bw]") || line.contains("[watchdog]") || line.contains("fatal") ||
                line.contains("ERROR");
    if (!show || history) return;
    const bool bad = line.contains("fatal") || line.contains("ERROR") || line.contains("DISABLED") || line.contains("lost") ||
                     line.contains("NO SIGNAL");
    event("core: " + line, bad ? "#b00000" : df ? "#0050b0" : QString());
}

// ------------------------------------------------------------------------------------------------------------- processes
void OpsWindow::pollProcs() {
    procs_.clear();
    core_opts_.clear();
    core_running_ = false;
    const QStringList pids = QDir("/proc").entryList(QDir::Dirs | QDir::NoDotAndDotDot);
    for (const QString& pid : pids) {
        bool ok = false;
        const int n = pid.toInt(&ok);
        if (!ok) continue;
        QFile f("/proc/" + pid + "/comm");
        if (!f.open(QIODevice::ReadOnly)) continue;
        const QString comm = QString::fromUtf8(f.readAll()).trimmed();
        procs_[comm] << n;
        if (comm == "mon_scheduler") {
            core_running_ = true;
            QFile c("/proc/" + pid + "/cmdline");
            if (c.open(QIODevice::ReadOnly)) {
                const QList<QByteArray> a = c.readAll().split('\0');
                for (int i = 0; i + 1 < a.size(); i++) {
                    const QString k = QString::fromUtf8(a[i]);
                    if (k == "--disable") core_opts_["disable" + QString::fromUtf8(a[i + 1])] = "1";
                    else if (k == "--off") core_opts_["off" + QString::fromUtf8(a[i + 1])] = "1";
                    else if (k.startsWith("--lane") && k.endsWith("-rate")) core_opts_[k.mid(2)] = QString::fromUtf8(a[i + 1]);
                }
            }
        }
    }
    for (int r = 0; r < int(mods_.size()); r++) {
        QStringList on, off;
        for (const QString& p : mods_[size_t(r)].procs) (procs_.contains(p) ? on : off) << p;
        const bool all = off.isEmpty(), none = on.isEmpty();
        modtab_->setItem(r, 2, item(all ? "running" : none ? "STOPPED" : "partly: missing " + off.join(", "),
                                    all ? GREEN : none ? RED : ORANGE));
    }
    refreshSettings();
}

// ------------------------------------------------------------------------------------------------------------- settings
void OpsWindow::loadSettings() {
    conf_.clear();
    QFile f(cfg_.conf);
    conf_ok_ = f.open(QIODevice::ReadOnly | QIODevice::Text);
    if (conf_ok_) {
        QTextStream in(&f);
        while (!in.atEnd()) {
            const QString l = in.readLine().trimmed();
            if (l.isEmpty() || l.startsWith('#') || !l.contains('=')) continue;
            conf_[l.section('=', 0, 0).trimmed()] = l.section('=', 1).trimmed();
        }
    }
    updating_ = true;
    for (int i = 0; i < 4; i++) {
        en_[i]->setChecked(conf_.value(QString("lane%1_enabled").arg(i), "1") != "0");
        const double r = conf_.value(QString("lane%1_rate").arg(i), "0").toDouble();
        rate_[i]->setText(r > 0 ? mhz(isRaw(i) ? r : 2 * r) : QString());      // shown as the lane BW (raw lane: = rate)
        sched_[i]->setCurrentIndex(conf_.value(QString("lane%1_schedule").arg(i), "core") == "module" ? 1 : 0);
    }
    updating_ = false;
    refreshSettings();
}

bool OpsWindow::isRaw(int i) const { return conf_.value(QString("lane%1_raw").arg(i), "0") == "1"; }

// the rate the lane delivers to the core and its modules (= lanes.conf laneL_rate) from the lane BW typed in the field
double OpsWindow::rateOf(int i, QString* problem) const {
    double bw = 0;
    if (!parse_rate(rate_[i]->text(), &bw)) { *problem = "type a bandwidth, e.g. 80 MHz or 800 kHz"; return NAN; }
    const QString p = v6_bw_problem(bw, isRaw(i));
    *problem = p;
    return p.isEmpty() ? (isRaw(i) ? bw : bw / 2) : NAN;
}

bool OpsWindow::saveSettings(QString* err) {
    for (int i = 0; i < 4; i++) {
        QString p;
        if (!std::isfinite(rateOf(i, &p))) { *err = QString("lane %1: %2").arg(i).arg(p); return false; }   // run_all checks every lane, on or off
    }
    if (!conf_ok_) { *err = "cannot read " + cfg_.conf + " (the settings are not shown, so they are not written either)"; return false; }
    // keep the file's comments and unknown keys; rewrite the values
    QStringList out;
    QFile f(cfg_.conf);
    if (f.open(QIODevice::ReadOnly | QIODevice::Text)) out = QString::fromUtf8(f.readAll()).split('\n');
    f.close();
    QMap<QString, QString> v;
    for (int i = 0; i < 4; i++) {
        v[QString("lane%1_enabled").arg(i)] = en_[i]->isChecked() ? "1" : "0";
        v[QString("lane%1_schedule").arg(i)] = sched_[i]->currentData().toString();
        { QString p; const double r = rateOf(i, &p); if (std::isfinite(r)) v[QString("lane%1_rate").arg(i)] = QString::number(qint64(std::llround(r))); }
    }
    for (QString& l : out) {
        const QString k = l.section('=', 0, 0).trimmed();
        if (!l.trimmed().startsWith('#') && l.contains('=') && v.contains(k)) { l = k + "=" + v[k]; v.remove(k); }
    }
    if (!out.isEmpty() && out.last().isEmpty()) out.removeLast();
    for (auto it = v.begin(); it != v.end(); ++it) out << it.key() + "=" + it.value();
    QSaveFile s(cfg_.conf);
    if (!s.open(QIODevice::WriteOnly | QIODevice::Text)) { *err = "cannot write " + cfg_.conf; return false; }
    s.write((out.join('\n') + "\n").toUtf8());
    if (!s.commit()) { *err = "cannot write " + cfg_.conf; return false; }
    loadSettings();
    return true;
}

void OpsWindow::refreshSettings() {
    double sum = 0;
    QStringList warn, bad;
    for (int i = 0; i < 4; i++) {
        QString prob;
        const double r = rateOf(i, &prob);
        if (!std::isfinite(r)) bad << QString("lane %1").arg(i);          // run_all checks every lane's rate, also an off lane's
        rate_chk_[i]->setText(!std::isfinite(r) ? QString("<b style='color:#b00000'>%1</b>").arg(prob.toHtmlEscaped())
                              : !en_[i]->isChecked() ? QString("OFF: no radio stream")
                                                     : QString("<span style='color:#006000'>OK: %1 %2 to the core + modules, unchanged</span>")
                                                           .arg(isRaw(i) ? "raw DDC" : "channel 0").arg(mhz(r)));
        sum += en_[i]->isChecked() ? (std::isfinite(r) ? r : 0.0) : 0.0;       // an off lane sends nothing over the link
        const bool low = en_[i]->isChecked() && std::isfinite(r) && r < NEED_HZ[i];
        const bool noAdsb = i == 1 && en_[i]->isChecked() && std::isfinite(r) && r >= NEED_HZ[i] && r < 2e6;
        need_[i]->setText(QString(NEED_TXT[i]) + (low ? "  <b style='color:#b00000'>TOO LOW: it will not work</b>"
                                                 : noAdsb ? "  <span style='color:#a05000'>(ADS-B: scanned, too low to decode)</span>" : ""));
        rate_[i]->setEnabled(!busy_);                                     // editable when off too: run_all needs a valid rate
        en_[i]->setEnabled(!busy_);
        if (!core_running_) run_[i]->setText("core not running");
        else {
            const bool dis = core_opts_.contains(QString("disable%1").arg(i));
            const bool isoff = core_opts_.contains(QString("off%1").arg(i)) || lanes_[size_t(i)].off;
            run_[i]->setText(isoff ? QString("OFF: no radio stream")
                                   : (std::isfinite(run_rate_[size_t(i)]) ? mhz(run_rate_[size_t(i)]) : QString("? (no [v6] lane line in the core log)")) +
                                     (dis ? "  (DISABLED at start)" : ""));
        }
        if (low) warn << QString("lane %1").arg(i);
    }
    for (int i = 0; i < 4; i++) { rate_[i]->setVisible(conf_ok_); en_[i]->setVisible(conf_ok_); }
    if (!conf_ok_) {
        link_->setText(QString("<b style='color:#b00000'>Cannot read %1: the settings are unknown, nothing can be saved.</b>").arg(cfg_.conf.toHtmlEscaped()));
        save_->setEnabled(false);
        apply_->setEnabled(false);
        return;
    }
    link_->setText(QString("IQ to the core: %1 in all (2 x 10 GbE; the USRP host checks each lane's bandwidth at start)%2. "
                           "A disabled lane is not read. On/off above is live; a new bandwidth needs a core restart: monitoring "
                           "stops ~30 s and the <b>DF phase calibration must be done again</b>.")
                       .arg(mhz(sum))
                       .arg(warn.isEmpty() ? QString() : QString("  <b style='color:#b00000'>%1 below the module's need</b>").arg(warn.join(", "))));
    if (!bad.isEmpty()) link_->setText(link_->text() + QString("  <b style='color:#b00000'>%1: not a rate the radio can make</b>").arg(bad.join(", ")));
    save_->setEnabled(bad.isEmpty() && !busy_);
    apply_->setEnabled(bad.isEmpty() && !busy_ && !df_active_);
    apply_->setToolTip(df_active_ ? "DF is running: end it first" : QString());
}

void OpsWindow::applySettings() {
    if (df_active_) { event("restart refused: DF is running (end the DF request first)", "#b00000"); return; }
    QString err;
    if (!saveSettings(&err)) { event("settings NOT saved: " + err, "#b00000"); return; }
    const auto b = QMessageBox::question(this, "Restart the core",
                                         "The core restarts with the new lane settings.\n\nMonitoring stops for ~30 s, the "
                                         "X310 is re-opened, and the DF phase calibration must be done again before DF answers "
                                         "can be trusted.\n\nRestart the core now?");
    if (b != QMessageBox::Yes) { event("restart cancelled (settings are saved; they apply at the next core start)"); return; }
    busy_ = true;
    refreshSettings();
    runAll({"restart-core"}, "restart core");
}

// ------------------------------------------------------------------------------------------------------------- refresh
void OpsWindow::tick() {
    refreshHeader();
    refreshLanes();
    refreshGate();
    stage_lbl_->setText(QString("Now: %1 &nbsp; <span style='color:gray'>(%2)</span><br>AoA answers received here: %3")
                            .arg(stage_, stage_ms_ ? age(stage_ms_) + " ago" : QString("from the log before this window opened"))
                            .arg(answers_));
}

void OpsWindow::refreshHeader() {
    const bool feed = feed_.state() == QAbstractSocket::ConnectedState;
    const double sage = status_ms_ ? (now_ms() - status_ms_) / 1000.0 : 1e9;
    QString core;
    if (!feed) core = QString("<b style='color:#b00000'>CORE: NO FEED</b> (127.0.0.1:%1 not reachable%2)")
                          .arg(cfg_.feed_port).arg(core_running_ ? ", process running" : ", core not running");
    else if (sage > 3) core = QString("<b style='color:#b00000'>CORE SILENT %1</b>").arg(age(status_ms_));
    else core = QString("<b style='color:#006000'>CORE OK</b> (status %1 ago, up %2 s, overflows %3)").arg(age(status_ms_)).arg(num(uptime_, 0)).arg(overflows_);
    const QString mode = df_active_ ? QString("<b style='color:#b06000'>MODE: DF ACTIVE</b> on %1 MHz (monitoring paused)").arg(num(df_cf_ / 1e6, 6))
                                    : QString("<b>MODE: MONITORING</b>");
    int waiting = 0;
    for (const auto& v : reqs_) waiting += v.toObject()["state"].toString() == "WAITING";
    const QString gate = gate_.state() != QAbstractSocket::ConnectedState ? QString("<b style='color:#b00000'>gate: not running</b>")
                       : waiting ? QString("<b style='color:#b06000'>%1 DF REQUEST(S) WAITING</b>").arg(waiting) : QString("gate: no request waiting");
    const QString res = sub_.state() == QAbstractSocket::ConnectedState ? QString("DF results: connected") : QString("<span style='color:#b00000'>DF results: not connected</span>");
    QStringList off;
    for (int i = 0; i < 4; i++) if (lanes_[size_t(i)].disabled == 1) off << QString("lane %1%2").arg(i).arg(lanes_[size_t(i)].off ? " (OFF)" : "");
    header_->setText(QString("%1 &nbsp;|&nbsp; %2 &nbsp;|&nbsp; %3 &nbsp;|&nbsp; %4%5")
                         .arg(core, mode, gate, res)
                         .arg(off.isEmpty() ? QString() : QString(" &nbsp;|&nbsp; <b style='color:#b00000'>NOT MONITORED: %1</b>").arg(off.join(", "))));
}

void OpsWindow::refreshLanes() {
    const bool fresh = status_ms_ && now_ms() - status_ms_ < 3000;
    for (int i = 0; i < 4; i++) {
        const LaneView& h = lanes_[size_t(i)];
        const bool dis = h.disabled == 1;
        const double la = h.look_ms ? (now_ms() - h.look_ms) / 1000.0 : 1e9;
        QColor bg = !fresh ? GREY : dis ? RED : df_active_ ? ORANGE : QColor();
        lanetab_->setItem(i, 0, item(QString("Lane %1 %2 %3").arg(i).arg(h.name.section(' ', 2)).arg(h.port), bg));
        QString st = !fresh ? "no data" : h.off ? "OFF (no radio stream)" : dis ? "DISABLED (not monitored)" : df_active_ ? "paused (DF)" : h.disabled < 0 ? "scanning (on/off unknown)"
                   : h.following ? "module's own schedule" : h.driven ? "core plan (module silent)" : "scanning (core plan)";
        lanetab_->setItem(i, 1, item(st, bg));
        lanetab_->setItem(i, 2, item(dis || !h.look_ms ? QString("—") : QString("%1  %2 MHz").arg(h.band).arg(num(h.cf / 1e6, 4)), bg));
        lanetab_->setItem(i, 3, item(h.look_ms ? QString("%1 / %2").arg(num(h.peak), num(h.floor)) : QString("—"), bg));
        lanetab_->setItem(i, 4, item(!h.look_ms ? QString("—") : h.active ? QString("ACTIVE") : h.power_on ? QString("power") : QString("quiet"),
                                   h.active && !dis ? GREEN : bg));
        lanetab_->setItem(i, 5, item(h.look_ms ? age(h.look_ms) + " ago" : QString("none yet"), la > 15 && fresh && !dis && !df_active_ ? ORANGE : bg));
        lanetab_->setItem(i, 6, item(mhz(h.span), bg));
        QString gl = QString("%1 (plan %2)").arg(num(h.gain), num(h.plan_gain, 0));
        if (!h.pin.isEmpty()) gl += "  LOCKED: " + h.pin;
        else if (!h.hold.isEmpty()) gl += "  held by a module: " + h.hold;
        lanetab_->setItem(i, 7, item(gl, bg));
        lanetab_->setItem(i, 8, item(h.clients.isEmpty() ? QString("—") : h.clients, bg));
    }
    const int c = selectedLane();
    const bool feed = feed_.state() == QAbstractSocket::ConnectedState;
    const bool known = c >= 0 && lanes_[size_t(c)].disabled >= 0;
    on_->setEnabled(feed && known && lanes_[size_t(c)].disabled == 1 && !lanes_[size_t(c)].off);   // an OFF lane has no stream: settings + restart
    off_->setEnabled(feed && known && lanes_[size_t(c)].disabled == 0);   // (an off lane is also disabled)
    for (QWidget* w : std::initializer_list<QWidget*>{gain_set_, gain_auto_, lock_, unlock_, band_, gain_}) w->setEnabled(feed && c);
}
