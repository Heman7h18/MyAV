// df_console.cpp - see df_console.hpp
#include "df_console.hpp"

#include "df_packets.hpp"
#include "sky_view.hpp"

#include <QButtonGroup>
#include <QDateTime>
#include <QFile>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QJsonArray>
#include <QJsonDocument>
#include <QLabel>
#include <QListWidget>
#include <QPushButton>
#include <QRadioButton>
#include <QSignalBlocker>
#include <QSpinBox>
#include <QSplitter>
#include <QTableWidget>
#include <QTimer>
#include <QVBoxLayout>

#include <algorithm>
#include <cmath>
#include <vector>

namespace {
const char* const SRC_NAMES[] = {"scheduler", "GNSS", "terrestrial", "AIRMARIN", "DRONE", "RA", "RADAR", "IMSI", "SATCOM"};
QString src_name(int s) { return s >= 0 && s < 9 ? QString(SRC_NAMES[s]) : QString("src %1").arg(s); }
QString mhz(double hz) { return QString::number(hz / 1e6, 'f', 3); }
QString angle(const QJsonValue& v) { return v.isDouble() ? QString::number(v.toDouble(), 'f', 1) : QString("-"); }
bool running_state(const QString& s) { return s == "DF RUNNING" || s == "CONNECTING"; }

void split_addr(const QString& a, QString& host, quint16& port) {
    const int c = a.lastIndexOf(':');
    host = a.left(c);
    port = quint16(a.mid(c + 1).toInt());
}
QLabel* pill(QWidget* p) {
    auto* l = new QLabel(p);
    l->setMargin(4);
    return l;
}
void set_pill(QLabel* l, const QString& text, bool ok) {
    l->setText(text);
    l->setStyleSheet(ok ? "QLabel{background:#dff3df;color:#1d5e1d;border-radius:4px}"
                        : "QLabel{background:#f6dcdc;color:#8a1f1f;border-radius:4px}");
}
QTableWidget* make_table(QWidget* p, const QStringList& head) {
    auto* t = new QTableWidget(0, head.size(), p);
    t->setHorizontalHeaderLabels(head);
    t->setSelectionBehavior(QAbstractItemView::SelectRows);
    t->setSelectionMode(QAbstractItemView::SingleSelection);
    t->setEditTriggers(QAbstractItemView::NoEditTriggers);
    t->verticalHeader()->setVisible(false);
    t->horizontalHeader()->setStretchLastSection(true);
    return t;
}
}  // namespace

DfConsole::DfConsole(QString gate, QString status, QString sub) : gate_addr_(gate), status_addr_(status), sub_addr_(sub) {
    setWindowTitle("DF console (MAIN_APP)");
    auto* top = new QVBoxLayout(this);

    // ---- header: state badge + connections
    {
        auto* h = new QHBoxLayout();
        badge_ = new QLabel(this);
        QFont f = badge_->font();
        f.setPointSize(f.pointSize() + 5);
        f.setBold(true);
        badge_->setFont(f);
        badge_->setMargin(6);
        h->addWidget(badge_, 1);
        gate_lbl_ = pill(this);
        core_lbl_ = pill(this);
        sched_lbl_ = pill(this);
        aoa_lbl_ = pill(this);
        for (auto* l : {gate_lbl_, core_lbl_, sched_lbl_, aoa_lbl_}) h->addWidget(l);
        top->addLayout(h);
    }

    auto* split = new QSplitter(Qt::Horizontal, this);
    top->addWidget(split, 1);

    // ---- left: switch + priority
    auto* left = new QWidget(split);
    auto* ll = new QVBoxLayout(left);
    ll->setContentsMargins(0, 0, 0, 0);
    {
        auto* g = new QGroupBox("1. MON <-> DF switch", left);
        auto* v = new QVBoxLayout(g);
        auto_rb_ = new QRadioButton("Automatic: DF after every", g);
        manual_rb_ = new QRadioButton("Manual: DF only when you Approve a request", g);
        auto* grp = new QButtonGroup(g);
        grp->addButton(auto_rb_);
        grp->addButton(manual_rb_);
        auto* row = new QHBoxLayout();
        cycles_sb_ = new QSpinBox(g);
        cycles_sb_->setRange(0, 1000);
        cycles_sb_->setToolTip("0 = no cycle wait: a request goes to DF at once");
        row->addWidget(auto_rb_);
        row->addWidget(cycles_sb_);
        row->addWidget(new QLabel("drone cycles", g));
        row->addStretch(1);
        v->addLayout(row);
        v->addWidget(manual_rb_);
        cycle_lbl_ = new QLabel(g);
        cycle_lbl_->setWordWrap(true);
        v->addWidget(cycle_lbl_);
        ll->addWidget(g);
        connect(auto_rb_, &QRadioButton::clicked, this, [this] { gate_send("mode auto"); });
        connect(manual_rb_, &QRadioButton::clicked, this, [this] { gate_send("mode manual"); });
        connect(cycles_sb_, &QSpinBox::editingFinished, this, [this] {
            if (cycles_sb_->value() != list_.value("cycles").toObject().value("every").toInt())
                gate_send(QString("cycles %1").arg(cycles_sb_->value()));
        });
    }
    {
        auto* g = new QGroupBox("2. Priority", left);
        auto* v = new QVBoxLayout(g);
        {   // order (highest first) with Up / Down, and the looks per round: both for Default and Custom
            auto* orow = new QHBoxLayout();
            auto* ol = new QLabel("Order\n(highest\nfirst):", g);
            ol->setAlignment(Qt::AlignTop | Qt::AlignLeft);
            orow->addWidget(ol);
            order_ = new QListWidget(g);
            order_->setFixedHeight(order_->fontMetrics().height() * 3 + 18);
            order_->setToolTip("Which waiting bands a DF run takes first, and the DF scheduler's track order");
            orow->addWidget(order_, 1);
            auto* ob = new QVBoxLayout();
            order_up_ = new QPushButton("Up", g);
            order_down_ = new QPushButton("Down", g);
            ob->addWidget(order_up_);
            ob->addWidget(order_down_);
            ob->addStretch(1);
            orow->addLayout(ob);
            v->addLayout(orow);
            auto* lrow = new QHBoxLayout();
            lrow->addWidget(new QLabel("Looks per round: drone", g));
            looks_d_ = new QSpinBox(g);
            looks_o_ = new QSpinBox(g);
            for (auto* sb : {looks_d_, looks_o_}) sb->setRange(1, 100);
            looks_d_->setToolTip("Looks in a row at each drone source, every track round");
            looks_o_->setToolTip("Looks in a row at each GNSS / IMSI source, every track round");
            lrow->addWidget(looks_d_);
            lrow->addWidget(new QLabel("other", g));
            lrow->addWidget(looks_o_);
            lrow->addStretch(1);
            v->addLayout(lrow);
            connect(order_up_, &QPushButton::clicked, this, [this] { move_order(-1); });
            connect(order_down_, &QPushButton::clicked, this, [this] { move_order(+1); });
            connect(order_, &QListWidget::currentRowChanged, this, [this](int r) {
                order_up_->setEnabled(order_->isEnabled() && r > 0);
                order_down_->setEnabled(order_->isEnabled() && r >= 0 && r + 1 < order_->count());
            });
            connect(looks_d_, &QSpinBox::editingFinished, this, [this] { send_looks(); });
            connect(looks_o_, &QSpinBox::editingFinished, this, [this] { send_looks(); });
        }
        def_rb_ = new QRadioButton("Default: every waiting band, in this order", g);
        custom_rb_ = new QRadioButton("Custom: only the group and bands below", g);
        auto* grp = new QButtonGroup(g);
        grp->addButton(def_rb_);
        grp->addButton(custom_rb_);
        prio_lbl_ = new QLabel(g);                    // what the DF scheduler reports it uses (order and looks)
        prio_lbl_->setWordWrap(true);
        prio_lbl_->setStyleSheet("QLabel{color:#555}");
        v->addWidget(prio_lbl_);
        v->addWidget(def_rb_);
        v->addWidget(custom_rb_);
        auto* row = new QHBoxLayout();
        row->addSpacing(20);
        row->addWidget(new QLabel("Group:", g));
        g_drone_ = new QRadioButton("drone", g);
        g_other_ = new QRadioButton("other (GNSS + IMSI)", g);
        g_all_ = new QRadioButton("all", g);
        auto* gg = new QButtonGroup(g);
        for (auto* b : {g_drone_, g_other_, g_all_}) { gg->addButton(b); row->addWidget(b); }
        row->addStretch(1);
        v->addLayout(row);
        auto* bl = new QLabel("Bands to DF (from the requests received; none ticked = all bands):", g);
        bl->setIndent(20);
        bl->setWordWrap(true);
        v->addWidget(bl);
        bands_ = new QListWidget(g);
        bands_->setMinimumHeight(90);
        v->addWidget(bands_, 1);
        ll->addWidget(g, 1);
        connect(def_rb_, &QRadioButton::clicked, this, [this] { gate_send("priority default"); refresh_priority(false); });
        connect(custom_rb_, &QRadioButton::clicked, this, [this] { gate_send("priority custom"); refresh_priority(false); });
        connect(g_drone_, &QRadioButton::clicked, this, [this] { gate_send("custom group drone"); });
        connect(g_other_, &QRadioButton::clicked, this, [this] { gate_send("custom group other"); });
        connect(g_all_, &QRadioButton::clicked, this, [this] { gate_send("custom group all"); });
        connect(bands_, &QListWidget::itemChanged, this, [this] { send_bands(); });
    }

    // ---- middle: the request queue
    auto* mid = new QGroupBox("3. DF requests (df_gate)", split);
    {
        auto* v = new QVBoxLayout(mid);
        queue_ = make_table(mid, {"#", "Band (MHz)", "From", "Group", "State", "Asks", "Run", "AZ / EL"});
        v->addWidget(queue_, 1);
        auto* row = new QHBoxLayout();
        approve_ = new QPushButton("Approve", mid);
        reject_ = new QPushButton("Reject", mid);
        hold_ = new QPushButton("Hold", mid);
        end_ = new QPushButton("End", mid);
        approve_->setToolTip("DF on this band now (ends the run in progress)");
        hold_->setToolTip("Automatic mode leaves a held request waiting (Release undoes it)");
        end_->setToolTip("End the DF of this band only");
        for (auto* b : {approve_, reject_, hold_, end_}) row->addWidget(b);
        row->addStretch(1);
        v->addLayout(row);
        connect(approve_, &QPushButton::clicked, this, [this] { row_command("approve", true); });
        connect(reject_, &QPushButton::clicked, this, [this] { row_command("reject", true); });
        connect(hold_, &QPushButton::clicked, this, [this] {
            const int id = target(true);
            for (const auto& v : list_.value("requests").toArray())
                if (v.toObject().value("id").toInt() == id) { row_command(v.toObject().value("held").toBool() ? "release" : "hold", true); return; }
        });
        connect(end_, &QPushButton::clicked, this, [this] { row_command("end", false); });
        connect(queue_, &QTableWidget::itemSelectionChanged, this, [this] { refresh_queue(); });
    }

    // ---- right: the current run
    auto* right = new QGroupBox("4. Current DF run", split);
    {
        auto* v = new QVBoxLayout(right);
        run_lbl_ = new QLabel(right);
        QFont f = run_lbl_->font();
        f.setBold(true);
        run_lbl_->setFont(f);
        phase_lbl_ = new QLabel(right);
        bands_lbl_ = new QLabel(right);
        bands_lbl_->setWordWrap(true);
        bands_lbl_->setTextFormat(Qt::RichText);
        v->addWidget(run_lbl_);
        v->addWidget(phase_lbl_);
        v->addWidget(bands_lbl_);
        auto* rs = new QSplitter(Qt::Vertical, right);
        track_ = make_table(rs, {"Source", "Band (MHz)", "From", "Group", "Looks", "Answers", "AZ / EL (deg)", "Misses", "Now"});
        sky_ = new SkyView(rs);
        auto* aw = new QWidget(rs);                  // every AZ / EL answer (sub port), kept after DF ends
        auto* av = new QVBoxLayout(aw);
        av->setContentsMargins(0, 4, 0, 0);
        answers_lbl_ = new QLabel(aw);
        answers_tbl_ = make_table(aw, {"Time", "Band (MHz)", "From", "Source", "AZ (deg)", "EL (deg)", "Sched. req_id"});
        av->addWidget(answers_lbl_);
        av->addWidget(answers_tbl_, 1);
        rs->addWidget(track_);
        rs->addWidget(sky_);
        rs->addWidget(aw);
        rs->setStretchFactor(0, 1);
        rs->setStretchFactor(1, 2);
        rs->setStretchFactor(2, 1);
        v->addWidget(rs, 1);
    }
    split->addWidget(left);
    split->addWidget(mid);
    split->addWidget(right);
    split->setStretchFactor(0, 0);
    split->setStretchFactor(1, 1);
    split->setStretchFactor(2, 1);
    split->setSizes({330, 600, 640});

    // ---- bottom: STOP, back to MON, paused time, last answer
    {
        auto* h = new QHBoxLayout();
        stop_ = new QPushButton("STOP DF", this);
        stop_->setStyleSheet("QPushButton{background:#c62828;color:white;font-weight:bold;padding:8px 22px}"
                             "QPushButton:disabled{background:#d9a3a3}");
        stop_->setToolTip("End the whole DF run now: monitoring resumes, the mode stays as it is");
        tomon_ = new QPushButton("Back to MON (Manual)", this);
        tomon_->setToolTip("End the DF run and switch to Manual: nothing goes to DF until you Approve");
        paused_lbl_ = new QLabel(this);
        note_lbl_ = new QLabel(this);
        note_lbl_->setStyleSheet("QLabel{color:#555}");
        h->addWidget(stop_);
        h->addWidget(tomon_);
        h->addSpacing(16);
        h->addWidget(paused_lbl_);
        h->addStretch(1);
        h->addWidget(note_lbl_);
        top->addLayout(h);
        connect(stop_, &QPushButton::clicked, this, [this] { gate_send("stop"); });
        connect(tomon_, &QPushButton::clicked, this, [this] { gate_send("tomon"); });
    }

    connect(&gate_, &QTcpSocket::readyRead, this, [this] { on_gate_data(); });
    connect(&gate_, &QTcpSocket::connected, this, [this] { note("df_gate connected"); gate_send("list"); });
    connect(&gate_, &QTcpSocket::disconnected, this, [this] {
        pending_.clear();
        gate_buf_.clear();
        list_ = QJsonObject();
        refresh();
    });
    connect(&status_, &QTcpSocket::readyRead, this, [this] { on_status_data(); });
    connect(&status_, &QTcpSocket::disconnected, this, [this] {
        status_buf_.clear();
        st_ = QJsonObject();
        status_seen_ = false;
        refresh();
    });
    connect(&sub_, &QTcpSocket::readyRead, this, [this] { on_sub_data(); });
    connect(&sub_, &QTcpSocket::connected, this, [this] { sub_buf_.clear(); refresh_answers(); });
    connect(&sub_, &QTcpSocket::disconnected, this, [this] { sub_buf_.clear(); refresh_answers(); });   // the answers stay
    auto* t = new QTimer(this);
    connect(t, &QTimer::timeout, this, [this] { tick(); });
    t->start(1000);
    tick();
    refresh();
}

// A connected socket emits "disconnected" while it is destroyed, and the members its handlers use are destroyed before it:
// unhook both sockets first (2026-12-21: "malloc(): unsorted double linked list corrupted" on quit).
DfConsole::~DfConsole() {
    gate_.disconnect(this);
    status_.disconnect(this);
    sub_.disconnect(this);
}

// ---------------------------------------------------------------- connections
void DfConsole::tick() {
    QString h;
    quint16 p;
    if (gate_.state() == QAbstractSocket::UnconnectedState) { split_addr(gate_addr_, h, p); gate_.connectToHost(h, p); }
    if (status_.state() == QAbstractSocket::UnconnectedState) { split_addr(status_addr_, h, p); status_.connectToHost(h, p); }
    if (sub_.state() == QAbstractSocket::UnconnectedState && !sub_addr_.isEmpty()) { split_addr(sub_addr_, h, p); sub_.connectToHost(h, p); }
    if (gate_.state() == QAbstractSocket::ConnectedState && std::find(pending_.begin(), pending_.end(), "list") == pending_.end())
        gate_send("list");
    refresh_header();
}

void DfConsole::gate_send(const QString& cmd) {
    if (gate_.state() != QAbstractSocket::ConnectedState) {
        if (cmd != "list") note("df_gate not running: '" + cmd + "' not sent");
        return;
    }
    pending_.push_back(cmd);
    gate_.write((cmd + "\n").toUtf8());
}

void DfConsole::on_gate_data() {
    gate_buf_ += gate_.readAll();
    int nl;
    while ((nl = gate_buf_.indexOf('\n')) >= 0) {
        const QJsonObject o = QJsonDocument::fromJson(gate_buf_.left(nl)).object();
        gate_buf_.remove(0, nl + 1);
        const QString cmd = pending_.empty() ? QString() : pending_.front();
        if (!pending_.empty()) pending_.pop_front();
        if (cmd == "list") {
            // a command sent after this list is still on its way: show the queue, but leave the switches as the user set them
            const bool cmd_after = std::any_of(pending_.begin(), pending_.end(), [](const QString& c) { return c != "list"; });
            apply_list(o, !cmd_after);
        } else {
            note(QString("%1: %2").arg(cmd, o.value("ok").toBool() ? QString("done")
                                                                    : "refused" + (o.contains("error") ? " (" + o.value("error").toString() + ")" : QString())));
            gate_send("list");
        }
    }
    if (gate_buf_.size() > (4 << 20)) gate_buf_.clear();
}

void DfConsole::on_status_data() {
    status_buf_ += status_.readAll();
    int nl;
    while ((nl = status_buf_.indexOf('\n')) >= 0) {
        const QJsonObject o = QJsonDocument::fromJson(status_buf_.left(nl)).object();
        status_buf_.remove(0, nl + 1);
        if (o.value("type").toString() != "df_status") continue;
        st_ = o;
        st_time_ = QDateTime::currentDateTime();
        status_seen_ = true;
        if (!o.value("track").toArray().isEmpty()) {
            last_track_ = o.value("track").toArray();
            last_track_cycle_ = o.value("cycle").toInt();
        } else if (!o.value("active").toBool()) {
            last_track_ = QJsonArray();                  // DF ended: nothing old stays on the screen
        }
    }
    if (status_buf_.size() > (4 << 20)) status_buf_.clear();
    refresh_header();
    refresh_run();
}

// The DF scheduler's sub port: one P4 per AoA answer (AZ / EL; IQ removed), header req_id = the lead request of that band
void DfConsole::on_sub_data() {
    sub_buf_ += sub_.readAll();
    bool any = false;
    try {
        while (sub_buf_.size() >= int(df::kHeaderSize)) {
            const auto* p = reinterpret_cast<const uint8_t*>(sub_buf_.constData());
            const df::Header h = df::decode_header(p, size_t(sub_buf_.size()));
            const size_t total = df::kHeaderSize + h.payload_len;
            if (size_t(sub_buf_.size()) < total) break;
            const df::Packet pk = df::decode(p, total);
            sub_buf_.remove(0, int(total));
            const auto* m = std::get_if<df::P4>(&pk.body);
            if (!m) continue;
            answers_.push_front({QDateTime::currentMSecsSinceEpoch(), m->cf_hz, m->src, m->source_no, m->az_deg, m->el_deg, pk.hdr.req_id});
            while (answers_.size() > 300) answers_.pop_back();
            any = true;
        }
    } catch (const std::exception& e) {
        note(QString("DF results port: bad packet (%1): reconnecting").arg(e.what()));
        sub_buf_.clear();
        sub_.abort();
    }
    if (any) {
        refresh_answers();
        refresh_queue();
        refresh_run();
    }
}

// by band: the P4's req_id is the DF scheduler's own number, not the gate's request # (they differ once a request was refused)
const DfConsole::Answer* DfConsole::last_valid(double cf) const {
    for (const Answer& a : answers_)                      // newest first
        if (std::fabs(a.cf - cf) < 1e3 && std::isfinite(a.az)) return &a;
    return nullptr;
}

void DfConsole::refresh_answers() {
    const bool on = sub_.state() == QAbstractSocket::ConnectedState;
    int valid = 0;
    for (const Answer& a : answers_) valid += std::isfinite(a.az);
    answers_lbl_->setText(QString("<b>5. AZ / EL answers</b> (DF results port %1: %2)  %3 answer(s), %4 with AZ / EL")
                              .arg(sub_addr_, on ? QString("connected") : QString("<span style='color:#b00000'>not connected</span>"))
                              .arg(answers_.size()).arg(valid));
    const int n = int(std::min<size_t>(answers_.size(), 200));
    answers_tbl_->setRowCount(n);
    for (int i = 0; i < n; ++i) {
        const Answer& a = answers_[size_t(i)];
        const bool ok = std::isfinite(a.az);
        const QStringList cells = {QDateTime::fromMSecsSinceEpoch(a.ms).toString("HH:mm:ss"), mhz(a.cf), src_name(a.src),
                                   QString("S%1").arg(a.source), ok ? QString::number(a.az, 'f', 1) : QString("not found"),
                                   std::isfinite(a.el) ? QString::number(a.el, 'f', 1) : QString("-"), QString::number(a.req)};
        for (int c = 0; c < cells.size(); ++c) {
            auto* it = new QTableWidgetItem(cells[c]);
            if (!ok) it->setForeground(QColor(150, 150, 150));
            else if (i == 0) it->setBackground(QColor(170, 225, 170));
            answers_tbl_->setItem(i, c, it);
        }
    }
    answers_tbl_->resizeColumnsToContents();
}

void DfConsole::apply_list(const QJsonObject& o, bool controls) {
    list_ = o;
    refresh_header();
    refresh_switch(controls);
    refresh_priority(controls);
    refresh_queue();
    refresh_run();
}

void DfConsole::refresh() {
    refresh_answers();
    refresh_header();
    refresh_switch(true);
    refresh_priority(true);
    refresh_queue();
    refresh_run();
}

// ---------------------------------------------------------------- header
void DfConsole::refresh_header() {
    const bool gate = !list_.isEmpty(), sched = status_seen_;
    set_pill(gate_lbl_, gate ? "Gate: connected" : "Gate: NOT running", gate);
    const bool core = list_.value("core").toBool();
    set_pill(core_lbl_, core ? "Core: connected" : "Core: not connected", core);
    set_pill(sched_lbl_, sched ? "DF scheduler: connected" : "DF scheduler: not connected", sched);
    const bool aoa = st_.value("aoa").toBool();
    set_pill(aoa_lbl_, aoa ? "AoA: connected" : "AoA: not connected", aoa);

    const bool df = list_.value("df_active").toBool() || st_.value("active").toBool();
    const QJsonObject run = list_.value("run").toObject();
    QString text, style;
    if (!gate) {
        text = "GATE NOT RUNNING: no DF request reaches DF";
        style = "background:#eeeeee;color:#8a1f1f";
    } else if (df) {
        text = "DF RUNNING: monitoring paused";
        style = "background:#d7f0d7;color:#1d5e1d";
    } else if (run.value("on").toBool()) {
        text = "DF STARTING";
        style = "background:#fff0cc;color:#8a5a00";
    } else {
        text = "MONITORING";
        style = "background:#dce9f8;color:#1b4b82";
    }
    badge_->setText(text);
    badge_->setStyleSheet("QLabel{" + style + ";border-radius:6px}");

    // the scheduler's time with the radio, counted on here between its status lines (one per change, at least one a second)
    const qint64 act_s = st_.value("active_s").toInt() + (st_time_.isValid() ? st_time_.secsTo(QDateTime::currentDateTime()) : 0);
    paused_lbl_->setText(!df ? QString("Monitoring runs")
                         : st_.value("active").toBool() ? QString("Monitoring paused %1 s").arg(act_s)
                                                        : QString("Monitoring paused"));
    stop_->setEnabled(gate && (run.value("on").toBool() || df));
    tomon_->setEnabled(gate);
}

// ---------------------------------------------------------------- switch
void DfConsole::refresh_switch(bool controls) {
    const bool gate = !list_.isEmpty(), autom = list_.value("mode").toString() == "auto";
    const QJsonObject c = list_.value("cycles").toObject();
    const int every = c.value("every").toInt(5);
    if (controls) {
        const QSignalBlocker b1(auto_rb_), b2(manual_rb_), b3(cycles_sb_);
        auto_rb_->setChecked(gate && autom);
        manual_rb_->setChecked(gate && !autom);
        if (!cycles_sb_->hasFocus()) cycles_sb_->setValue(every);
    }
    for (QWidget* w : std::initializer_list<QWidget*>{auto_rb_, manual_rb_, cycles_sb_}) w->setEnabled(gate);
    QString t;
    if (!gate) t = "df_gate is not running.";
    else if (!autom) t = "Manual: a request waits until you press Approve. Drone cycles are not counted for DF.";
    else if (list_.value("run").toObject().value("on").toBool()) t = "DF run in progress: new requests wait for the next check after it.";
    else if (every == 0) t = "No cycle wait: a request goes to DF at once.";
    else {
        const QJsonValue since = c.value("since");
        const int fb = c.value("fallback_in_s").toInt(-1);
        t = since.isDouble() ? QString("Drone cycle %1 of %2.").arg(std::min<int>(since.toInt(), every)).arg(every)
                             : QString("Drone cycles: not reported by the core.");
        if (fb >= 0) t += QString(" Check in %1 s at the latest (no drone cycle).").arg(fb);
    }
    cycle_lbl_->setText(t);
}

// ---------------------------------------------------------------- priority
void DfConsole::refresh_priority(bool controls) {
    const bool gate = !list_.isEmpty(), custom = list_.value("priority_mode").toString() == "custom";
    const QString group = list_.value("custom_group").toString("drone");
    std::vector<double> sel;
    for (const auto& v : list_.value("custom_bands").toArray()) sel.push_back(v.toDouble());
    // the gate's order and looks (what the operator set) and what the DF scheduler reports it uses
    std::vector<int> order;
    for (const auto& v : list_.value("order").toArray()) order.push_back(v.toInt());
    const QJsonObject looks = list_.value("looks").toObject(), w = st_.value("weights").toObject();
    std::vector<int> sched_order;
    for (const auto& v : st_.value("order").toArray()) sched_order.push_back(v.toInt());
    QStringList on;
    for (int s : order) on << src_name(s);
    QString pt;
    if (!gate) pt = "df_gate is not running.";
    else if (!status_seen_) pt = "DF scheduler not connected: the gate sends it this order and these looks when it starts.";
    else if (sched_order == order && w.value("drone").toInt() == looks.value("drone").toInt() &&
             w.value("other").toInt() == looks.value("other").toInt())
        pt = QString("DF scheduler uses: %1; a drone source %2x, an other source %3x per round.")
                 .arg(on.join(" > ")).arg(w.value("drone").toInt()).arg(w.value("other").toInt());
    else pt = "Sent to the DF scheduler, not in use yet (the gate sends it again if it does not show).";
    prio_lbl_->setText(pt);
    if (controls) {
        const QSignalBlocker o1(order_), o2(looks_d_), o3(looks_o_);
        const int keep = order_->currentItem() ? order_->currentItem()->data(Qt::UserRole).toInt() : -1;
        order_->clear();
        for (size_t i = 0; i < order.size(); ++i) {
            auto* it = new QListWidgetItem(QString("%1. %2").arg(i + 1).arg(src_name(order[i])), order_);
            it->setData(Qt::UserRole, order[i]);
            if (order[i] == keep) order_->setCurrentItem(it);
        }
        if (!looks_d_->hasFocus() && looks.contains("drone")) looks_d_->setValue(looks.value("drone").toInt());
        if (!looks_o_->hasFocus() && looks.contains("other")) looks_o_->setValue(looks.value("other").toInt());
    }
    for (QWidget* x : std::initializer_list<QWidget*>{order_, looks_d_, looks_o_}) x->setEnabled(gate);
    order_up_->setEnabled(gate && order_->currentRow() > 0);
    order_down_->setEnabled(gate && order_->currentRow() >= 0 && order_->currentRow() + 1 < order_->count());
    if (controls) {
        const QSignalBlocker b1(def_rb_), b2(custom_rb_), b3(g_drone_), b4(g_other_), b5(g_all_);
        def_rb_->setChecked(gate && !custom);
        custom_rb_->setChecked(gate && custom);
        g_drone_->setChecked(group == "drone");
        g_other_->setChecked(group == "other");
        g_all_->setChecked(group == "all");
    }
    for (QWidget* x : std::initializer_list<QWidget*>{def_rb_, custom_rb_}) x->setEnabled(gate);
    // group / bands follow the Custom button as it shows now (the user's click counts at once, before the gate's answer)
    for (QWidget* x : std::initializer_list<QWidget*>{g_drone_, g_other_, g_all_, bands_}) x->setEnabled(gate && custom_rb_->isChecked());

    // band list: the bands of the requests received (not refused) + the bands chosen; existing items keep their place
    std::vector<std::pair<double, QString>> want;
    auto add = [&](double cf, const QString& who) {
        for (auto& [f, w2] : want)
            if (std::fabs(f - cf) < 1e6) { if (!who.isEmpty() && !w2.contains(who)) w2 += (w2.isEmpty() ? "" : ", ") + who; return; }
        want.push_back({cf, who});
    };
    for (const auto& v : list_.value("requests").toArray()) {
        const QJsonObject r = v.toObject();
        if (r.value("state").toString() != "REFUSED") add(r.value("cf_hz").toDouble(), src_name(r.value("src").toInt()));
    }
    for (double f : sel) add(f, QString());
    const QSignalBlocker bb(bands_);
    for (const auto& [cf, who] : want) {
        QListWidgetItem* it = nullptr;
        for (int i = 0; i < bands_->count(); ++i)
            if (std::fabs(bands_->item(i)->data(Qt::UserRole).toDouble() - cf) < 1e6) { it = bands_->item(i); break; }
        if (!it) {
            it = new QListWidgetItem(bands_);
            it->setData(Qt::UserRole, cf);
            it->setFlags(it->flags() | Qt::ItemIsUserCheckable);
            it->setCheckState(Qt::Unchecked);
        }
        it->setText(QString("%1 MHz  %2").arg(mhz(cf), who.isEmpty() ? QString() : "(" + who + ")"));
        if (controls) {
            const bool on = std::any_of(sel.begin(), sel.end(), [&](double f) { return std::fabs(f - cf) < 1e6; });
            it->setCheckState(on ? Qt::Checked : Qt::Unchecked);
        }
    }
}

void DfConsole::move_order(int d) {
    const int i = order_->currentRow(), j = i + d;
    if (i < 0 || j < 0 || j >= order_->count()) return;
    QListWidgetItem* it = order_->takeItem(i);                // shown at once; the gate's answer confirms it
    order_->insertItem(j, it);
    QStringList names;
    for (int k = 0; k < order_->count(); ++k) {
        const int s = order_->item(k)->data(Qt::UserRole).toInt();
        order_->item(k)->setText(QString("%1. %2").arg(k + 1).arg(src_name(s)));
        names << QString::number(s);
    }
    order_->setCurrentRow(j);
    gate_send("prio " + names.join(','));
}

void DfConsole::send_looks() {
    const QJsonObject looks = list_.value("looks").toObject();
    if (looks_d_->value() == looks.value("drone").toInt() && looks_o_->value() == looks.value("other").toInt()) return;
    gate_send(QString("looks %1 %2").arg(looks_d_->value()).arg(looks_o_->value()));
}

void DfConsole::send_bands() {
    QStringList l;
    for (int i = 0; i < bands_->count(); ++i)
        if (bands_->item(i)->checkState() == Qt::Checked) l << QString::number(bands_->item(i)->data(Qt::UserRole).toDouble() / 1e6, 'f', 6);
    gate_send("custom bands " + (l.isEmpty() ? QString("all") : l.join(',')));
}

// ---------------------------------------------------------------- request queue
int DfConsole::selected_id() const {
    const auto rows = queue_->selectionModel()->selectedRows();
    if (rows.isEmpty() || !queue_->item(rows[0].row(), 0)) return -1;
    return queue_->item(rows[0].row(), 0)->text().toInt();
}

int DfConsole::target(bool waiting) const {
    const QJsonArray rq = list_.value("requests").toArray();
    auto fits = [&](const QJsonObject& r) {
        const QString s = r.value("state").toString();
        return waiting ? s == "WAITING" : running_state(s);
    };
    const int sel = selected_id();
    for (const auto& v : rq)
        if (v.toObject().value("id").toInt() == sel && fits(v.toObject())) return sel;
    int best = -1, best_p = 1 << 30;
    for (const auto& v : rq) {
        const QJsonObject r = v.toObject();
        const int p = r.value("priority").toInt();
        if (fits(r) && (p < best_p || (p == best_p && r.value("id").toInt() < best))) { best = r.value("id").toInt(); best_p = p; }
    }
    return best;
}

void DfConsole::row_command(const QString& cmd, bool waiting) {
    const int id = target(waiting);
    if (id < 0) { note(QString("%1: no %2 request").arg(cmd, waiting ? "waiting" : "running")); return; }
    gate_send(QString("%1 %2").arg(cmd).arg(id));
}

void DfConsole::select_id(int id) {
    for (int r = 0; r < queue_->rowCount(); ++r)
        if (queue_->item(r, 0) && queue_->item(r, 0)->text().toInt() == id) { queue_->selectRow(r); return; }
    queue_->clearSelection();
}

void DfConsole::refresh_queue() {
    const QJsonArray rq = list_.value("requests").toArray();
    const int keep = selected_id();
    {
        const QSignalBlocker b(queue_);
        queue_->setRowCount(rq.size());
        for (int i = 0; i < rq.size(); ++i) {
            const QJsonObject r = rq[rq.size() - 1 - i].toObject();                     // newest first
            const QString s = r.value("state").toString();
            QString st = s;
            if (r.value("held").toBool()) st += " (held)";
            if (r.value("pinned").toBool()) st += " (pinned)";
            if (s == "WAITING" && !r.value("selected").toBool(true)) st += " (not selected)";
            const QString why = running_state(s) ? QString() : r.value("why").toString();   // the reason: the State cell's tooltip
            if (!why.isEmpty()) st += " (?)";
            // AZ / EL: the gate's last answer; the gate overwrites it with the AoA's "not found" (null) too, so when it is null a
            // request that had a DF run shows the newest answer WITH an AZ of its band from the results port, with its time (2026-12-22)
            QString azel = "-";
            if (r.value("az").isDouble()) azel = angle(r.value("az")) + " / " + angle(r.value("el"));
            else if (const Answer* a = r.value("run").toInt() > 0 ? last_valid(r.value("cf_hz").toDouble()) : nullptr)
                azel = QString("%1 / %2 (%3)").arg(a->az, 0, 'f', 1).arg(std::isfinite(a->el) ? QString::number(a->el, 'f', 1) : QString("-"),
                                                   QDateTime::fromMSecsSinceEpoch(a->ms).toString("HH:mm:ss"));
            const QStringList cells = {QString::number(r.value("id").toInt()), mhz(r.value("cf_hz").toDouble()), src_name(r.value("src").toInt()),
                                       r.value("group").toString(), st, QString::number(r.value("requests").toInt()),
                                       r.value("run").toInt() ? QString::number(r.value("run").toInt()) : QString("-"), azel};
            for (int c = 0; c < cells.size(); ++c) {
                auto* it = new QTableWidgetItem(cells[c]);
                if (s == "WAITING") it->setBackground(QColor(255, 222, 150));
                else if (running_state(s)) it->setBackground(QColor(170, 225, 170));
                else if (s == "REFUSED" || s == "FAILED" || s == "DF UNREACHABLE") it->setForeground(QColor(170, 40, 40));
                else it->setForeground(QColor(120, 120, 120));
                if (c == 4 && !why.isEmpty()) it->setToolTip(why);
                queue_->setItem(i, c, it);
            }
        }
        select_id(keep);
    }
    queue_->resizeColumnsToContents();
    const int w = target(true), run = target(false);
    bool held = false;
    for (const auto& v : rq)
        if (v.toObject().value("id").toInt() == w) held = v.toObject().value("held").toBool();
    const QString wn = w >= 0 ? QString(" #%1").arg(w) : QString(), rn = run >= 0 ? QString(" #%1").arg(run) : QString();
    approve_->setText("Approve" + wn);
    reject_->setText("Reject" + wn);
    hold_->setText((held ? "Release" : "Hold") + wn);
    end_->setText("End" + rn);
    approve_->setEnabled(w >= 0);
    reject_->setEnabled(w >= 0);
    hold_->setEnabled(w >= 0);
    end_->setEnabled(run >= 0);
}

// ---------------------------------------------------------------- current run
void DfConsole::refresh_run() {
    const QJsonObject run = list_.value("run").toObject();
    int nrows = 0;
    for (const auto& v : list_.value("requests").toArray()) nrows += running_state(v.toObject().value("state").toString());
    if (run.value("on").toBool())
        run_lbl_->setText(QString("Run %1: %2 band(s)%3").arg(run.value("no").toInt()).arg(nrows)
                              .arg(run.value("started").toBool() ? QString() : QString(" released, DF not started yet")));
    else
        run_lbl_->setText(st_.value("active").toBool() ? QString("DF running (not released by the gate)") : QString("No DF run: monitoring"));

    const QString ph = st_.value("phase").toString();
    QString pt;
    if (!status_seen_) pt = "DF scheduler status: not connected";
    else if (ph == "idle") pt = "DF scheduler: idle";
    else if (ph == "waiting_aoa") pt = "DF scheduler: waiting for the AoA to connect";
    else if (ph == "gather") pt = "DF scheduler: gathering the requests of this run";
    else if (ph == "starting") pt = "DF scheduler: starting a cycle";
    else if (ph == "scan") pt = QString("DF scheduler: cycle %1, scanning (frame %2 of 3)").arg(st_.value("cycle").toInt()).arg(st_.value("frame").toInt());
    else if (ph == "wait_p3") pt = QString("DF scheduler: cycle %1, waiting for the AoA's P3").arg(st_.value("cycle").toInt());
    else if (ph == "track" || ph == "track_wait")
        pt = QString("DF scheduler: cycle %1, tracking round %2%3").arg(st_.value("cycle").toInt()).arg(st_.value("round").toInt())
                 .arg(ph == "track_wait" ? QString(" (waiting for the next revisit)") : QString());
    else pt = "DF scheduler: " + ph;
    const bool live = !st_.value("track").toArray().isEmpty();
    const QJsonArray tr = live ? st_.value("track").toArray() : last_track_;
    if (!live && !tr.isEmpty()) pt += QString(" (track plan below: cycle %1, the last answers)").arg(last_track_cycle_);
    phase_lbl_->setText(pt);

    QStringList bl;
    for (const auto& v : st_.value("bands").toArray()) {
        const QJsonObject b = v.toObject();
        const QString s = b.value("state").toString();
        const int n = b.value("sources").toArray().size();
        const QString what = s == "scan" ? "scanning" : s == "wait_p3" ? "waiting for P3" : s == "no_p3" ? "no P3 from the AoA"
                             : s == "no_source" ? "no source found" : s == "ended" ? "ended" : QString("%1 source(s)").arg(n);
        bl << QString("<b>%1 MHz</b> %2 (%3): %4").arg(mhz(b.value("cf").toDouble()), src_name(b.value("src").toInt()),
                                                         b.value("group").toString(), what);
    }
    bands_lbl_->setText(bl.isEmpty() ? QString() : bl.join("<br>"));

    const int cur = live ? st_.value("current").toInt(-1) : -1, rep = st_.value("rep").toInt();
    track_->setRowCount(tr.size());
    std::vector<SkyView::Src> sky;
    for (int i = 0; i < tr.size(); ++i) {
        const QJsonObject t = tr[i].toObject();
        const int w = t.value("weight").toInt(1);
        const bool now = i == cur, dropped = t.value("dropped").toBool();
        const QString lbl = QString("S%1").arg(t.value("source").toInt());
        const QStringList cells = {lbl, mhz(t.value("cf").toDouble()), src_name(t.value("src").toInt()), t.value("group").toString(),
                                   QString("%1 (%2/round)").arg(t.value("looks").toInt()).arg(w),
                                   QString::number(t.value("answers").toInt()),
                                   angle(t.value("az")) + " / " + angle(t.value("el")), QString::number(t.value("misses").toInt()),
                                   dropped ? QString("lost") : now ? QString("look %1 of %2").arg(std::min(rep + 1, w)).arg(w) : QString()};
        for (int c = 0; c < cells.size(); ++c) {
            auto* it = new QTableWidgetItem(cells[c]);
            if (now) it->setBackground(QColor(170, 225, 170));
            else if (dropped) it->setForeground(QColor(150, 150, 150));
            track_->setItem(i, c, it);
        }
        if (!dropped)
            sky.push_back({lbl + " " + mhz(t.value("cf").toDouble()), t.value("az").isDouble() ? t.value("az").toDouble() : NAN,
                           t.value("el").isDouble() ? t.value("el").toDouble() : NAN, t.value("group").toString() == "drone", now});
    }
    track_->resizeColumnsToContents();
    // no track plan (DF over, or none yet): the newest answer with AZ of each band / source from the results port, faded (2026-12-22)
    if (tr.isEmpty()) {
        std::vector<std::pair<double, int>> seen;
        for (const Answer& a : answers_) {
            if (!std::isfinite(a.az)) continue;
            if (std::any_of(seen.begin(), seen.end(), [&](const auto& s) { return std::fabs(s.first - a.cf) < 1e3 && s.second == a.source; }))
                continue;
            seen.push_back({a.cf, a.source});
            sky.push_back({QString("S%1 %2 (%3)").arg(a.source).arg(mhz(a.cf), QDateTime::fromMSecsSinceEpoch(a.ms).toString("HH:mm:ss")),
                           a.az, a.el, a.src == 4, false, true});
            if (sky.size() >= 8) break;
        }
    }
    QString top;                                              // the newest answer in numbers
    if (!answers_.empty()) {
        const Answer& a = answers_.front();
        top = QString("Last answer %1  S%2  %3 MHz  ").arg(QDateTime::fromMSecsSinceEpoch(a.ms).toString("HH:mm:ss")).arg(a.source).arg(mhz(a.cf)) +
              (std::isfinite(a.az) ? QString("AZ %1°  EL %2°").arg(a.az, 0, 'f', 1).arg(std::isfinite(a.el) ? QString::number(a.el, 'f', 1) : QString("-"))
                                   : QString("not found by the AoA"));
    }
    sky_->set(sky, tr.isEmpty() ? QString("no source tracked") : QString("no AZ / EL answer yet"), top);
}

// ---------------------------------------------------------------- misc
void DfConsole::note(const QString& s) {
    note_lbl_->setText(QDateTime::currentDateTime().toString("HH:mm:ss ") + s);
    std::printf("%s %s\n", qPrintable(QDateTime::currentDateTime().toString("HH:mm:ss")), qPrintable(s));
    std::fflush(stdout);
}

void DfConsole::action(const QStringList& a) {
    const QString c = a.value(0), v = a.value(1);
    if (c == "approve" || c == "reject" || c == "hold" || c == "end") {
        select_id(v.toInt());
        (c == "approve" ? approve_ : c == "reject" ? reject_ : c == "hold" ? hold_ : end_)->click();
    } else if (c == "auto") auto_rb_->click();
    else if (c == "manual") manual_rb_->click();
    else if (c == "cycles") { cycles_sb_->setValue(v.toInt()); emit cycles_sb_->editingFinished(); }
    else if (c == "up" || c == "down") {                    // select that source, then the Up / Down button
        for (int i = 0; i < order_->count(); ++i)
            if (src_name(order_->item(i)->data(Qt::UserRole).toInt()).compare(v, Qt::CaseInsensitive) == 0) order_->setCurrentRow(i);
        (c == "up" ? order_up_ : order_down_)->click();
    } else if (c == "looks") {
        looks_d_->setValue(v.toInt());
        looks_o_->setValue(a.value(2).toInt());
        emit looks_o_->editingFinished();
    }
    else if (c == "default") def_rb_->click();
    else if (c == "custom") custom_rb_->click();
    else if (c == "group") (v == "drone" ? g_drone_ : v == "other" ? g_other_ : g_all_)->click();
    else if (c == "bands") {                                 // tick exactly these bands (as a user would, one click each)
        std::vector<double> want;
        if (v != "all")
            for (const QString& t : v.split(',', Qt::SkipEmptyParts)) want.push_back(t.toDouble() * 1e6);
        {
            const QSignalBlocker b(bands_);
            for (int i = 0; i < bands_->count(); ++i) {
                const double f = bands_->item(i)->data(Qt::UserRole).toDouble();
                const bool on = std::any_of(want.begin(), want.end(), [&](double x) { return std::fabs(x - f) < 1e6; });
                bands_->item(i)->setCheckState(on ? Qt::Checked : Qt::Unchecked);
            }
        }
        send_bands();
    } else if (c == "stop") stop_->click();
    else if (c == "tomon") tomon_->click();
    else if (c == "dump") dump(v);
    else note("script: unknown action " + a.join(' '));
}

// everything the window shows, for the offline test
void DfConsole::dump(const QString& file) const {
    auto table = [](const QTableWidget* t) {
        QJsonArray rows;
        for (int r = 0; r < t->rowCount(); ++r) {
            QJsonArray row;
            for (int c = 0; c < t->columnCount(); ++c) row.append(t->item(r, c) ? t->item(r, c)->text() : QString());
            rows.append(row);
        }
        return rows;
    };
    QJsonObject why;                                         // the State cells' tooltips (the reason), by request id
    for (int r = 0; r < queue_->rowCount(); ++r)
        if (queue_->item(r, 4) && !queue_->item(r, 4)->toolTip().isEmpty()) why[queue_->item(r, 0)->text()] = queue_->item(r, 4)->toolTip();
    QJsonArray bands;
    for (int i = 0; i < bands_->count(); ++i)
        bands.append(QJsonObject{{"text", bands_->item(i)->text()}, {"checked", bands_->item(i)->checkState() == Qt::Checked}});
    const QJsonObject o{{"badge", badge_->text()}, {"gate", gate_lbl_->text()}, {"core", core_lbl_->text()}, {"sched", sched_lbl_->text()},
                        {"aoa", aoa_lbl_->text()}, {"auto", auto_rb_->isChecked()}, {"manual", manual_rb_->isChecked()},
                        {"cycles", cycles_sb_->value()}, {"cycle_text", cycle_lbl_->text()}, {"default", def_rb_->isChecked()},
                        {"custom", custom_rb_->isChecked()},
                        {"group", g_drone_->isChecked() ? "drone" : g_other_->isChecked() ? "other" : g_all_->isChecked() ? "all" : ""},
                        {"prio_text", prio_lbl_->text()}, {"bands", bands}, {"order", [this] {
                            QJsonArray l; for (int i = 0; i < order_->count(); ++i) l.append(order_->item(i)->text()); return l; }()},
                        {"looks_drone", looks_d_->value()}, {"looks_other", looks_o_->value()}, {"queue", table(queue_)}, {"why", why}, {"approve", approve_->text()},
                        {"approve_enabled", approve_->isEnabled()}, {"run", run_lbl_->text()}, {"phase", phase_lbl_->text()},
                        {"run_bands", bands_lbl_->text()}, {"track", table(track_)}, {"answers", table(answers_tbl_)},
                        {"answers_text", answers_lbl_->text()}, {"stop_enabled", stop_->isEnabled()},
                        {"paused", paused_lbl_->text()}, {"note", note_lbl_->text()}};
    QFile f(file);
    if (f.open(QIODevice::WriteOnly)) f.write(QJsonDocument(o).toJson());
}
