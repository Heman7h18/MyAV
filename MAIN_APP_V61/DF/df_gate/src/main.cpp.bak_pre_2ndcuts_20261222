// df_gate: the DF request buffer with the user's permission (MAIN_APP 2026-11-30).
//
// User: "in monitoring all the modules active ... they should not send the request; only CH2 can send the request ... but it
// should not shift to DF automatically: I see the request, then I give permission for the DF switch, then DF starts its work."
//
//   module (e.g. terr_df_request --df 127.0.0.1:5811)  --ModuleRequest-->  df_gate (this window)  --only after APPROVE-->  DF scheduler 5801
//   Every request waits here (WAITING) until the user presses Approve. Approve opens one connection to the DF scheduler for that
//   request and sends it; the DF scheduler then pauses monitoring and runs the DF / AoA cycles; its P4 answers (AZ / EL) are shown
//   here and passed back to the module. End closes that connection: the DF scheduler finishes a request whose module disconnected.
//   Requests from sources that are not allowed (default: only terrestrial = 2; user 2026-11-30: "not for
//   AIRMARIN, only for Terrestrial") are REFUSED.
//   Nothing reaches DF without Approve; if this program is not running, no module request reaches DF at all (fail-safe).
//   The core is unchanged (it still accepts direct connections on 5801, e.g. the dashboard's own Request DF button).
//
// Options: --listen PORT [5811]  --df H:P [127.0.0.1:5801]  --core H:P [127.0.0.1:5310]  --allow 2[,3,...] [2 = terrestrial only]
//          --prio-file PATH [../config/df_priority.conf] (D2)  --expire S [300] (a WAITING request with no repeat for this long expires)  --control PORT [5812] (0 = off)
// Control port (127.0.0.1 only, one command per line, JSON answer): list | approve ID | reject ID | end ID
//
// D2 (HemP 2026-12-11): priority + AUTO mode. --prio-file PATH [../config/df_priority.conf] holds "mode = auto|manual" and
// "order = drone,radar,imsi,terrestrial" (highest first); the window's Up / Down and AUTO / MANUAL buttons (or the control
// port) change them live and save the file at once.
//   AUTO: no user action needed. A WAITING request is approved at once, highest priority first (equal priority: oldest
//         first); ONE DF request at a time; a WAITING request of HIGHER priority than the running one pre-empts it: the
//         running one goes back to WAITING (and resumes when nothing higher is left), the new one starts.
//   The user always wins: Approve = starts now (pre-empts whatever runs) and is PINNED (AUTO never pre-empts it); Pin /
//   Unpin a running request; Hold = AUTO leaves that waiting request alone (Release undoes it); Reject; End; "Back to MON"
//   = end the running request and switch AUTO off. MANUAL = the old behaviour (nothing goes to DF without Approve).
//   A repeat of a waiting or running request (same source, CF within 1 MHz) only counts on that row.
//   Every automatic decision is logged with its reason.
// Control port, D2: mode auto|manual | prio drone,radar,imsi,terrestrial | hold ID | release ID | pin ID | unpin ID | tomon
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

namespace {
constexpr uint16_t TYPE_MODULE_REQUEST = 0x01, TYPE_P4 = 0x14;
const char* const SRC_NAMES[] = {"scheduler", "gnss", "terrestrial", "AIRMARIN", "DRONE", "RA", "RADAR", "IMSI", "SATCOM"};   // df_packets.py
QString src_name(int s) { return s >= 0 && s < 9 ? QString(SRC_NAMES[s]) : QString("src %1").arg(s); }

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
    QByteArray pkt;                              // the module's original ModuleRequest, sent unchanged on Approve
    QDateTime first, last;
    QString state;                               // WAITING, DF RUNNING, DONE, ENDED, REJECTED, REFUSED, EXPIRED, MODULE GONE, DF UNREACHABLE
    QTcpSocket* up = nullptr;                    // our connection to the DF scheduler for this request (after Approve)
    QByteArray ubuf;
    float az = NAN, el = NAN;
    bool seen_active = false;
    bool need_fall = false;                      // approved while another request's DF was active: its "DF finished" edge is not ours
    QDateTime approved;                          // when it was approved (need_fall gives up 15 s later)
    bool held = false, pinned = false;           // D2: AUTO leaves a held request waiting / never pre-empts a pinned one
    int preempted = 0;                           // D2: times AUTO sent it back to WAITING for a higher priority
};

// D2: source names in the priority file / control port (case-insensitive; "cellular" = IMSI); -1 = unknown
int src_of(const QString& n) {
    const QString l = n.trimmed().toLower();
    if (l == "cellular") return 7;
    bool num = false; const int v = l.toInt(&num); if (num) return v;
    for (int i = 0; i < 9; ++i) if (l == QString(SRC_NAMES[i]).toLower()) return i;
    return -1;
}

class Gate : public QWidget {
public:
    Gate(quint16 listen_port, QString df, QString core, std::set<int> allow, double expire_s, quint16 control_port, QString prio_file)
        : df_(df), core_(core), allow_(allow), expire_s_(expire_s), prio_file_(prio_file) {
        load_prio();
        setWindowTitle("DF request approval (MAIN_APP)");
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
        {   // D2: mode + priority list (highest first), changed live, saved at once
            auto* prow = new QHBoxLayout();
            mode_ = new QPushButton(this);
            mode_->setMinimumWidth(220);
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
        table_ = new QTableWidget(0, 10, this);
        table_->setHorizontalHeaderLabels({"#", "state", "from", "priority", "CF (MHz)", "first", "last", "requests", "AoA answers", "last AZ / EL"});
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
        for (auto* b : {approve_, reject_, hold_, pin_, end_, tomon_, clear_}) row->addWidget(b);
        row->addStretch(1);
        lay->addLayout(row);
        status_ = new QLabel(this);
        lay->addWidget(status_);
        resize(1100, 560);

        // 2026-12-11 (HemP: "approve button is not working" - no row was selected): with no row selected, Approve takes the
        // highest-priority waiting request (held ones included: the user's click is explicit)
        // 2026-12-15 (HemP: Reject / Hold / Pin / End still "not working" in the main UI: no REJECTED / HELD / PINNED ever reached
        // the gate, only Approve, which never needed a row): every button acts on the selected row when there is one, else on
        // the obvious one -- Approve / Reject / Hold: the best waiting request, Pin / End: the running one -- and names it
        connect(approve_, &QPushButton::clicked, this, [this] { if (Req* r = target_waiting()) user_approve(*r); });
        connect(reject_, &QPushButton::clicked, this, [this] { if (Req* r = target_waiting()) { reject(*r); auto_step(); } });
        connect(end_, &QPushButton::clicked, this, [this] { if (Req* r = target_running()) { end(*r, "ENDED"); auto_step(); } });
        connect(hold_, &QPushButton::clicked, this, [this] { if (Req* r = target_waiting()) set_hold(*r, !r->held); });
        connect(pin_, &QPushButton::clicked, this, [this] { if (Req* r = target_running()) set_pin(*r, !r->pinned); });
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
        connect(&core_sock_, &QTcpSocket::disconnected, this, [this] { core_buf_.clear(); });
        auto* tick = new QTimer(this);
        connect(tick, &QTimer::timeout, this, [this] { on_tick(); });
        tick->start(1000);
        say(QString("df_gate: modules connect to 127.0.0.1:%1; requests wait for Approve, then go to the DF scheduler %2; allowed sources: %3; "
                    "WAITING expires after %4 s; control port %5")
                .arg(listen_port).arg(df_).arg(allowed_text()).arg(expire_s_).arg(control_port));
        listen_port_ = listen_port;
        say(QString("df_gate D2: mode %1, priority %2 (file %3)").arg(auto_ ? "AUTO" : "MANUAL").arg(prio_text()).arg(prio_file_));
        connect_core();
        refresh();
    }

private:
    QString allowed_text() const { QStringList l; for (int s : allow_) l << QString("%1 (%2)").arg(src_name(s)).arg(s); return l.join(", "); }

    // ---------------------------------------------------------------- D2: priority + AUTO
    QString prio_text() const { QStringList l; for (int s : prio_) l << src_name(s); return l.join(" > "); }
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
    void load_prio() {
        prio_ = {4, 6, 7, 2};                        // HemP 2026-12-11: drone > radar > cellular (IMSI) > terrestrial; AUTO
        auto_ = true;
        QFile f(prio_file_);
        if (!f.open(QIODevice::ReadOnly | QIODevice::Text)) { say("priority file " + prio_file_ + " not found: defaults, file written now"); save_prio(); return; }
        while (!f.atEnd()) {
            QString ln = QString::fromUtf8(f.readLine());
            if (ln.contains('#')) ln = ln.left(ln.indexOf('#'));
            const int eq = ln.indexOf('=');
            if (eq < 0) continue;
            const QString k = ln.left(eq).trimmed(), v = ln.mid(eq + 1).trimmed();
            QString err; std::vector<int> o;
            if (k == "mode" && (v == "auto" || v == "manual")) auto_ = v == "auto";
            else if (k == "order" && parse_order(v, o, err)) prio_ = o;
            else say("priority file " + prio_file_ + ": line ignored: " + ln.trimmed() + (err.isEmpty() ? "" : " (" + err + ")"));
        }
    }
    void save_prio() {
        QFile f(prio_file_ + ".new");
        if (!f.open(QIODevice::WriteOnly | QIODevice::Text)) { say("cannot write " + prio_file_ + ".new"); return; }
        QStringList l; for (int s : prio_) l << QString(SRC_NAMES[s]).toLower();
        f.write(QString("# df_gate D2 (written by df_gate; edit live in its window or on its control port 5812)\n"
                        "# mode  = auto   : approve WAITING requests at once by priority, one DF at a time, a higher priority pre-empts\n"
                        "#         manual : nothing goes to DF without the user's Approve\n"
                        "# order = sources, highest priority first (drone, radar, imsi / cellular, terrestrial, ...)\n"
                        "mode = %1\norder = %2\n").arg(auto_ ? "auto" : "manual").arg(l.join(',')).toUtf8());
        f.close();
        QFile::remove(prio_file_);
        if (!QFile::rename(prio_file_ + ".new", prio_file_)) say("cannot replace " + prio_file_);
    }
    void set_mode(bool on, const QString& who) {
        if (auto_ == on) return;
        auto_ = on; save_prio();
        say(QString("mode %1 (by %2)").arg(on ? "AUTO" : "MANUAL").arg(who));
        refresh(); auto_step();
    }
    void set_order(const std::vector<int>& o, const QString& who) {
        prio_ = o; save_prio();
        say(QString("priority %1 (by %2)").arg(prio_text()).arg(who));
        refresh(); auto_step();
    }
    void move_prio(int d) {
        const int i = prio_list_->currentRow(), j = i + d;
        if (i < 0 || j < 0 || j >= (int)prio_.size()) return;
        std::vector<int> o = prio_; std::swap(o[i], o[j]);
        set_order(o, "the user (button)");
        prio_list_->setCurrentRow(j);
    }
    Req* running() { for (auto& [id, r] : reqs_) if (r.state == "DF RUNNING" || r.state == "CONNECTING") return &r; return nullptr; }
    Req* best_waiting(bool include_held = false) {
        Req* b = nullptr;
        for (auto& [id, r] : reqs_)
            if (r.state == "WAITING" && (include_held || !r.held) && (!b || rank(r) < rank(*b) || (rank(r) == rank(*b) && r.id < b->id))) b = &r;
        return b;
    }
    // AUTO: one DF request at a time; start the best waiting one, or pre-empt a running one of LOWER priority (never a pinned one)
    void auto_step() {
        if (!auto_) return;
        Req* b = best_waiting();
        if (!b) return;
        Req* run = running();
        if (!run) {
            say(QString("AUTO: request #%1 %2 %3 MHz approved (priority %4 of %5, nothing running)").arg(b->id).arg(src_name(b->src))
                    .arg(b->cf / 1e6, 0, 'f', 4).arg(rank(*b) + 1).arg(prio_.size()));
            approve(*b);
            return;
        }
        if (run->pinned || rank(*b) >= rank(*run)) return;
        say(QString("AUTO: request #%1 %2 (priority %3) pre-empts running #%4 %5 (priority %6); #%4 goes back to WAITING")
                .arg(b->id).arg(src_name(b->src)).arg(rank(*b) + 1).arg(run->id).arg(src_name(run->src)).arg(rank(*run) + 1));
        preempt(*run);
        approve(*b);
    }
    void preempt(Req& r) {                           // end its DF (the scheduler finishes a request whose connection closes), keep it
        if (r.up) { r.up->disconnect(this); r.up->abort(); r.up->deleteLater(); r.up = nullptr; }
        r.ubuf.clear();
        r.state = "WAITING"; r.seen_active = false; r.need_fall = false; r.last = QDateTime::currentDateTime(); r.preempted++;
        refresh();
    }
    void user_approve(Req& r) {                      // the user always wins: starts now, pre-empts whatever runs, pinned
        if (r.state != "WAITING") return;
        if (Req* run = running()) {
            say(QString("user approved #%1: running #%2 goes back to WAITING").arg(r.id).arg(run->id));
            preempt(*run);
            run->held = auto_;                       // AUTO must not restart it over the user's choice; Release to let it resume
        }
        r.pinned = true; r.held = false;
        approve(r);
    }
    void set_hold(Req& r, bool on) {
        if (r.state != "WAITING" || r.held == on) return;
        r.held = on; say(QString("request #%1 %2 by the user").arg(r.id).arg(on ? "HELD" : "released"));
        refresh(); auto_step();
    }
    void set_pin(Req& r, bool on) {
        if ((r.state != "DF RUNNING" && r.state != "CONNECTING") || r.pinned == on) return;
        r.pinned = on; say(QString("request #%1 %2 by the user").arg(r.id).arg(on ? "PINNED" : "unpinned"));
        refresh(); auto_step();
    }
    void to_mon(const QString& who) {                // end the running DF and stop AUTO: monitoring stays until the user acts
        auto_ = false; save_prio();
        if (Req* run = running()) end(*run, "ENDED");
        say(QString("back to MON, mode MANUAL (by %1)").arg(who));
        refresh();
    }
    void connect_core() {
        if (core_sock_.state() != QAbstractSocket::UnconnectedState) return;
        const int c = core_.lastIndexOf(':');
        core_sock_.connectToHost(core_.left(c), (quint16)core_.mid(c + 1).toInt());
    }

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
            say(QString("request #%1 from %2: %3 MHz REFUSED (only %4 may ask for DF)").arg(r.id).arg(src_name(src)).arg(cf / 1e6, 0, 'f', 4).arg(allowed_text()));
            reqs_[r.id] = r;
            refresh();
            return;
        }
        for (auto& [id, r] : reqs_)                       // D2: a repeat (same source, CF within 1 MHz) of a waiting / running row: counted there
            if (r.src == src && std::fabs(r.cf - cf) < 1e6 && (r.state == "WAITING" || r.state == "DF RUNNING" || r.state == "CONNECTING")) {
                r.count++; r.last = now;
                if (r.state == "WAITING") { r.pkt = pkt; r.mod = mod; }
                refresh();
                return;
            }
        Req r;
        r.id = ++next_req_; r.mod = mod; r.src = src; r.cf = cf; r.pkt = pkt; r.first = r.last = now; r.state = "WAITING";
        say(QString("request #%1 from %2 (priority %3): DF on %4 MHz WAITING%5").arg(r.id).arg(src_name(src)).arg(rank(r) + 1)
                .arg(cf / 1e6, 0, 'f', 4).arg(auto_ ? "" : " for the user's permission"));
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
            else if (r.state == "DF RUNNING") end(r, "MODULE GONE");      // as without the gate: DF ends a request whose module left
        }
        refresh();
        auto_step();
    }

    void approve(Req& r) {
        if (r.state != "WAITING") return;
        const int rid = r.id, c = df_.lastIndexOf(':');
        r.up = new QTcpSocket(this);
        r.state = "CONNECTING";
        r.seen_active = false;
        r.need_fall = false;                         // D2: a pre-empted request on the SAME CF: its DF end is not ours
        for (auto& [id, o] : reqs_) if (o.id != r.id && o.preempted && o.state == "WAITING" && std::fabs(o.cf - r.cf) < 1e6 && df_active_) r.need_fall = true;
        r.approved = QDateTime::currentDateTime();
        say(QString("request #%1 APPROVED%2: %3 MHz to the DF scheduler %4").arg(rid).arg(r.pinned ? " by the user (pinned)" : " (AUTO)").arg(r.cf / 1e6, 0, 'f', 4).arg(df_));
        connect(r.up, &QTcpSocket::connected, this, [this, rid] {
            auto it = reqs_.find(rid);
            if (it == reqs_.end() || !it->second.up) return;
            it->second.up->write(it->second.pkt);
            it->second.state = "DF RUNNING";
            say(QString("request #%1 sent: DF starts (monitoring pauses)").arg(rid));
            refresh();
        });
        connect(r.up, &QTcpSocket::readyRead, this, [this, rid] { on_df_data(rid); });
        connect(r.up, &QTcpSocket::errorOccurred, this, [this, rid](QAbstractSocket::SocketError) {
            auto it = reqs_.find(rid);
            if (it == reqs_.end() || it->second.state != "CONNECTING") return;
            say(QString("request #%1: DF scheduler %2 unreachable: %3").arg(rid).arg(df_).arg(it->second.up->errorString()));
            it->second.up->deleteLater();
            it->second.up = nullptr;
            it->second.state = "DF UNREACHABLE";
            refresh();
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
    void end(Req& r, const QString& why) {
        if (r.up) {
            r.up->disconnect(this);
            r.up->abort();
            r.up->deleteLater();
            r.up = nullptr;
        }
        if (r.state == "DF RUNNING" || r.state == "CONNECTING") {
            r.state = why;
            say(QString("request #%1 %2 (%3 AoA answers)").arg(r.id).arg(why).arg(r.answers));
        }
        refresh();
    }
    void clear_finished() {
        for (auto it = reqs_.begin(); it != reqs_.end();)
            if (it->second.state != "WAITING" && it->second.state != "DF RUNNING" && it->second.state != "CONNECTING") it = reqs_.erase(it);
            else ++it;
        refresh();
    }

    void on_core() {
        core_buf_ += core_sock_.readAll();
        int nl;
        while ((nl = core_buf_.indexOf('\n')) >= 0) {
            const QJsonObject o = QJsonDocument::fromJson(core_buf_.left(nl)).object();
            core_buf_.remove(0, nl + 1);
            if (o.value("type").toString() != "status") continue;
            core_seen_ = true;
            const bool was = df_active_;
            df_active_ = o.value("df_active").toBool();
            // D2 (HW 2026-12-11): DF can stay "active" straight from a pre-empted request into the next (the core is still paused
            // while it leaves DF), so a request counts as seen only when the core's df_cf is ITS CF
            const double dcf = o.contains("df_cf") ? o.value("df_cf").toDouble() : -1.0;
            if (df_active_)
                for (auto& [id, r] : reqs_)
                    if (r.state == "DF RUNNING" && !r.need_fall && dcf > 0 && std::fabs(dcf - r.cf) < 1e6) r.seen_active = true;
            if (was && !df_active_) {                       // DF finished its cycles and gave the radio back to monitoring
                for (auto& [id, r] : reqs_) {
                    if (r.state == "DF RUNNING" && r.seen_active) end(r, "DONE");
                    else if (r.need_fall) r.need_fall = false;      // that was the pre-empted request's end, not ours
                }
            }
            if (was != df_active_) { refresh(); auto_step(); }
        }
        if (core_buf_.size() > (8 << 20)) core_buf_.clear();
    }
    void on_tick() {
        connect_core();
        const QDateTime now = QDateTime::currentDateTime();
        bool ch = false;
        for (auto& [id, r] : reqs_)
            if (r.state == "WAITING" && r.last.secsTo(now) > expire_s_) {
                r.state = "EXPIRED";
                say(QString("request #%1 EXPIRED (no repeat for %2 s, not approved)").arg(id).arg(expire_s_));
                ch = true;
            }
        for (auto& [id, r] : reqs_)
            if (r.need_fall && r.approved.secsTo(now) > 15) {    // the old DF never showed its end: from now on the core's edges are ours
                r.need_fall = false;
                say(QString("request #%1: no DF end seen 15 s after the pre-emption: the next DF end is this request's").arg(id));
            }
        if (ch) refresh(); else refresh_status();
        auto_step();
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
                    QJsonArray arr;
                    for (auto& [id, r] : reqs_)
                        arr.append(QJsonObject{{"id", id}, {"state", r.state}, {"from", src_name(r.src)}, {"cf_hz", r.cf}, {"requests", r.count},
                                               {"answers", r.answers}, {"az", std::isnan(r.az) ? QJsonValue() : QJsonValue(r.az)},
                                               {"el", std::isnan(r.el) ? QJsonValue() : QJsonValue(r.el)}, {"priority", rank(r) + 1},
                                               {"held", r.held}, {"pinned", r.pinned}, {"preempted", r.preempted}});
                    QJsonArray pr; for (int src : prio_) pr.append(src_name(src));
                    a = {{"ok", true}, {"df_active", df_active_}, {"mode", auto_ ? "auto" : "manual"}, {"priority", pr}, {"requests", arr}};
                } else if ((cmd == "approve" || cmd == "reject" || cmd == "end") && w.size() == 2 && reqs_.count(w[1].toInt())) {
                    Req& r = reqs_[w[1].toInt()];
                    const QString before = r.state;
                    if (cmd == "approve") user_approve(r); else if (cmd == "reject") { reject(r); auto_step(); } else { end(r, "ENDED"); auto_step(); }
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
                } else if (cmd == "tomon") {
                    to_mon("the control port");
                    a = {{"ok", true}, {"mode", "manual"}};
                } else a = {{"ok", false}, {"error", "commands: list | approve ID | reject ID | end ID | hold ID | release ID | pin ID | unpin ID | "
                                                     "mode auto|manual | prio drone,radar,imsi,terrestrial | tomon"}};
                s->write(QJsonDocument(a).toJson(QJsonDocument::Compact) + "\n");
            }
        });
    }

    Req* selected() {
        const auto rows = table_->selectionModel()->selectedRows();
        if (rows.isEmpty()) return nullptr;
        auto it = reqs_.find(table_->item(rows[0].row(), 0)->text().toInt());
        return it == reqs_.end() ? nullptr : &it->second;
    }
    Req* target_waiting() { Req* r = selected(); return r && r->state == "WAITING" ? r : best_waiting(true); }
    Req* target_running() { Req* r = selected(); return r && (r->state == "DF RUNNING" || r->state == "CONNECTING") ? r : running(); }
    void update_buttons() {
        Req* w = target_waiting();
        Req* run = target_running();
        const QString wn = w ? QString(" #%1").arg(w->id) : QString(), rn = run ? QString(" #%1").arg(run->id) : QString();
        approve_->setEnabled(w); approve_->setText("Approve" + wn + ": switch to DF");
        reject_->setEnabled(w); reject_->setText("Reject" + wn);
        hold_->setEnabled(w); hold_->setText((w && w->held ? "Release" : "Hold") + wn);
        pin_->setEnabled(run); pin_->setText((run && run->pinned ? "Unpin" : "Pin") + rn);
        end_->setEnabled(run); end_->setText(run ? "End DF of" + rn : QString("End DF"));
    }
    void refresh() {
        const int keep = selected() ? selected()->id : -1;
        table_->setRowCount((int)reqs_.size());
        int row = 0, waiting = 0, running = 0;
        for (auto it = reqs_.rbegin(); it != reqs_.rend(); ++it, ++row) {     // newest first
            const Req& r = it->second;
            waiting += r.state == "WAITING";
            running += r.state == "DF RUNNING";
            QString st = r.state;
            if (r.held) st += " (held)";
            if (r.pinned) st += " (pinned)";
            if (r.preempted) st += QString(" (pre-empted %1x)").arg(r.preempted);
            const QStringList v = {QString::number(r.id), st, src_name(r.src), QString::number(rank(r) + 1), QString::number(r.cf / 1e6, 'f', 4),
                                   r.first.toString("HH:mm:ss"), r.last.toString("HH:mm:ss"), QString::number(r.count), QString::number(r.answers),
                                   std::isnan(r.az) ? QString("-") : QString("%1 / %2 deg").arg(r.az, 0, 'f', 1).arg(r.el, 0, 'f', 1)};
            for (int c = 0; c < v.size(); ++c) {
                auto* item = new QTableWidgetItem(v[c]);
                if (r.state == "WAITING") item->setBackground(QColor(255, 210, 120));
                else if (r.state == "DF RUNNING" || r.state == "CONNECTING") item->setBackground(QColor(150, 220, 150));
                else if (r.state == "REFUSED" || r.state == "DF UNREACHABLE") item->setForeground(QColor(170, 40, 40));
                else item->setForeground(QColor(120, 120, 120));
                table_->setItem(row, c, item);
            }
            if (r.id == keep) table_->selectRow(row);
        }
        table_->resizeColumnsToContents();
        mode_->setText(auto_ ? "Mode: AUTO (click for MANUAL)" : "Mode: MANUAL (click for AUTO)");
        {   const int cur = prio_list_->currentRow();
            prio_list_->clear();
            for (size_t i = 0; i < prio_.size(); ++i) prio_list_->addItem(QString("%1. %2").arg(i + 1).arg(src_name(prio_[i])));
            if (cur >= 0 && cur < prio_list_->count()) prio_list_->setCurrentRow(cur); }
        info_->setText(auto_
            ? QString("Modules send their DF requests here (port %1). <b>AUTO</b>: requests start at once by priority, one at a time; a higher "
                      "priority pre-empts the running one (it goes back to WAITING). Your Approve / Pin / Hold / Reject / End always win. "
                      "Allowed: %2.").arg(listen_port_).arg(allowed_text())
            : QString("Modules send their DF requests here (port %1). <b>MANUAL: nothing switches to DF until you press Approve.</b> "
                      "Allowed: %2; every other source is refused. End stops the DF of a running request.").arg(listen_port_).arg(allowed_text()));
        if (waiting && !auto_) banner_->setText(QString("<span style='color:#b35c00'>%1 DF request(s) waiting for your permission</span>").arg(waiting));
        else if (waiting && !running) banner_->setText(QString("<span style='color:#b35c00'>%1 DF request(s) waiting (held, or AUTO starting)</span>").arg(waiting));
        else if (running) banner_->setText("<span style='color:#1d7a1d'>DF running (monitoring paused)</span>");
        else banner_->setText("No DF request waiting");
        update_buttons();
        refresh_status();
    }
    void refresh_status() {
        status_->setText(QString("modules connected: %1  |  core %2  |  DF %3")
                             .arg(mods_.size())
                             .arg(core_sock_.state() == QAbstractSocket::ConnectedState ? (core_seen_ ? "connected" : "connected (no status yet)") : "NOT connected")
                             .arg(df_active_ ? "ACTIVE: monitoring paused" : "idle: monitoring runs"));
    }

    QString df_, core_;
    std::set<int> allow_;
    double expire_s_;
    QTcpServer server_, control_;
    QTcpSocket core_sock_;
    QByteArray core_buf_;
    bool df_active_ = false, core_seen_ = false;
    std::map<int, std::unique_ptr<ModConn>> mods_;
    std::map<int, Req> reqs_;
    int next_mod_ = 0, next_req_ = 0;
    QLabel *banner_, *info_, *status_;
    QTableWidget* table_;
    QPushButton *approve_, *reject_, *end_, *clear_, *hold_, *pin_, *tomon_, *mode_, *up_, *down_;
    QListWidget* prio_list_;
    QString prio_file_;
    std::vector<int> prio_;
    bool auto_ = true;
    quint16 listen_port_ = 0;
};
}  // namespace

static volatile std::sig_atomic_t g_stop = 0;
static void on_stop_signal(int) { g_stop = 1; }

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    quint16 listen = 5811, control = 5812;
    QString df = "127.0.0.1:5801", core = "127.0.0.1:5310";
    std::set<int> allow = {2};                    // user 2026-11-30: only Terrestrial
    double expire = 300;
    QString prio_file = "../config/df_priority.conf";   // D2 (run from DF/df_gate, as run_all.sh does)
    const QStringList a = app.arguments();
    for (int i = 1; i < a.size(); ++i) {
        auto next = [&]() -> QString { if (i + 1 >= a.size()) { std::fprintf(stderr, "%s needs a value\n", qPrintable(a[i])); std::exit(2); } return a[++i]; };
        if (a[i] == "--listen") listen = (quint16)next().toInt();
        else if (a[i] == "--df") df = next();
        else if (a[i] == "--core") core = next();
        else if (a[i] == "--expire") expire = next().toDouble();
        else if (a[i] == "--control") control = (quint16)next().toInt();
        else if (a[i] == "--prio-file") prio_file = next();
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
    Gate g(listen, df, core, allow, expire, control, prio_file);
    g.show();
    return app.exec();
}
