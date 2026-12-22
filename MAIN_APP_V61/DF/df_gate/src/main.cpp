// df_gate: the DF request queue between the modules and the DF scheduler (MAIN_APP 2026-11-30, D2 2026-12-11, DF plan 2026-12-21).
//
//   module (drone_df_req, gnss_df_req, imsi_df_req --df 127.0.0.1:5811) --ModuleRequest--> df_gate (this window) --> DF scheduler 5801
//   A request is released to the DF scheduler on one connection of its own (its ModuleRequest sent unchanged); the DF scheduler then
//   pauses monitoring and runs the DF / AoA cycles; its P4 answers (AZ / EL) are shown here and passed back to the module. Closing that
//   connection ends the request in the DF scheduler (it finishes a request whose connection closes).
//   If this program is not running, no module request reaches DF at all (fail-safe).
//
// DF plan 2026-12-21 (DF_design/plan_20261215/DF_PLAN.html, 2nd cuts/DF_BUILD_PLAN.html):
//   Groups: drone = the drone module (SRC 4); other = GNSS (1) + IMSI (7). Only these may ask (--allow 1,4,7); every other source is
//   REFUSED. Priority order (file, "order"): drone, gnss, imsi.
//   AUTOMATIC (mode = auto): the queue is checked after every `cycles` (5) DRONE CYCLES. The core counts the drone module's
//     cycle-done bytes ('C' on its lane 0 buffer) and shows them as "module_cycles" in its status (5310). At a check: nothing waiting
//     -> monitoring continues and the count restarts; requests waiting -> ONE DF RUN: up to `batch` (3) bands are released together,
//     in the priority order (drone, GNSS, IMSI by default), oldest first (the DF scheduler gathers them into one cycle). New requests wait for the next check:
//     a run in progress is never restarted or pre-empted. The run ends when the DF scheduler gives the radio back (no source left),
//     or on STOP: its rows are DONE / STOPPED, the count restarts, monitoring resumes.
//     If no drone cycle is reported for `no_cycle_s` (60 s; drone module not running, or one without the 'C' byte) the queue is checked
//     every `no_cycle_s` instead, so a request never waits for ever. `cycles = 0` = check at once (no cycle wait).
//   MANUAL (mode = manual): exactly as before - nothing goes to DF without the user's Approve; one request at a time.
//   Order and looks (set in the DF console, the gate window or the control port; saved in the priority file): the order decides
//     which waiting bands a run takes first, AND the DF scheduler's track order (one source group after the other); the looks are the
//     DF scheduler's looks in a row per round (drone sources 5, other sources 2). The gate sends both to the DF scheduler's status
//     port (--df-status, 5804: "order 4,1,7", "weights 5 2") when it connects, on every change, and again if the scheduler shows
//     other values (it restarted). Without the gate the scheduler uses its config file (drone bands first, track_weight_*).
//   Priority mode: default = every waiting band may go (in that order, with those looks). custom = only the
//     selected group (drone / other / all) and bands (all, or a list) are released; a running band that is deselected goes back to
//     WAITING. The band list for the choice is the requests received.
//   The user always wins: Approve = starts now (ends whatever runs, pinned); Hold = automatic mode leaves a waiting request alone
//   (Release undoes it); Reject; End (one row); STOP (the whole run, mode unchanged); "Back to MON" = end the run and switch to MANUAL.
//   A repeat of a waiting or running request (same source, CF within 1 MHz) only counts on that row.
//   Safety (no stuck "DF RUNNING"): a run whose DF never starts within `start_timeout_s` (30 s; e.g. no AoA connected) goes back to
//   WAITING (FAILED after 3 tries); a row whose scheduler connection closes (request refused, scheduler stopped) is FAILED at once; a
//   request whose module leaves before it was sent is never sent. Every automatic decision is logged with its reason.
//
// Options: --listen PORT [5811]  --df H:P [127.0.0.1:5801]  --core H:P [127.0.0.1:5310]  --allow 1,4,7 [1,4,7]  --control PORT [5812]
//          --df-status H:P|off [127.0.0.1:5804] (the DF scheduler's status port: order + looks go there)
//          --prio-file PATH [../config/df_priority.conf]  --expire S [300] (a WAITING request with no repeat for this long, counted in
//          monitoring time only, expires)  --drone-lane L [0] (the lane whose module_cycles are drone cycles)
// Control port (127.0.0.1 only, one command per line, one JSON answer line):
//   list | approve ID | reject ID | end ID | hold ID | release ID | pin ID | unpin ID | stop | tomon | mode auto|manual |
//   prio drone,gnss,imsi | looks D O (drone, other: 1..100) | cycles N | priority default|custom | custom group drone|other|all |
//   custom bands all|MHz,MHz,...
#include <QApplication>
#include <QDateTime>
#include <QFont>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QHostAddress>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QFile>
#include <QLabel>
#include <QListWidget>
#include <QPushButton>
#include <QTableWidget>
#include <QTcpServer>
#include <QTcpSocket>
#include <QTimer>
#include <QVBoxLayout>
#include <QWidget>

#include <algorithm>
#include <cmath>
#include <csignal>
#include <cstdio>
#include <cstring>
#include <map>
#include <memory>
#include <set>
#include <vector>

namespace {
constexpr uint16_t TYPE_MODULE_REQUEST = 0x01, TYPE_P4 = 0x14;
constexpr int SRC_DRONE = 4;
const char* const SRC_NAMES[] = {"scheduler", "gnss", "terrestrial", "AIRMARIN", "DRONE", "RA", "RADAR", "IMSI", "SATCOM"};   // df_packets.py
QString src_name(int s) { return s >= 0 && s < 9 ? QString(SRC_NAMES[s]) : QString("src %1").arg(s); }
// DF plan groups: drone = the drone module; other = everything else that may ask (GNSS, IMSI)
QString group_of(int src) { return src == SRC_DRONE ? "drone" : "other"; }
constexpr int MAX_START_TRIES = 3;          // a run whose DF never starts: back to WAITING, FAILED after this many tries

void say(const QString& s) {
    std::printf("%s %s\n", QDateTime::currentDateTime().toString("HH:mm:ss").toUtf8().constData(), s.toUtf8().constData());
    std::fflush(stdout);
}

// one DF packet out of a stream buffer: header "<4sHHIIQII" (32 bytes) + payload; false = need more bytes; bad = not DFPK
bool take_packet(QByteArray& buf, QByteArray& pkt, bool& bad) {
    bad = false;
    if (buf.size() < 32) return false;
    if (std::memcmp(buf.constData(), "DFPK", 4) != 0) { bad = true; buf.clear(); return false; }
    uint32_t plen;
    std::memcpy(&plen, buf.constData() + 24, 4);
    if (plen > (64u << 20)) { bad = true; buf.clear(); return false; }
    if ((uint32_t)buf.size() < 32 + plen) return false;
    pkt = buf.left(32 + (int)plen);
    buf.remove(0, 32 + (int)plen);
    return true;
}
uint16_t pkt_type(const QByteArray& p) { uint16_t t; std::memcpy(&t, p.constData() + 6, 2); return t; }

struct ModConn { int id; QTcpSocket* s; QByteArray buf; QString peer; };
struct Req {
    int id = 0, mod = 0, src = -1, count = 1, answers = 0;
    double cf = 0;
    QByteArray pkt;                              // the module's original ModuleRequest, sent unchanged on release
    QDateTime first, last;
    // WAITING, CONNECTING, DF RUNNING | DONE, STOPPED, ENDED, REJECTED, REFUSED, EXPIRED, MODULE GONE, DF UNREACHABLE, FAILED
    QString state;
    QString why;                                 // the reason of the last state change that needs one (FAILED, back to WAITING ...)
    QTcpSocket* up = nullptr;                    // our connection to the DF scheduler for this request (after its release)
    QByteArray ubuf;
    float az = NAN, el = NAN;
    bool held = false, pinned = false;           // held: automatic mode leaves it waiting; pinned: the user approved it
    int preempted = 0;                           // times it was sent back to WAITING (user Approve of another / deselected)
    int run = 0;                                 // the DF run it belongs to (0 = none)
    int start_tries = 0;                         // runs whose DF never started with this request in them
};
bool is_running(const Req& r) { return r.state == "DF RUNNING" || r.state == "CONNECTING"; }
bool is_open(const Req& r) { return r.state == "WAITING" || is_running(r); }

// source names in the priority file / control port (case-insensitive; "cellular" = IMSI); -1 = unknown
int src_of(const QString& n) {
    const QString l = n.trimmed().toLower();
    if (l == "cellular") return 7;
    bool num = false; const int v = l.toInt(&num); if (num) return v;
    for (int i = 0; i < 9; ++i) if (l == QString(SRC_NAMES[i]).toLower()) return i;
    return -1;
}

class Gate : public QWidget {
public:
    Gate(quint16 listen_port, QString df, QString core, std::set<int> allow, double expire_s, quint16 control_port, QString prio_file,
         int drone_lane, QString df_status)
        : df_(df), core_(core), sched_addr_(df_status), allow_(allow), expire_s_(expire_s), prio_file_(prio_file), drone_lane_(drone_lane) {
        last_check_at_ = last_cycle_at_ = QDateTime::currentDateTime();
        load_prio();
        setWindowTitle("DF request queue (MAIN_APP)");
        auto* lay = new QVBoxLayout(this);
        banner_ = new QLabel(this);
        QFont bf = banner_->font();
        bf.setPointSize(bf.pointSize() + 4);
        bf.setBold(true);
        banner_->setFont(bf);
        lay->addWidget(banner_);
        info_ = new QLabel(this);
        info_->setWordWrap(true);
        lay->addWidget(info_);
        {   // mode + priority list (highest first), changed live, saved at once
            auto* prow = new QHBoxLayout();
            mode_ = new QPushButton(this);
            mode_->setMinimumWidth(300);
            prio_list_ = new QListWidget(this);
            prio_list_->setFlow(QListView::LeftToRight);
            prio_list_->setMaximumHeight(40);
            up_ = new QPushButton("Priority up", this);
            down_ = new QPushButton("Priority down", this);
            prow->addWidget(mode_);
            prow->addWidget(new QLabel("Priority (highest first):", this));
            prow->addWidget(prio_list_, 1);
            prow->addWidget(up_);
            prow->addWidget(down_);
            lay->addLayout(prow);
            connect(mode_, &QPushButton::clicked, this, [this] { set_mode(!auto_, "the user (button)"); });
            connect(up_, &QPushButton::clicked, this, [this] { move_prio(-1); });
            connect(down_, &QPushButton::clicked, this, [this] { move_prio(+1); });
        }
        table_ = new QTableWidget(0, 12, this);
        table_->setHorizontalHeaderLabels({"#", "state", "from", "group", "priority", "CF (MHz)", "first", "last", "requests", "run",
                                           "AoA answers", "last AZ / EL"});
        table_->setSelectionBehavior(QAbstractItemView::SelectRows);
        table_->setSelectionMode(QAbstractItemView::SingleSelection);
        table_->setEditTriggers(QAbstractItemView::NoEditTriggers);
        table_->horizontalHeader()->setStretchLastSection(true);
        table_->verticalHeader()->setVisible(false);
        lay->addWidget(table_, 1);
        auto* row = new QHBoxLayout();
        approve_ = new QPushButton("Approve: switch to DF", this);
        reject_ = new QPushButton("Reject", this);
        end_ = new QPushButton("End DF of this request", this);
        clear_ = new QPushButton("Clear finished rows", this);
        hold_ = new QPushButton("Hold", this);
        pin_ = new QPushButton("Pin", this);
        stop_ = new QPushButton("STOP DF (back to MON)", this);
        tomon_ = new QPushButton("Back to MON (AUTO off)", this);
        // 2026-12-15 (HemP: Reject / Hold / Pin / End "not working"): the Approve / Hold / Pin texts follow the selection and
        // shifted the whole row ~95 px, so a click aimed at Reject landed on Hold (or on a disabled neighbour): widths fixed
        // to each button's longest text, the row never moves
        for (auto [b, texts] : std::initializer_list<std::pair<QPushButton*, QStringList>>{
                 {approve_, {"Approve #0000: switch to DF"}}, {reject_, {"Reject #0000"}}, {hold_, {"Release #0000"}},
                 {pin_, {"Unpin #0000"}}, {end_, {"End DF of #0000"}}}) {
            int w = 0;
            for (const QString& t : texts) w = std::max(w, b->fontMetrics().horizontalAdvance(t));
            b->setFixedWidth(w + 24);
        }
        for (auto* b : {approve_, reject_, hold_, pin_, end_, stop_, tomon_, clear_}) row->addWidget(b);
        row->addStretch(1);
        lay->addLayout(row);
        status_ = new QLabel(this);
        lay->addWidget(status_);
        resize(1180, 580);

        // 2026-12-11 / 2026-12-15 (HemP): every button acts on the selected row when there is one, else on the obvious one --
        // Approve / Reject / Hold: the best waiting request, Pin / End: the running one -- and names it
        connect(approve_, &QPushButton::clicked, this, [this] { if (Req* r = target_waiting()) user_approve(*r); });
        connect(reject_, &QPushButton::clicked, this, [this] { if (Req* r = target_waiting()) { reject(*r); auto_step(); } });
        connect(end_, &QPushButton::clicked, this, [this] { if (Req* r = target_running()) { end(*r, "ENDED"); auto_step(); } });
        connect(hold_, &QPushButton::clicked, this, [this] { if (Req* r = target_waiting()) set_hold(*r, !r->held); });
        connect(pin_, &QPushButton::clicked, this, [this] { if (Req* r = target_running()) set_pin(*r, !r->pinned); });
        connect(stop_, &QPushButton::clicked, this, [this] { stop_run("the user (button)"); });
        connect(tomon_, &QPushButton::clicked, this, [this] { to_mon("the user (button)"); });
        connect(clear_, &QPushButton::clicked, this, [this] { clear_finished(); });
        connect(table_, &QTableWidget::itemSelectionChanged, this, [this] { update_buttons(); });

        if (!server_.listen(QHostAddress::LocalHost, listen_port)) { say(QString("cannot listen on 127.0.0.1:%1: %2").arg(listen_port).arg(server_.errorString())); std::exit(1); }
        connect(&server_, &QTcpServer::newConnection, this, [this] { while (auto* s = server_.nextPendingConnection()) on_module(s); });
        if (control_port) {
            if (!control_.listen(QHostAddress::LocalHost, control_port)) say(QString("control port %1: %2").arg(control_port).arg(control_.errorString()));
            connect(&control_, &QTcpServer::newConnection, this, [this] { while (auto* s = control_.nextPendingConnection()) on_control(s); });
        }
        connect(&core_sock_, &QTcpSocket::readyRead, this, [this] { on_core(); });
        connect(&core_sock_, &QTcpSocket::disconnected, this, [this] { core_buf_.clear(); core_seen_ = false; });
        connect(&sched_sock_, &QTcpSocket::connected, this, [this] { say("DF scheduler status " + sched_addr_ + " connected"); push_sched(); });
        connect(&sched_sock_, &QTcpSocket::readyRead, this, [this] { on_sched(); });
        connect(&sched_sock_, &QTcpSocket::disconnected, this, [this] {
            say("DF scheduler status " + sched_addr_ + " closed: order / looks are sent again when it is back");
            sched_buf_.clear(); sched_seen_ = sched_sync_ = false; refresh_status();
        });
        auto* tick = new QTimer(this);
        connect(tick, &QTimer::timeout, this, [this] { on_tick(); });
        tick->start(1000);
        listen_port_ = listen_port;
        say(QString("df_gate: modules connect to 127.0.0.1:%1; requests go to the DF scheduler %2; allowed sources: %3; "
                    "WAITING expires after %4 s of monitoring; control port %5")
                .arg(listen_port).arg(df_).arg(allowed_text()).arg(expire_s_).arg(control_port));
        say("df_gate: " + settings_text() + " (file " + prio_file_ + ")");
        connect_core();
        connect_sched();
        refresh();
    }

    // Every socket's handlers use the request / module maps, which are destroyed before the sockets (members before the base class,
    // server / control sockets with their server): a connected socket emits "disconnected" while it is destroyed. Unhook them all
    // first (2026-12-21; the same pattern made the DF console abort on quit).
    ~Gate() override {
        core_sock_.disconnect(this);
        sched_sock_.disconnect(this);
        for (auto* s : findChildren<QTcpSocket*>()) s->disconnect(this);          // scheduler connections (children of this)
        for (auto* s : server_.findChildren<QTcpSocket*>()) s->disconnect(this);  // module connections
        for (auto* s : control_.findChildren<QTcpSocket*>()) s->disconnect(this); // control port connections
    }

private:
    QString allowed_text() const { QStringList l; for (int s : allow_) l << QString("%1 (%2)").arg(src_name(s)).arg(s); return l.join(", "); }
    QString settings_text() const {
        return QString("mode %1 (check every %2 drone cycles, %3; up to %4 bands per run), priority %5 %6")
            .arg(auto_ ? "AUTOMATIC" : "MANUAL").arg(cycles_n_)
            .arg(no_cycle_s_ > 0 ? QString("or every %1 s without one").arg(no_cycle_s_) : QString("no time fallback"))
            .arg(batch_).arg(prio_text())
            .arg((custom_ ? "CUSTOM: " + custom_text() : QString("DEFAULT")) + " - " + looks_text());
    }

    // ---------------------------------------------------------------- priority file
    QString prio_text() const { QStringList l; for (int s : prio_) l << src_name(s); return l.join(" > "); }
    QString looks_text() const { return QString("looks per round: drone sources %1, other sources %2").arg(looks_drone_).arg(looks_other_); }
    QString custom_text() const {
        QStringList b; for (double f : custom_bands_) b << QString::number(f / 1e6, 'f', 3);
        return QString("group %1, bands %2").arg(custom_group_).arg(b.isEmpty() ? QString("all") : b.join(", ") + " MHz");
    }
    int rank(const Req& r) const {                   // 0 = highest; a source not in the list comes after every listed one
        const auto it = std::find(prio_.begin(), prio_.end(), r.src);
        return it == prio_.end() ? (int)prio_.size() : (int)(it - prio_.begin());
    }
    bool parse_order(const QString& v, std::vector<int>& out, QString& err) const {
        out.clear();
        for (const QString& n : v.split(',', Qt::SkipEmptyParts)) {
            const int s = src_of(n);
            if (s < 0 || s > 8) { err = "unknown source '" + n.trimmed() + "'"; return false; }
            if (std::find(out.begin(), out.end(), s) != out.end()) { err = "source listed twice: " + n.trimmed(); return false; }
            out.push_back(s);
        }
        if (out.empty()) { err = "empty priority list"; return false; }
        return true;
    }
    static bool parse_bands(const QString& v, std::vector<double>& out, QString& err) {   // "all" or MHz,MHz,...
        out.clear();
        if (v.trimmed().toLower() == "all") return true;
        for (const QString& t : v.split(',', Qt::SkipEmptyParts)) {
            bool ok = false;
            const double mhz = t.trimmed().toDouble(&ok);
            if (!ok || !(mhz > 0 && mhz < 1e5)) { err = "bad band '" + t.trimmed() + "' (MHz)"; return false; }
            out.push_back(mhz * 1e6);
        }
        if (out.empty()) { err = "no band given (all, or MHz,MHz,...)"; return false; }
        return true;
    }
    void load_prio() {
        prio_ = {4, 1, 7};                           // DF plan 2026-12-21: drone > gnss > imsi
        auto_ = true;
        QFile f(prio_file_);
        if (!f.open(QIODevice::ReadOnly | QIODevice::Text)) { say("priority file " + prio_file_ + " not found: defaults, file written now"); save_prio(); return; }
        while (!f.atEnd()) {
            QString ln = QString::fromUtf8(f.readLine());
            if (ln.contains('#')) ln = ln.left(ln.indexOf('#'));
            const int eq = ln.indexOf('=');
            if (eq < 0) continue;
            const QString k = ln.left(eq).trimmed(), v = ln.mid(eq + 1).trimmed();
            QString err; std::vector<int> o; std::vector<double> b;
            bool num = false; const double d = v.toDouble(&num);
            if (k == "mode" && (v == "auto" || v == "manual")) auto_ = v == "auto";
            else if (k == "order" && parse_order(v, o, err)) prio_ = o;
            else if (k == "cycles" && num && d >= 0 && d <= 1000) cycles_n_ = (int)d;
            else if (k == "no_cycle_s" && num && d >= 0) no_cycle_s_ = (int)d;
            else if (k == "start_timeout_s" && num && d >= 5) start_timeout_s_ = (int)d;
            else if (k == "batch" && num && d >= 1 && d <= 16) batch_ = (int)d;
            else if (k == "looks_drone" && num && d >= 1 && d <= 100) looks_drone_ = (int)d;
            else if (k == "looks_other" && num && d >= 1 && d <= 100) looks_other_ = (int)d;
            else if (k == "priority" && (v == "default" || v == "custom")) custom_ = v == "custom";
            else if (k == "custom_group" && (v == "drone" || v == "other" || v == "all")) custom_group_ = v;
            else if (k == "custom_bands" && parse_bands(v, b, err)) custom_bands_ = b;
            else say("priority file " + prio_file_ + ": line ignored: " + ln.trimmed() + (err.isEmpty() ? "" : " (" + err + ")"));
        }
    }
    void save_prio() {
        QFile f(prio_file_ + ".new");
        if (!f.open(QIODevice::WriteOnly | QIODevice::Text)) { say("cannot write " + prio_file_ + ".new"); return; }
        QStringList l; for (int s : prio_) l << QString(SRC_NAMES[s]).toLower();
        QStringList b; for (double x : custom_bands_) b << QString::number(x / 1e6, 'f', 6);
        f.write(QString("# df_gate (written by df_gate; edit live in the DF console, the gate window or on its control port 5812)\n"
                        "# mode  = auto   : AUTOMATIC - the queue is checked after every `cycles` drone cycles; waiting bands go to DF\n"
                        "#                  together (up to `batch`), the run ends when no source is left or on STOP\n"
                        "#         manual : nothing goes to DF without the user's Approve (one request at a time)\n"
                        "# order = sources, highest priority first (drone, gnss, imsi)\n"
                        "# cycles = drone cycles between checks (0 = check at once); no_cycle_s = check every this many s when no\n"
                        "#   drone cycle is reported (0 = never); start_timeout_s = a run whose DF does not start in this time goes back\n"
                        "# priority = default (every waiting band) | custom (custom_group drone|other|all, custom_bands all | MHz,MHz)\n"
                        "# looks_drone / looks_other = the DF scheduler's looks in a row per round at a drone / other source (1..100);\n"
                        "#   the order is its track order too (both sent to its status port)\n"
                        "mode = %1\norder = %2\ncycles = %3\nno_cycle_s = %4\nstart_timeout_s = %5\nbatch = %6\n"
                        "priority = %7\ncustom_group = %8\ncustom_bands = %9\n")
                    .arg(auto_ ? "auto" : "manual").arg(l.join(',')).arg(cycles_n_).arg(no_cycle_s_).arg(start_timeout_s_).arg(batch_)
                    .arg(custom_ ? "custom" : "default").arg(custom_group_).arg(b.isEmpty() ? QString("all") : b.join(','))
                    .toUtf8());
        f.write(QString("looks_drone = %1\nlooks_other = %2\n").arg(looks_drone_).arg(looks_other_).toUtf8());
        f.close();
        QFile::remove(prio_file_);
        if (!QFile::rename(prio_file_ + ".new", prio_file_)) say("cannot replace " + prio_file_);
    }
    void set_mode(bool on, const QString& who) {
        if (auto_ == on) return;
        auto_ = on; save_prio();
        if (on) restart_count();                     // the first check comes `cycles` drone cycles after switching on
        say(QString("mode %1 (by %2)").arg(on ? "AUTOMATIC" : "MANUAL").arg(who));
        refresh(); auto_step();
    }
    void set_order(const std::vector<int>& o, const QString& who) {
        prio_ = o; save_prio();
        say(QString("priority %1 (by %2)").arg(prio_text()).arg(who));
        push_sched();
        refresh(); auto_step();
    }
    void set_looks(int d, int o, const QString& who) {
        looks_drone_ = d; looks_other_ = o; save_prio();
        say(QString("%1 (by %2)").arg(looks_text()).arg(who));
        push_sched();
        refresh();
    }

    // ---------------------------------------------------------------- the DF scheduler's status port: order + looks
    void connect_sched() {
        if (sched_addr_ == "off" || sched_sock_.state() != QAbstractSocket::UnconnectedState) return;
        const int c = sched_addr_.lastIndexOf(':');
        sched_sock_.connectToHost(sched_addr_.left(c), (quint16)sched_addr_.mid(c + 1).toInt());
    }
    QString order_csv() const { QStringList l; for (int s : prio_) l << QString::number(s); return l.join(','); }
    void push_sched() {
        if (sched_sock_.state() != QAbstractSocket::ConnectedState) return;
        sched_sock_.write(QString("weights %1 %2\norder %3\n").arg(looks_drone_).arg(looks_other_).arg(order_csv()).toUtf8());
        last_push_ = QDateTime::currentDateTime();
        sched_sync_ = false;                          // until its status shows them
        say(QString("DF scheduler: order %1, %2 sent").arg(prio_text()).arg(looks_text()));
    }
    void on_sched() {
        sched_buf_ += sched_sock_.readAll();
        int nl;
        while ((nl = sched_buf_.indexOf('\n')) >= 0) {
            const QJsonObject o = QJsonDocument::fromJson(sched_buf_.left(nl)).object();
            sched_buf_.remove(0, nl + 1);
            const QString t = o.value("type").toString();
            if (t == "df_ack" && !o.value("ok").toBool()) {
                say("DF scheduler refused '" + o.value("cmd").toString() + "': " + o.value("error").toString());
            } else if (t == "df_status") {
                sched_seen_ = true;
                const QJsonObject w = o.value("weights").toObject();
                std::vector<int> ord;
                for (const auto& v : o.value("order").toArray()) ord.push_back(v.toInt());
                const bool was = sched_sync_;
                sched_sync_ = w.value("drone").toInt() == looks_drone_ && w.value("other").toInt() == looks_other_ && ord == prio_;
                // other values than ours (the scheduler restarted, or someone else set them): send ours again, at most every 3 s
                if (!sched_sync_ && (!last_push_.isValid() || last_push_.msecsTo(QDateTime::currentDateTime()) >= 3000)) push_sched();
                if (was != sched_sync_) refresh_status();
            }
        }
        if (sched_buf_.size() > (8 << 20)) sched_buf_.clear();
    }
    void move_prio(int d) {
        const int i = prio_list_->currentRow(), j = i + d;
        if (i < 0 || j < 0 || j >= (int)prio_.size()) return;
        std::vector<int> o = prio_; std::swap(o[i], o[j]);
        set_order(o, "the user (button)");
        prio_list_->setCurrentRow(j);
    }
    // custom priority: which waiting bands may go to DF (default mode: all of them)
    bool selected(const Req& r) const {
        if (!custom_) return true;
        if (custom_group_ != "all" && group_of(r.src) != custom_group_) return false;
        if (custom_bands_.empty()) return true;
        return std::any_of(custom_bands_.begin(), custom_bands_.end(), [&](double b) { return std::fabs(b - r.cf) < 1e6; });
    }
    void set_custom(bool on, const QString& group, const std::vector<double>& bands, const QString& who) {
        custom_ = on; custom_group_ = group; custom_bands_ = bands; save_prio();
        say(QString("priority %1 (by %2)").arg(custom_ ? "CUSTOM: " + custom_text() : QString("DEFAULT")).arg(who));
        for (Req* r : run_rows())                    // a running band that is no longer selected waits again (the user's pick wins)
            if (!selected(*r) && !r->pinned) {
                say(QString("request #%1 %2 %3 MHz not selected any more: back to WAITING").arg(r->id).arg(src_name(r->src)).arg(r->cf / 1e6, 0, 'f', 4));
                preempt(*r, "not selected (custom priority)");
            }
        check_run_over();
        refresh(); auto_step();
    }

    // ---------------------------------------------------------------- DF runs
    Req* running() { for (auto& [id, r] : reqs_) if (is_running(r)) return &r; return nullptr; }
    std::vector<Req*> run_rows() {
        std::vector<Req*> v;
        for (auto& [id, r] : reqs_) if (is_running(r)) v.push_back(&r);
        return v;
    }
    bool run_on() const { return std::any_of(reqs_.begin(), reqs_.end(), [](const auto& kv) { return is_running(kv.second); }); }
    Req* best_waiting(bool include_held = false) {
        Req* b = nullptr;
        for (auto& [id, r] : reqs_)
            if (r.state == "WAITING" && (include_held || !r.held) && (!b || rank(r) < rank(*b) || (rank(r) == rank(*b) && r.id < b->id))) b = &r;
        return b;
    }
    // the bands of the next run: selected, not held; by the priority order (drone first by default), oldest first; up to batch_ CFs
    std::vector<Req*> batch_rows() {
        std::vector<Req*> c;
        for (auto& [id, r] : reqs_) if (r.state == "WAITING" && !r.held && selected(r)) c.push_back(&r);
        std::sort(c.begin(), c.end(), [&](const Req* a, const Req* b) {
            if (rank(*a) != rank(*b)) return rank(*a) < rank(*b);
            return a->id < b->id;
        });
        std::vector<Req*> out;
        std::vector<double> cfs;
        for (Req* r : c) {
            const bool known = std::any_of(cfs.begin(), cfs.end(), [&](double f) { return std::fabs(f - r->cf) < 1e6; });
            if (!known && (int)cfs.size() >= batch_) continue;
            if (!known) cfs.push_back(r->cf);
            out.push_back(r);
        }
        return out;
    }
    long long cycles_since() const { return cycles_ < 0 ? -1 : cycles_ - cycles_base_; }
    void restart_count() { cycles_base_ = std::max<long long>(cycles_, 0); last_check_at_ = QDateTime::currentDateTime(); }
    // automatic mode: is it time to look at the queue? (why = the reason, logged)
    bool check_due(QString& why) const {
        const QDateTime now = QDateTime::currentDateTime();
        if (cycles_n_ == 0) { why = "no cycle wait (cycles = 0)"; return true; }
        if (cycles_ >= 0 && cycles_since() >= cycles_n_) { why = QString("after %1 drone cycles").arg(cycles_since()); return true; }
        if (no_cycle_s_ > 0) {
            const QDateTime ref = std::max(last_cycle_at_, last_check_at_);
            if (ref.secsTo(now) >= no_cycle_s_) { why = QString("no drone cycle reported for %1 s").arg(ref.secsTo(now)); return true; }
        }
        return false;
    }
    int next_check_in_s() const {                      // seconds until the no-cycle fallback check (-1 = off)
        if (no_cycle_s_ <= 0) return -1;
        const QDateTime ref = std::max(last_cycle_at_, last_check_at_);
        return std::max<int>(0, no_cycle_s_ - (int)ref.secsTo(QDateTime::currentDateTime()));
    }
    // AUTOMATIC: at a check point release one run (up to batch_ bands together); nothing waiting: the count restarts. A run in
    // progress is never pre-empted: new requests wait for the check after it.
    void auto_step() {
        if (!auto_ || run_on()) return;
        QString why;
        if (!check_due(why)) return;
        const std::vector<Req*> b = batch_rows();
        restart_count();
        if (b.empty()) {
            if (cycles_n_ > 0) say("AUTO: check (" + why + "): nothing waiting" + (custom_ ? " in the custom selection" : QString()) +
                                   ": monitoring continues");
            refresh_status();
            return;
        }
        QStringList l;
        for (Req* r : b) l << QString("#%1 %2 %3 MHz").arg(r->id).arg(src_name(r->src)).arg(r->cf / 1e6, 0, 'f', 4);
        start_run(b, QString("AUTO: check (%1): DF run with %2 request(s): %3").arg(why).arg(b.size()).arg(l.join(", ")));
    }
    void start_run(const std::vector<Req*>& rows, const QString& log_line) {
        run_no_ = ++next_run_;
        run_seen_ = false;
        run_start_ = QDateTime::currentDateTime();
        // the core may still be in DF for the run that just ended / was stopped on one of our CFs: then its coming "DF finished"
        // is not ours (D2, HW 2026-12-11)
        run_need_fall_ = df_active_ && df_cf_ > 0 &&
                         std::any_of(rows.begin(), rows.end(), [&](const Req* r) { return std::fabs(df_cf_ - r->cf) < 1e6; });
        say(QString("%1 [run %2]").arg(log_line).arg(run_no_));
        for (Req* r : rows) { r->run = run_no_; approve(*r); }
        refresh();
    }
    // the run has no running row left: back to MON, the drone cycle count restarts
    void check_run_over() {
        if (!run_no_ || run_on()) return;
        say(QString("DF run %1 over: back to MON, the drone cycle count restarts").arg(run_no_));
        run_no_ = 0; run_seen_ = false; run_need_fall_ = false;
        last_run_end_ = QDateTime::currentDateTime();
        restart_count();
    }
    void preempt(Req& r, const QString& why) {       // end its DF (the scheduler finishes a request whose connection closes), keep it
        if (r.up) { r.up->disconnect(this); r.up->abort(); r.up->deleteLater(); r.up = nullptr; }
        r.ubuf.clear();
        r.state = "WAITING"; r.why = why; r.run = 0; r.last = QDateTime::currentDateTime(); r.preempted++;
        refresh();
    }
    void user_approve(Req& r) {                      // the user always wins: starts now, ends whatever runs, pinned
        if (r.state != "WAITING") return;
        if (run_on()) {
            say(QString("user approved #%1: the running request(s) go back to WAITING").arg(r.id));
            for (Req* x : run_rows()) { preempt(*x, "the user approved #" + QString::number(r.id)); x->held = auto_; }
            check_run_over();
        }
        r.pinned = true; r.held = false;
        start_run({&r}, QString("request #%1 %2 %3 MHz APPROVED by the user").arg(r.id).arg(src_name(r.src)).arg(r.cf / 1e6, 0, 'f', 4));
    }
    void set_hold(Req& r, bool on) {
        if (r.state != "WAITING" || r.held == on) return;
        r.held = on; say(QString("request #%1 %2 by the user").arg(r.id).arg(on ? "HELD" : "released"));
        refresh(); auto_step();
    }
    void set_pin(Req& r, bool on) {
        if (!is_running(r) || r.pinned == on) return;
        r.pinned = on; say(QString("request #%1 %2 by the user").arg(r.id).arg(on ? "PINNED" : "unpinned"));
        refresh(); auto_step();
    }
    void stop_run(const QString& who) {               // STOP: the whole run ends, the mode stays (automatic: next check in `cycles`)
        const std::vector<Req*> rows = run_rows();
        say(QString("STOP by %1: %2 request(s) of the DF run stop, back to MON").arg(who).arg(rows.size()));
        for (Req* r : rows) end(*r, "STOPPED");      // the last one ends the run (the count restarts)
        refresh();
    }
    void to_mon(const QString& who) {                // end the run and stop AUTO: monitoring stays until the user acts
        auto_ = false; save_prio();
        for (Req* r : run_rows()) end(*r, "ENDED");
        say(QString("back to MON, mode MANUAL (by %1)").arg(who));
        refresh();
    }
    void connect_core() {
        if (core_sock_.state() != QAbstractSocket::UnconnectedState) return;
        const int c = core_.lastIndexOf(':');
        core_sock_.connectToHost(core_.left(c), (quint16)core_.mid(c + 1).toInt());
    }

    // ---------------------------------------------------------------- modules
    void on_module(QTcpSocket* s) {
        auto m = std::make_unique<ModConn>();
        m->id = ++next_mod_;
        m->s = s;
        m->peer = QString("%1:%2").arg(s->peerAddress().toString()).arg(s->peerPort());
        const int id = m->id;
        mods_[id] = std::move(m);
        say(QString("module conn %1 connected from %2").arg(id).arg(mods_[id]->peer));
        connect(s, &QTcpSocket::readyRead, this, [this, id] { on_module_data(id); });
        connect(s, &QTcpSocket::disconnected, this, [this, id] { on_module_gone(id); });
        refresh();
    }
    void on_module_data(int id) {
        auto it = mods_.find(id);
        if (it == mods_.end()) return;
        ModConn& m = *it->second;
        m.buf += m.s->readAll();
        QByteArray p;
        bool bad = false;
        while (take_packet(m.buf, p, bad)) {
            if (pkt_type(p) != TYPE_MODULE_REQUEST || p.size() < 32 + 9) { say(QString("module conn %1: packet type 0x%2 ignored (only module requests pass the gate)").arg(id).arg(pkt_type(p), 2, 16, QChar('0'))); continue; }
            double cf;
            std::memcpy(&cf, p.constData() + 32, 8);
            const int src = (uint8_t)p.at(32 + 8);
            on_request(id, cf, src, p);
        }
        if (bad) say(QString("module conn %1: not a DF packet stream: resynchronising").arg(id));
    }
    void on_request(int mod, double cf, int src, const QByteArray& pkt) {
        const QDateTime now = QDateTime::currentDateTime();
        if (!allow_.count(src)) {
            Req r;
            r.id = ++next_req_; r.mod = mod; r.src = src; r.cf = cf; r.pkt = pkt; r.first = r.last = now; r.state = "REFUSED";
            r.why = "source not allowed";
            say(QString("request #%1 from %2: %3 MHz REFUSED (only %4 may ask for DF)").arg(r.id).arg(src_name(src)).arg(cf / 1e6, 0, 'f', 4).arg(allowed_text()));
            reqs_[r.id] = r;
            refresh();
            return;
        }
        for (auto& [id, r] : reqs_)                       // a repeat (same source, CF within 1 MHz) of a waiting / running row: counted there
            if (r.src == src && std::fabs(r.cf - cf) < 1e6 && is_open(r)) {
                r.count++; r.last = now;
                if (r.state == "WAITING") { r.pkt = pkt; r.mod = mod; }
                refresh();
                return;
            }
        Req r;
        r.id = ++next_req_; r.mod = mod; r.src = src; r.cf = cf; r.pkt = pkt; r.first = r.last = now; r.state = "WAITING";
        say(QString("request #%1 from %2 (group %3, priority %4): DF on %5 MHz WAITING%6").arg(r.id).arg(src_name(src)).arg(group_of(src))
                .arg(rank(r) + 1).arg(cf / 1e6, 0, 'f', 4)
                .arg(auto_ ? QString(" for the next check (%1)").arg(run_on() ? "after the DF run in progress" : "drone cycles") : " for the user's permission"));
        reqs_[r.id] = r;
        refresh();
        if (!auto_) { QApplication::beep(); QApplication::alert(this); }
        auto_step();
    }
    void on_module_gone(int id) {
        auto it = mods_.find(id);
        if (it == mods_.end()) return;
        say(QString("module conn %1 (%2) closed").arg(id).arg(it->second->peer));
        it->second->s->deleteLater();
        mods_.erase(it);
        for (auto& [rid, r] : reqs_) {
            if (r.mod != id) continue;
            if (r.state == "WAITING") r.state = "MODULE GONE";
            else if (is_running(r)) end(r, "MODULE GONE");   // as without the gate: DF ends a request whose module left (also CONNECTING: never sent)
        }
        check_run_over();
        refresh();
        auto_step();
    }

    // ---------------------------------------------------------------- the DF scheduler side
    void approve(Req& r) {
        if (r.state != "WAITING") return;
        const int rid = r.id, c = df_.lastIndexOf(':');
        r.up = new QTcpSocket(this);
        r.state = "CONNECTING";
        r.why.clear();
        say(QString("request #%1 %2 %3 MHz released%4 to the DF scheduler %5").arg(rid).arg(src_name(r.src)).arg(r.cf / 1e6, 0, 'f', 4)
                .arg(r.pinned ? " by the user (pinned)" : " (AUTO)").arg(df_));
        connect(r.up, &QTcpSocket::connected, this, [this, rid] {
            auto it = reqs_.find(rid);
            if (it == reqs_.end() || !it->second.up) return;
            Req& q = it->second;
            if (!mods_.count(q.mod)) {               // its module left while we connected: never send it
                end(q, "MODULE GONE");
                check_run_over();
                auto_step();
                return;
            }
            q.up->write(q.pkt);
            q.state = "DF RUNNING";
            say(QString("request #%1 sent: DF starts (monitoring pauses)").arg(rid));
            refresh();
        });
        connect(r.up, &QTcpSocket::readyRead, this, [this, rid] { on_df_data(rid); });
        connect(r.up, &QTcpSocket::disconnected, this, [this, rid] {   // the DF scheduler closed it: refused, or the scheduler stopped
            auto it = reqs_.find(rid);
            if (it == reqs_.end() || it->second.state != "DF RUNNING") return;
            say(QString("request #%1: the DF scheduler closed its connection (request refused, or the scheduler stopped): FAILED").arg(rid));
            end(it->second, "FAILED", "the DF scheduler closed the connection (refused / stopped)");
            check_run_over();
            auto_step();
        });
        connect(r.up, &QTcpSocket::errorOccurred, this, [this, rid](QAbstractSocket::SocketError) {
            auto it = reqs_.find(rid);
            if (it == reqs_.end() || it->second.state != "CONNECTING") return;
            say(QString("request #%1: DF scheduler %2 unreachable: %3").arg(rid).arg(df_).arg(it->second.up->errorString()));
            end(it->second, "DF UNREACHABLE", it->second.up->errorString());
            check_run_over();
            auto_step();
        });
        r.up->connectToHost(df_.left(c), (quint16)df_.mid(c + 1).toInt());
        refresh();
    }
    void on_df_data(int rid) {
        auto it = reqs_.find(rid);
        if (it == reqs_.end() || !it->second.up) return;
        Req& r = it->second;
        const QByteArray in = r.up->readAll();
        auto m = mods_.find(r.mod);
        if (m != mods_.end()) m->second->s->write(in);    // the module gets the DF scheduler's answers as before
        r.ubuf += in;
        QByteArray p;
        bool bad = false;
        while (take_packet(r.ubuf, p, bad)) {
            if (pkt_type(p) != TYPE_P4 || p.size() < 32 + 37) continue;
            std::memcpy(&r.az, p.constData() + 32 + 29, 4);
            std::memcpy(&r.el, p.constData() + 32 + 33, 4);
            r.answers++;
        }
        refresh();
    }
    void reject(Req& r) {
        if (r.state != "WAITING") return;
        r.state = "REJECTED";
        say(QString("request #%1 REJECTED by the user (%2 MHz): no DF").arg(r.id).arg(r.cf / 1e6, 0, 'f', 4));
        refresh();
    }
    // closes its scheduler connection (the scheduler finishes the request); a running row gets the final state `st`
    void end(Req& r, const QString& st, const QString& why = QString()) {
        if (r.up) {
            r.up->disconnect(this);
            r.up->abort();
            r.up->deleteLater();
            r.up = nullptr;
        }
        if (is_running(r)) {
            r.state = st;
            if (!why.isEmpty()) r.why = why;
            say(QString("request #%1 %2 (%3 AoA answers)%4").arg(r.id).arg(st).arg(r.answers).arg(why.isEmpty() ? "" : ": " + why));
        }
        check_run_over();                            // the last running row of the run: back to MON
        refresh();
    }
    void clear_finished() {
        for (auto it = reqs_.begin(); it != reqs_.end();)
            if (!is_open(it->second)) it = reqs_.erase(it);
            else ++it;
        refresh();
    }

    // ---------------------------------------------------------------- the core's status (5310): DF active / CF, drone cycles
    void on_core() {
        core_buf_ += core_sock_.readAll();
        int nl;
        while ((nl = core_buf_.indexOf('\n')) >= 0) {
            const QJsonObject o = QJsonDocument::fromJson(core_buf_.left(nl)).object();
            core_buf_.remove(0, nl + 1);
            if (o.value("type").toString() != "status") continue;
            core_seen_ = true;
            const QJsonArray mc = o.value("module_cycles").toArray();
            if (drone_lane_ >= 0 && drone_lane_ < mc.size()) {
                const long long n = (long long)mc.at(drone_lane_).toDouble();
                if (cycles_ < 0 || n < cycles_) {        // first status, or the core restarted: count from here
                    if (cycles_ >= 0) say(QString("drone cycle count went back (%1 -> %2): the core restarted; counting again").arg(cycles_).arg(n));
                    cycles_ = cycles_base_ = n;
                } else if (n != cycles_) {
                    cycles_ = n;
                    last_cycle_at_ = QDateTime::currentDateTime();
                    if (auto_ && !run_on() && cycles_n_ > 0)
                        say(QString("drone cycle %1 of %2").arg(std::min<long long>(cycles_since(), cycles_n_)).arg(cycles_n_));
                    refresh_status();
                    auto_step();
                }
            }
            const bool was = df_active_;
            df_active_ = o.value("df_active").toBool();
            df_cf_ = o.contains("df_cf") ? o.value("df_cf").toDouble() : -1.0;
            // the run counts as started when the core's DF is on ONE of its CFs (a previous run on another CF can still be ending)
            if (df_active_ && run_no_ && !run_need_fall_ && df_cf_ > 0)
                for (Req* r : run_rows())
                    if (std::fabs(df_cf_ - r->cf) < 1e6 && !run_seen_) {
                        run_seen_ = true;
                        say(QString("DF run %1 started: the core is in DF on %2 MHz").arg(run_no_).arg(df_cf_ / 1e6, 0, 'f', 4));
                    }
            if (was && !df_active_) {                     // DF finished its cycles and gave the radio back to monitoring
                if (run_no_ && run_seen_) {
                    for (Req* r : run_rows()) end(*r, "DONE");
                    check_run_over();
                } else if (run_need_fall_) {
                    run_need_fall_ = false;                // that was the previous run's end, not ours
                }
            }
            if (was != df_active_) { refresh(); auto_step(); }
        }
        if (core_buf_.size() > (8 << 20)) core_buf_.clear();
    }
    void on_tick() {
        connect_core();
        connect_sched();
        const QDateTime now = QDateTime::currentDateTime();
        bool ch = false;
        if (!run_on())                                    // a waiting request expires after expire_s of MONITORING without a repeat
            for (auto& [id, r] : reqs_) {
                const QDateTime ref = last_run_end_.isValid() && last_run_end_ > r.last ? last_run_end_ : r.last;
                if (r.state == "WAITING" && ref.secsTo(now) > expire_s_) {
                    r.state = "EXPIRED";
                    say(QString("request #%1 EXPIRED (no repeat for %2 s of monitoring, not released)").arg(id).arg(expire_s_));
                    ch = true;
                }
            }
        if (run_no_ && run_need_fall_ && run_start_.secsTo(now) > 15) {   // the old DF never showed its end: the next end is ours
            run_need_fall_ = false;
            say(QString("DF run %1: no end of the previous DF seen 15 s after the release: the next DF end is this run's").arg(run_no_));
        }
        if (run_no_ && run_on() && !run_seen_ && run_start_.secsTo(now) >= start_timeout_s_) {
            say(QString("DF run %1: DF did not start within %2 s (AoA not connected? DF scheduler busy?): its requests go back to WAITING")
                    .arg(run_no_).arg(start_timeout_s_));
            for (Req* r : run_rows()) {
                if (++r->start_tries >= MAX_START_TRIES) end(*r, "FAILED", QString("DF did not start in %1 tries").arg(r->start_tries));
                else preempt(*r, QString("DF did not start within %1 s (try %2 of %3)").arg(start_timeout_s_).arg(r->start_tries).arg(MAX_START_TRIES));
            }
            check_run_over();
            ch = true;
        }
        if (ch) refresh(); else refresh_status();
        auto_step();
    }

    // ---------------------------------------------------------------- control port
    QJsonObject list_json() {
        QJsonArray arr;
        for (auto& [id, r] : reqs_)
            arr.append(QJsonObject{{"id", id}, {"state", r.state}, {"from", src_name(r.src)}, {"src", r.src}, {"group", group_of(r.src)},
                                   {"cf_hz", r.cf}, {"requests", r.count}, {"answers", r.answers},
                                   {"az", std::isnan(r.az) ? QJsonValue() : QJsonValue(r.az)},
                                   {"el", std::isnan(r.el) ? QJsonValue() : QJsonValue(r.el)}, {"priority", rank(r) + 1},
                                   {"held", r.held}, {"pinned", r.pinned}, {"preempted", r.preempted}, {"run", r.run}, {"why", r.why},
                                   {"selected", selected(r)}, {"first", r.first.toString(Qt::ISODate)}, {"last", r.last.toString(Qt::ISODate)}});
        QJsonArray pr, ord; for (int src : prio_) { pr.append(src_name(src)); ord.append(src); }
        QJsonArray bands; for (double b : custom_bands_) bands.append(b);
        QJsonArray allow; for (int s : allow_) allow.append(s);
        const QDateTime now = QDateTime::currentDateTime();
        return QJsonObject{
            {"ok", true}, {"df_active", df_active_}, {"core", core_seen_ && core_sock_.state() == QAbstractSocket::ConnectedState},
            {"mode", auto_ ? "auto" : "manual"}, {"priority", pr}, {"order", ord}, {"allow", allow},
            {"looks", QJsonObject{{"drone", looks_drone_}, {"other", looks_other_}}},
            {"sched", QJsonObject{{"addr", sched_addr_}, {"connected", sched_seen_ && sched_sock_.state() == QAbstractSocket::ConnectedState},
                                  {"in_sync", sched_sync_}}},
            {"priority_mode", custom_ ? "custom" : "default"}, {"custom_group", custom_group_}, {"custom_bands", bands},
            {"cycles", QJsonObject{{"count", cycles_ < 0 ? QJsonValue() : QJsonValue((double)cycles_)},
                                   {"since", cycles_ < 0 ? QJsonValue() : QJsonValue((double)cycles_since())},
                                   {"every", cycles_n_}, {"no_cycle_s", no_cycle_s_}, {"fallback_in_s", next_check_in_s()}}},
            {"run", QJsonObject{{"no", run_no_}, {"on", run_on()}, {"started", run_seen_},
                                {"s", run_no_ ? (int)run_start_.secsTo(now) : 0}}},
            {"requests", arr}};
    }
    void on_control(QTcpSocket* s) {
        connect(s, &QTcpSocket::disconnected, s, &QObject::deleteLater);
        connect(s, &QTcpSocket::readyRead, this, [this, s] {
            while (s->canReadLine()) {
                const QStringList w = QString::fromUtf8(s->readLine()).trimmed().split(' ', Qt::SkipEmptyParts);
                QJsonObject a;
                if (w.isEmpty()) continue;
                const QString cmd = w[0];
                if (cmd == "list") {
                    a = list_json();
                } else if ((cmd == "approve" || cmd == "reject" || cmd == "end") && w.size() == 2 && reqs_.count(w[1].toInt())) {
                    Req& r = reqs_[w[1].toInt()];
                    const QString before = r.state;
                    if (cmd == "approve") user_approve(r);
                    else if (cmd == "reject") { reject(r); auto_step(); }
                    else { end(r, "ENDED"); check_run_over(); auto_step(); }
                    a = {{"ok", r.state != before}, {"id", r.id}, {"state", r.state}};
                } else if ((cmd == "hold" || cmd == "release" || cmd == "pin" || cmd == "unpin") && w.size() == 2 && reqs_.count(w[1].toInt())) {
                    Req& r = reqs_[w[1].toInt()];
                    const bool h = r.held, pn = r.pinned;
                    if (cmd == "hold" || cmd == "release") set_hold(r, cmd == "hold"); else set_pin(r, cmd == "pin");
                    a = {{"ok", r.held != h || r.pinned != pn}, {"id", r.id}, {"state", r.state}, {"held", r.held}, {"pinned", r.pinned}};
                } else if (cmd == "mode" && w.size() == 2 && (w[1] == "auto" || w[1] == "manual")) {
                    set_mode(w[1] == "auto", "the control port");
                    a = {{"ok", true}, {"mode", auto_ ? "auto" : "manual"}};
                } else if (cmd == "prio" && w.size() == 2) {
                    std::vector<int> o; QString err;
                    if (parse_order(w[1], o, err)) { set_order(o, "the control port"); a = {{"ok", true}, {"priority", prio_text()}}; }
                    else a = {{"ok", false}, {"error", err}};
                } else if (cmd == "looks" && w.size() == 3) {
                    bool ok1 = false, ok2 = false;
                    const int d = w[1].toInt(&ok1), o = w[2].toInt(&ok2);
                    if (ok1 && ok2 && d >= 1 && d <= 100 && o >= 1 && o <= 100) {
                        set_looks(d, o, "the control port");
                        a = {{"ok", true}, {"looks", QJsonObject{{"drone", d}, {"other", o}}}};
                    } else a = {{"ok", false}, {"error", "looks D O: drone and other looks per round, 1..100 each"}};
                } else if (cmd == "cycles" && w.size() == 2 && w[1].toInt() >= 0 && w[1].toInt() <= 1000) {
                    cycles_n_ = w[1].toInt(); save_prio();
                    say(QString("check every %1 drone cycles (by the control port)").arg(cycles_n_));
                    refresh(); auto_step();
                    a = {{"ok", true}, {"cycles", cycles_n_}};
                } else if (cmd == "priority" && w.size() == 2 && (w[1] == "default" || w[1] == "custom")) {
                    set_custom(w[1] == "custom", custom_group_, custom_bands_, "the control port");
                    a = {{"ok", true}, {"priority_mode", w[1]}};
                } else if (cmd == "custom" && w.size() == 3 && w[1] == "group" && (w[2] == "drone" || w[2] == "other" || w[2] == "all")) {
                    set_custom(custom_, w[2], custom_bands_, "the control port");
                    a = {{"ok", true}, {"custom_group", w[2]}};
                } else if (cmd == "custom" && w.size() == 3 && w[1] == "bands") {
                    std::vector<double> b; QString err;
                    if (parse_bands(w[2], b, err)) { set_custom(custom_, custom_group_, b, "the control port"); a = {{"ok", true}, {"custom", custom_text()}}; }
                    else a = {{"ok", false}, {"error", err}};
                } else if (cmd == "stop") {
                    const bool was = run_on();
                    stop_run("the control port");
                    a = {{"ok", was}, {"mode", auto_ ? "auto" : "manual"}};
                } else if (cmd == "tomon") {
                    to_mon("the control port");
                    a = {{"ok", true}, {"mode", "manual"}};
                } else a = {{"ok", false}, {"error", "commands: list | approve ID | reject ID | end ID | hold ID | release ID | pin ID | unpin ID | "
                                                     "stop | tomon | mode auto|manual | prio drone,gnss,imsi | looks D O | cycles N | "
                                                     "priority default|custom | "
                                                     "custom group drone|other|all | custom bands all|MHz,MHz"}};
                s->write(QJsonDocument(a).toJson(QJsonDocument::Compact) + "\n");
            }
        });
    }

    // ---------------------------------------------------------------- window
    Req* selected_row() {
        const auto rows = table_->selectionModel()->selectedRows();
        if (rows.isEmpty()) return nullptr;
        auto it = reqs_.find(table_->item(rows[0].row(), 0)->text().toInt());
        return it == reqs_.end() ? nullptr : &it->second;
    }
    Req* target_waiting() { Req* r = selected_row(); return r && r->state == "WAITING" ? r : best_waiting(true); }
    Req* target_running() { Req* r = selected_row(); return r && is_running(*r) ? r : running(); }
    void update_buttons() {
        Req* w = target_waiting();
        Req* run = target_running();
        const QString wn = w ? QString(" #%1").arg(w->id) : QString(), rn = run ? QString(" #%1").arg(run->id) : QString();
        approve_->setEnabled(w); approve_->setText("Approve" + wn + ": switch to DF");
        reject_->setEnabled(w); reject_->setText("Reject" + wn);
        hold_->setEnabled(w); hold_->setText((w && w->held ? "Release" : "Hold") + wn);
        pin_->setEnabled(run); pin_->setText((run && run->pinned ? "Unpin" : "Pin") + rn);
        end_->setEnabled(run); end_->setText(run ? "End DF of" + rn : QString("End DF"));
        stop_->setEnabled(run_on());
    }
    void refresh() {
        const int keep = selected_row() ? selected_row()->id : -1;
        table_->setRowCount((int)reqs_.size());
        int row = 0, waiting = 0, running = 0;
        for (auto it = reqs_.rbegin(); it != reqs_.rend(); ++it, ++row) {     // newest first
            const Req& r = it->second;
            waiting += r.state == "WAITING";
            running += is_running(r);
            QString st = r.state;
            if (r.held) st += " (held)";
            if (r.pinned) st += " (pinned)";
            if (r.preempted) st += QString(" (back to waiting %1x)").arg(r.preempted);
            if (r.state == "WAITING" && !selected(r)) st += " (not selected)";
            if (!r.why.isEmpty() && !is_running(r)) st += ": " + r.why;
            const QStringList v = {QString::number(r.id), st, src_name(r.src), group_of(r.src), QString::number(rank(r) + 1),
                                   QString::number(r.cf / 1e6, 'f', 4), r.first.toString("HH:mm:ss"), r.last.toString("HH:mm:ss"),
                                   QString::number(r.count), r.run ? QString::number(r.run) : QString("-"), QString::number(r.answers),
                                   std::isnan(r.az) ? QString("-") : QString("%1 / %2 deg").arg(r.az, 0, 'f', 1).arg(r.el, 0, 'f', 1)};
            for (int c = 0; c < v.size(); ++c) {
                auto* item = new QTableWidgetItem(v[c]);
                if (r.state == "WAITING") item->setBackground(QColor(255, 210, 120));
                else if (is_running(r)) item->setBackground(QColor(150, 220, 150));
                else if (r.state == "REFUSED" || r.state == "DF UNREACHABLE" || r.state == "FAILED") item->setForeground(QColor(170, 40, 40));
                else item->setForeground(QColor(120, 120, 120));
                table_->setItem(row, c, item);
            }
            if (r.id == keep) table_->selectRow(row);
        }
        table_->resizeColumnsToContents();
        mode_->setText(auto_ ? QString("Mode: AUTOMATIC, every %1 drone cycles (click for MANUAL)").arg(cycles_n_)
                             : QString("Mode: MANUAL (click for AUTOMATIC)"));
        {   const int cur = prio_list_->currentRow();
            prio_list_->clear();
            for (size_t i = 0; i < prio_.size(); ++i) prio_list_->addItem(QString("%1. %2").arg(i + 1).arg(src_name(prio_[i])));
            if (cur >= 0 && cur < prio_list_->count()) prio_list_->setCurrentRow(cur); }
        info_->setText(auto_
            ? QString("Modules send their DF requests here (port %1). <b>AUTOMATIC</b>: after every %2 drone cycles the waiting bands go to DF "
                      "together (up to %3, in the priority order); new requests wait for the next check. Priority: %4. "
                      "Your Approve / Hold / Reject / End / STOP always win. Allowed: %5.")
                  .arg(listen_port_).arg(cycles_n_).arg(batch_).arg((custom_ ? "CUSTOM, " + custom_text() : QString("DEFAULT")) + ", " + looks_text())
                  .arg(allowed_text())
            : QString("Modules send their DF requests here (port %1). <b>MANUAL: nothing switches to DF until you press Approve.</b> "
                      "Allowed: %2; every other source is refused. End / STOP stop the DF.").arg(listen_port_).arg(allowed_text()));
        if (waiting && !auto_) banner_->setText(QString("<span style='color:#b35c00'>%1 DF request(s) waiting for your permission</span>").arg(waiting));
        else if (running) banner_->setText(QString("<span style='color:#1d7a1d'>DF run %1 (%2 band(s)): monitoring paused</span>").arg(run_no_).arg(running));
        else if (waiting) banner_->setText(QString("<span style='color:#b35c00'>%1 DF request(s) waiting for the next check</span>").arg(waiting));
        else banner_->setText("No DF request waiting: monitoring");
        update_buttons();
        refresh_status();
    }
    void refresh_status() {
        QString cyc = cycles_ < 0 ? QString("drone cycles: not reported by the core")
                                  : QString("drone cycle %1 of %2").arg(std::min<long long>(cycles_since(), cycles_n_)).arg(cycles_n_);
        if (auto_ && no_cycle_s_ > 0 && !run_on()) cyc += QString(" (check in %1 s at the latest)").arg(next_check_in_s());
        const QString sched = sched_addr_ == "off" ? QString("not used")
                              : sched_sock_.state() != QAbstractSocket::ConnectedState ? QString("NOT connected (order / looks sent when it is)")
                              : sched_sync_ ? QString("uses this order and these looks") : QString("connected, order / looks sent");
        status_->setText(QString("modules connected: %1  |  core %2  |  DF %3  |  %4  |  DF scheduler %5")
                             .arg(mods_.size())
                             .arg(core_sock_.state() == QAbstractSocket::ConnectedState ? (core_seen_ ? "connected" : "connected (no status yet)") : "NOT connected")
                             .arg(df_active_ ? "ACTIVE: monitoring paused" : "idle: monitoring runs")
                             .arg(cyc).arg(sched));
    }

    QString df_, core_, sched_addr_;
    std::set<int> allow_;
    double expire_s_;
    QTcpServer server_, control_;
    QTcpSocket core_sock_, sched_sock_;
    QByteArray core_buf_, sched_buf_;
    bool sched_seen_ = false, sched_sync_ = false;      // the DF scheduler's status seen; it shows our order and looks
    QDateTime last_push_;
    int looks_drone_ = 5, looks_other_ = 2;          // the DF scheduler's looks in a row per round (DF plan: drone x5, other x2)
    bool df_active_ = false, core_seen_ = false;
    double df_cf_ = -1;
    std::map<int, std::unique_ptr<ModConn>> mods_;
    std::map<int, Req> reqs_;
    int next_mod_ = 0, next_req_ = 0;
    QLabel *banner_, *info_, *status_;
    QTableWidget* table_;
    QPushButton *approve_, *reject_, *end_, *clear_, *hold_, *pin_, *stop_, *tomon_, *mode_, *up_, *down_;
    QListWidget* prio_list_;
    QString prio_file_;
    std::vector<int> prio_;
    bool auto_ = true;
    quint16 listen_port_ = 0;
    // DF plan 2026-12-21: drone cycles, check points, runs, custom priority
    int drone_lane_ = 0;
    int cycles_n_ = 5, no_cycle_s_ = 60, start_timeout_s_ = 30, batch_ = 3;
    long long cycles_ = -1, cycles_base_ = 0;         // the core's drone cycle count (-1 = not reported), count at the last check
    QDateTime last_cycle_at_, last_check_at_, last_run_end_;
    int run_no_ = 0, next_run_ = 0;
    bool run_seen_ = false, run_need_fall_ = false;
    QDateTime run_start_;
    bool custom_ = false;
    QString custom_group_ = "drone";
    std::vector<double> custom_bands_;                // Hz; empty = every band of the group
};
}  // namespace

static volatile std::sig_atomic_t g_stop = 0;
static void on_stop_signal(int) { g_stop = 1; }

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    quint16 listen = 5811, control = 5812;
    QString df = "127.0.0.1:5801", core = "127.0.0.1:5310", df_status = "127.0.0.1:5804";
    std::set<int> allow = {1, 4, 7};              // DF plan 2026-12-21: drone (4) + other = GNSS (1), IMSI (7)
    double expire = 300;
    int drone_lane = 0;
    QString prio_file = "../config/df_priority.conf";   // run from DF/df_gate, as run_all.sh does
    const QStringList a = app.arguments();
    for (int i = 1; i < a.size(); ++i) {
        auto next = [&]() -> QString { if (i + 1 >= a.size()) { std::fprintf(stderr, "%s needs a value\n", qPrintable(a[i])); std::exit(2); } return a[++i]; };
        if (a[i] == "--listen") listen = (quint16)next().toInt();
        else if (a[i] == "--df") df = next();
        else if (a[i] == "--core") core = next();
        else if (a[i] == "--expire") expire = next().toDouble();
        else if (a[i] == "--control") control = (quint16)next().toInt();
        else if (a[i] == "--prio-file") prio_file = next();
        else if (a[i] == "--drone-lane") drone_lane = next().toInt();
        else if (a[i] == "--df-status") df_status = next();
        else if (a[i] == "--allow") { allow.clear(); for (const QString& s : next().split(',', Qt::SkipEmptyParts)) allow.insert(s.toInt()); }
        else { std::fprintf(stderr, "unknown option %s (see the comment at the top of the source)\n", qPrintable(a[i])); return 2; }
    }
    // Ctrl-C / SIGTERM: the handler only sets a flag (async-signal-safe); the event loop quits on the next timer tick.
    // (Calling QApplication::quit() inside the handler left a gate spinning at 100 % CPU, 2026-11-30.)
    std::signal(SIGINT, on_stop_signal);
    std::signal(SIGTERM, on_stop_signal);
    QTimer stop_poll;
    QObject::connect(&stop_poll, &QTimer::timeout, &app, [] { if (g_stop) QApplication::quit(); });
    stop_poll.start(100);
    Gate g(listen, df, core, allow, expire, control, prio_file, drone_lane, df_status);
    g.show();
    return app.exec();
}
