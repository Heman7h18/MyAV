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
//          --expire S [300] (a WAITING request with no repeat for this long expires)  --control PORT [5812] (0 = off)
// Control port (127.0.0.1 only, one command per line, JSON answer): list | approve ID | reject ID | end ID
#include <QApplication>
#include <QDateTime>
#include <QFont>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QHostAddress>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QPushButton>
#include <QTableWidget>
#include <QTcpServer>
#include <QTcpSocket>
#include <QTimer>
#include <QVBoxLayout>
#include <QWidget>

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
};

class Gate : public QWidget {
public:
    Gate(quint16 listen_port, QString df, QString core, std::set<int> allow, double expire_s, quint16 control_port)
        : df_(df), core_(core), allow_(allow), expire_s_(expire_s) {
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
        table_ = new QTableWidget(0, 9, this);
        table_->setHorizontalHeaderLabels({"#", "state", "from", "CF (MHz)", "first", "last", "requests", "AoA answers", "last AZ / EL"});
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
        for (auto* b : {approve_, reject_, end_, clear_}) row->addWidget(b);
        row->addStretch(1);
        lay->addLayout(row);
        status_ = new QLabel(this);
        lay->addWidget(status_);
        resize(1100, 560);

        connect(approve_, &QPushButton::clicked, this, [this] { if (Req* r = selected()) approve(*r); });
        connect(reject_, &QPushButton::clicked, this, [this] { if (Req* r = selected()) reject(*r); });
        connect(end_, &QPushButton::clicked, this, [this] { if (Req* r = selected()) end(*r, "ENDED"); });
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
        info_->setText(QString("Modules send their DF requests here (port %1). <b>Nothing switches to DF until you press Approve.</b> "
                               "Allowed: %2; every other source is refused. End stops the DF of a running request.")
                           .arg(listen_port).arg(allowed_text()));
        connect_core();
        refresh();
    }

private:
    QString allowed_text() const { QStringList l; for (int s : allow_) l << QString("%1 (%2)").arg(src_name(s)).arg(s); return l.join(", "); }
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
        for (auto& [id, r] : reqs_)                       // the same module repeating a WAITING request: one row, counted
            if (r.mod == mod && r.state == "WAITING" && std::fabs(r.cf - cf) < 1e3) {
                r.count++; r.last = now; r.pkt = pkt;
                refresh();
                return;
            }
        Req r;
        r.id = ++next_req_; r.mod = mod; r.src = src; r.cf = cf; r.pkt = pkt; r.first = r.last = now; r.state = "WAITING";
        say(QString("request #%1 from %2: DF on %3 MHz WAITING for the user's permission").arg(r.id).arg(src_name(src)).arg(cf / 1e6, 0, 'f', 4));
        reqs_[r.id] = r;
        refresh();
        QApplication::beep();
        QApplication::alert(this);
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
    }

    void approve(Req& r) {
        if (r.state != "WAITING") return;
        const int rid = r.id, c = df_.lastIndexOf(':');
        r.up = new QTcpSocket(this);
        r.state = "CONNECTING";
        say(QString("request #%1 APPROVED by the user: %2 MHz to the DF scheduler %3").arg(rid).arg(r.cf / 1e6, 0, 'f', 4).arg(df_));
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
            if (df_active_) for (auto& [id, r] : reqs_) if (r.state == "DF RUNNING") r.seen_active = true;
            if (was && !df_active_)                         // DF finished its cycles and gave the radio back to monitoring
                for (auto& [id, r] : reqs_)
                    if (r.state == "DF RUNNING" && r.seen_active) end(r, "DONE");
            if (was != df_active_) refresh();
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
        if (ch) refresh(); else refresh_status();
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
                                               {"el", std::isnan(r.el) ? QJsonValue() : QJsonValue(r.el)}});
                    a = {{"ok", true}, {"df_active", df_active_}, {"requests", arr}};
                } else if ((cmd == "approve" || cmd == "reject" || cmd == "end") && w.size() == 2 && reqs_.count(w[1].toInt())) {
                    Req& r = reqs_[w[1].toInt()];
                    const QString before = r.state;
                    if (cmd == "approve") approve(r); else if (cmd == "reject") reject(r); else end(r, "ENDED");
                    a = {{"ok", r.state != before}, {"id", r.id}, {"state", r.state}};
                } else a = {{"ok", false}, {"error", "commands: list | approve ID | reject ID | end ID"}};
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
    void update_buttons() {
        Req* r = selected();
        approve_->setEnabled(r && r->state == "WAITING");
        reject_->setEnabled(r && r->state == "WAITING");
        end_->setEnabled(r && (r->state == "DF RUNNING" || r->state == "CONNECTING"));
    }
    void refresh() {
        const int keep = selected() ? selected()->id : -1;
        table_->setRowCount((int)reqs_.size());
        int row = 0, waiting = 0, running = 0;
        for (auto it = reqs_.rbegin(); it != reqs_.rend(); ++it, ++row) {     // newest first
            const Req& r = it->second;
            waiting += r.state == "WAITING";
            running += r.state == "DF RUNNING";
            const QStringList v = {QString::number(r.id), r.state, src_name(r.src), QString::number(r.cf / 1e6, 'f', 4),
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
        if (waiting) banner_->setText(QString("<span style='color:#b35c00'>%1 DF request(s) waiting for your permission</span>").arg(waiting));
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
    QPushButton *approve_, *reject_, *end_, *clear_;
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
    const QStringList a = app.arguments();
    for (int i = 1; i < a.size(); ++i) {
        auto next = [&]() -> QString { if (i + 1 >= a.size()) { std::fprintf(stderr, "%s needs a value\n", qPrintable(a[i])); std::exit(2); } return a[++i]; };
        if (a[i] == "--listen") listen = (quint16)next().toInt();
        else if (a[i] == "--df") df = next();
        else if (a[i] == "--core") core = next();
        else if (a[i] == "--expire") expire = next().toDouble();
        else if (a[i] == "--control") control = (quint16)next().toInt();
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
    Gate g(listen, df, core, allow, expire, control);
    g.show();
    return app.exec();
}
