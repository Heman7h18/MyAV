#include "df_panel.h"
#include "agc_text.h"

#include <QDateTime>
#include <QDoubleSpinBox>
#include <QFontDatabase>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QJsonArray>
#include <QLabel>
#include <QLineEdit>
#include <QPlainTextEdit>
#include <QPushButton>
#include <QTableWidget>
#include <QVBoxLayout>
#include <cmath>

#include "df_packets.hpp"   // MAIN_APP/DF/include: the DF packet format (header only)

namespace {
const QString DASH = QString::fromUtf8("—");

QString angle(double v) { return std::isnan(v) ? QString("null") : QString::number(v, 'f', 1); }

QTableWidgetItem* cell(const QString& t) {
    auto* it = new QTableWidgetItem(t);
    it->setFlags(it->flags() & ~Qt::ItemIsEditable);
    it->setTextAlignment(Qt::AlignRight | Qt::AlignVCenter);
    return it;
}

// Complete DF packets out of a TCP byte buffer (32-byte header + payload_len). A corrupt header -> false (close).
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
}  // namespace

DfPanel::DfPanel(const QString& host, quint16 sub_port, quint16 module_port, QWidget* p)
    : QGroupBox("Direction finding (DF)", p), host_(host), sub_port_(sub_port), module_port_(module_port) {
    // 2026-12-04 layout: state on the first row, the operator request on the second (one long row was cut off in a half-width
    // panel); the table and the log share what is left.
    auto* v = new QVBoxLayout(this);
    v->setSpacing(4);
    auto* top = new QHBoxLayout;
    state_ = new QLabel;
    state_->setTextFormat(Qt::RichText);
    mon_ = new QLabel;
    mon_->setTextFormat(Qt::RichText);
    top->addWidget(state_);
    top->addSpacing(20);
    top->addWidget(mon_);
    top->addStretch(1);
    v->addLayout(top);
    agc_ = new QLabel;                          // 2026-12-22: the AGC's packets per DF antenna, exact bytes (5 lines, never wrapped)
    agcview::setupLabel(agc_);
    v->addWidget(agc_);
    auto* req = new QHBoxLayout;
    req->addWidget(new QLabel("Operator request:  CF MHz"));
    cf_ = new QDoubleSpinBox;
    cf_->setRange(10.0, 6000.0);
    cf_->setDecimals(6);
    cf_->setValue(4100.0);
    req->addWidget(cf_);
    req->addSpacing(10);
    req->addWidget(new QLabel("velocity m/s"));
    vel_ = new QLineEdit;
    vel_->setPlaceholderText("unknown");
    vel_->setMaximumWidth(100);
    req->addWidget(vel_);
    req_btn_ = new QPushButton("Request DF");
    stop_btn_ = new QPushButton("Stop DF");
    req->addWidget(req_btn_);
    req->addWidget(stop_btn_);
    req->addStretch(1);
    v->addLayout(req);

    table_ = new QTableWidget(0, 8);
    table_->setHorizontalHeaderLabels({"CF MHz", "SRC", "Source", "AZ deg", "EL deg", "Velocity m/s", "req_id", "Age"});
    table_->horizontalHeader()->setSectionResizeMode(QHeaderView::Stretch);
    table_->verticalHeader()->setVisible(false);
    table_->verticalHeader()->setDefaultSectionSize(table_->fontMetrics().height() + 6);
    table_->setMinimumHeight(table_->horizontalHeader()->sizeHint().height() + (table_->fontMetrics().height() + 6) + 4);
    v->addWidget(table_, 3);
    log_ = new QPlainTextEdit;
    log_->setReadOnly(true);
    log_->setMaximumBlockCount(300);
    log_->setFont(QFontDatabase::systemFont(QFontDatabase::FixedFont));
    log_->setMinimumHeight(2 * log_->fontMetrics().height() + 10);
    log_->setPlaceholderText("DF results (AZ/EL from the AoA module) appear here");
    v->addWidget(log_, 2);

    connect(&sub_, &QTcpSocket::readyRead, this, &DfPanel::subRead);
    connect(&sub_, &QTcpSocket::connected, this, [this] { sub_buf_.clear(); updateState(); });
    connect(&sub_, &QTcpSocket::disconnected, this, [this] { updateState(); });
    connect(&req_, &QTcpSocket::readyRead, this, &DfPanel::reqRead);
    connect(&req_, &QTcpSocket::disconnected, this, [this] { updateState(); });
    connect(req_btn_, &QPushButton::clicked, this, &DfPanel::requestDf);
    connect(stop_btn_, &QPushButton::clicked, this, &DfPanel::stopDf);
    connect(&reconnect_, &QTimer::timeout, this, [this] {
        if (sub_.state() == QAbstractSocket::UnconnectedState) sub_.connectToHost(host_, sub_port_);
    });
    connect(&tick_, &QTimer::timeout, this, &DfPanel::tick);
    reconnect_.start(2000);
    tick_.start(500);
    sub_.connectToHost(host_, sub_port_);
    setMonPaused(false, false);
    setAgc(QJsonObject(), false);
    updateState();
}

// 2026-12-22: the same exit fault as the dashboard's feed socket: req_ is destroyed before sub_, and either one's disconnected()
// from its destructor ran updateState() on members already destroyed. Cut the sockets' connections to this panel first.
DfPanel::~DfPanel() {
    sub_.disconnect(this);
    req_.disconnect(this);
    reconnect_.stop();
    tick_.stop();
}

void DfPanel::setAgc(const QJsonObject& d, bool df_active) {
    // the AGC's 3 packets per DF antenna, exact bytes as sent (user 2026-12-22: no decoding); one line each, never wrapped
    if (d.isEmpty()) {
        agc_->setText("AGC packets &rarr; FPGA (DF): none yet<br>&nbsp;<br>&nbsp;<br>&nbsp;<br>&nbsp;");
        agc_->setToolTip(agcview::packetsLayout());
        return;
    }
    const QJsonArray lanes = d.value("lanes").toArray();
    QString s = df_active ? QString("AGC packets &rarr; FPGA (DF") : QString("AGC packets &rarr; FPGA (last DF");
    const double t = d.value("time").toDouble(0);
    if (!df_active && t > 0) s += " at " + QDateTime::fromMSecsSinceEpoch(qint64(t * 1000)).toString("HH:mm:ss");
    s += QString(") <b>%1 MHz</b>").arg(d.value("cf").isDouble() ? QString::number(d.value("cf").toDouble() / 1e6, 'f', 3) : DASH);
    QString tip = "The packets the DF antennas run at";
    int first = -1;
    for (int l = 0; l < lanes.size(); ++l)
        if (lanes[l].toObject().value("used").toBool(false) && first < 0) first = l;
    s += ": " + (first >= 0 ? agcview::writtenHtml(lanes[first].toObject()) : QString("no AGC decision (P1 gain)"));
    for (int l = 0; l < 4; ++l) {
        const QJsonObject L = l < lanes.size() ? lanes[l].toObject() : QJsonObject();
        s += QString("<br>lane %1 &nbsp;").arg(l);
        if (L.value("used").toBool(false)) {
            s += agcview::packetsHtml(L);
            tip += QString("\n\nlane %1:\n").arg(l) + agcview::detailsText(L).section("\n\n", 0, 0);
        } else {
            s += QString("none (no AGC decision: P1 gain %1)").arg(agcview::num(L, "gain_set", 1, " dB"));
        }
    }
    agc_->setText(s);
    agc_->setToolTip(tip + "\n\n" + agcview::packetsLayout());
}

void DfPanel::updateState() {
    const bool on = sub_.state() == QAbstractSocket::ConnectedState;
    state_->setText(on ? QString("DF results: connected to %1:%2, %3 result(s)").arg(host_).arg(sub_port_).arg(results_)
                       : QString("<b>DF results: not connected</b> to %1:%2 (DF not running? retrying)").arg(host_).arg(sub_port_));
    const bool req = req_.state() != QAbstractSocket::UnconnectedState;
    req_btn_->setEnabled(!req);
    stop_btn_->setEnabled(req);
}

void DfPanel::setMonPaused(bool paused, bool known) {
    mon_->setText(!known ? QString("Monitoring: ") + DASH
                  : paused ? QString("<b style='color:#b06000'>Monitoring PAUSED: DF has the radio</b>")
                           : QString("Monitoring running"));
}

void DfPanel::showResult(const Row& r) {
    const QString key = QString::number(r.cf, 'f', 0) + "/" + QString::number(r.source);
    int i = row_of_.value(key, -1);
    if (i < 0) {
        i = rows_.size();
        rows_.push_back(r);
        row_of_.insert(key, i);
        table_->insertRow(i);
    } else {
        rows_[i] = r;
    }
    table_->setItem(i, 0, cell(QString::number(r.cf / 1e6, 'f', 6)));
    const QString src = r.src == df::SRC_SCHEDULER ? QString("operator") : QString::fromLatin1(df::src_name(uint8_t(r.src)));
    table_->setItem(i, 1, cell(src));
    table_->setItem(i, 2, cell(QString("S%1").arg(r.source)));
    table_->setItem(i, 3, cell(angle(r.az)));
    table_->setItem(i, 4, cell(angle(r.el)));
    table_->setItem(i, 5, cell(std::isnan(r.vel) ? QString("null") : QString::number(r.vel, 'f', 2)));
    table_->setItem(i, 6, cell(QString::number(r.req_id)));
    table_->setItem(i, 7, cell("0 s"));
    log_->appendPlainText(QString("%1  %2 MHz  S%3  AZ %4  EL %5  (%6, req_id %7)")
                              .arg(QDateTime::currentDateTime().toString("HH:mm:ss"))
                              .arg(r.cf / 1e6, 0, 'f', 6).arg(r.source).arg(angle(r.az), angle(r.el))
                              .arg(src).arg(r.req_id));
    ++results_;
    updateState();
}

void DfPanel::subRead() {
    sub_buf_.append(sub_.readAll());
    try {
        df::Packet pk;
        while (next_packet(sub_buf_, &pk)) {
            const auto* m = std::get_if<df::P4>(&pk.body);
            if (!m) continue;
            Row r;
            r.cf = m->cf_hz;
            r.src = m->src;
            r.source = m->source_no;
            r.az = m->az_deg;
            r.el = m->el_deg;
            r.vel = m->velocity;
            r.req_id = pk.hdr.req_id;
            r.ms = QDateTime::currentMSecsSinceEpoch();
            showResult(r);
        }
    } catch (const df::PacketError& e) {
        log_->appendPlainText(QString("bad packet on the DF sub port: %1 - reconnecting").arg(e.what()));
        sub_.abort();
        sub_buf_.clear();
    }
}

void DfPanel::reqRead() {   // the operator's own results arrive here too; the table shows them from the sub port
    req_buf_.append(req_.readAll());
    try {
        df::Packet pk;
        while (next_packet(req_buf_, &pk)) {}
    } catch (const df::PacketError&) {
        req_.abort();
        req_buf_.clear();
    }
}

void DfPanel::requestDf() {
    bool ok = true;
    float vel = std::nanf("");
    if (!vel_->text().trimmed().isEmpty()) {
        vel = vel_->text().trimmed().toFloat(&ok);
        if (!ok || !std::isfinite(vel)) {
            log_->appendPlainText("velocity must be a number (m/s) or empty");
            return;
        }
    }
    req_.abort();
    req_buf_.clear();
    req_.connectToHost(host_, module_port_);
    if (!req_.waitForConnected(2000)) {
        log_->appendPlainText(QString("cannot reach the DF module port %1:%2").arg(host_).arg(module_port_));
        req_.abort();
        updateState();
        return;
    }
    df::ModuleRequest m;
    m.cf_hz = cf_->value() * 1e6;
    m.src = df::SRC_SCHEDULER;   // 0: the operator (not a module)
    m.velocity = vel;
    const std::vector<uint8_t> b = df::encode(m);
    req_.write(reinterpret_cast<const char*>(b.data()), qint64(b.size()));
    req_.flush();
    log_->appendPlainText(QString("operator DF request: %1 MHz, velocity %2")
                              .arg(m.cf_hz / 1e6, 0, 'f', 6).arg(std::isnan(vel) ? QString("unknown") : QString::number(vel)));
    updateState();
}

void DfPanel::startRequest(double cf_mhz, const QString& velocity) {
    cf_->setValue(cf_mhz);
    vel_->setText(velocity);
    requestDf();
}

void DfPanel::stopDf() {
    req_.disconnectFromHost();   // the DF scheduler ends a request when its module leaves
    log_->appendPlainText("operator DF request stopped");
    updateState();
}

void DfPanel::tick() {
    const qint64 now = QDateTime::currentMSecsSinceEpoch();
    for (int i = 0; i < rows_.size(); ++i)
        if (auto* it = table_->item(i, 7)) it->setText(QString("%1 s").arg((now - rows_[i].ms) / 1000));
}
