#include "dashboard.h"
#include "agc_text.h"
#include "df_panel.h"

#include <QComboBox>
#include <QDateTime>
#include <QDoubleSpinBox>
#include <QFontDatabase>
#include <QGridLayout>
#include <QGuiApplication>
#include <QScreen>
#include <QScrollArea>
#include <QSplitter>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QJsonDocument>
#include <QLabel>
#include <QPainter>
#include <QPlainTextEdit>
#include <QSignalBlocker>
#include <QLineEdit>
#include <QPushButton>
#include <QTableWidget>
#include <QVBoxLayout>
#include <cmath>

#include "protocol.hpp"

namespace {

const QString DASH = QStringLiteral("—");  // shown for anything that was not received

// numeric field present and not null
bool num(const QJsonObject& o, const char* k, double* v) {
    const QJsonValue x = o.value(QLatin1String(k));
    if (!x.isDouble()) return false;
    *v = x.toDouble();
    return std::isfinite(*v);
}

QString fnum(const QJsonObject& o, const char* k, int prec, const QString& unit = QString()) {
    double v;
    return num(o, k, &v) ? QString::number(v, 'f', prec) + unit : DASH;
}

QString fv(double v, int prec) { return QString::number(v, 'f', prec); }

QString ageText(qint64 ms) {
    if (ms < 0) return DASH;
    if (ms < 60000) return QString::number(ms / 1000.0, 'f', 1) + " s";
    return QString::number(ms / 60000) + " min";
}

QTableWidgetItem* cell(const QString& t, Qt::Alignment a = Qt::AlignLeft | Qt::AlignVCenter) {
    auto* it = new QTableWidgetItem(t);
    it->setTextAlignment(a);
    it->setFlags(Qt::ItemIsEnabled);
    return it;
}

void setupTable(QTableWidget* t, const QStringList& heads) {
    t->setColumnCount(heads.size());
    t->setHorizontalHeaderLabels(heads);
    t->verticalHeader()->hide();
    t->verticalHeader()->setDefaultSectionSize(t->fontMetrics().height() + 6);
    t->setEditTriggers(QAbstractItemView::NoEditTriggers);
    t->setSelectionMode(QAbstractItemView::NoSelection);
    t->setFocusPolicy(Qt::NoFocus);
    t->setShowGrid(false);
    t->setAlternatingRowColors(true);
    t->horizontalHeader()->setSectionResizeMode(QHeaderView::ResizeToContents);
    t->horizontalHeader()->setStretchLastSection(true);
    t->horizontalHeader()->setMinimumSectionSize(40);
    t->setTextElideMode(Qt::ElideRight);
    t->setWordWrap(false);
}

// the spectrum and the waterfall use one small font and one left margin, so their plot areas start at the same x
QFont plotFont(const QFont& f) {
    QFont sf = f;
    sf.setPointSizeF(std::max(7.0, sf.pointSizeF() - 2));
    return sf;
}
int plotLeft(const QFontMetrics& fm) { return fm.horizontalAdvance(QStringLiteral("-100")) + 10; }
constexpr int PLOT_RIGHT = 10;

// The page fills the window and scrolls only below its layout minimum. A plain resizable QScrollArea sizes a page that has
// word-wrapped labels to its PREFERRED height for the width (measured: 1398 px in a 1003 px main UI tab, minimum 905), so
// it scrolled although everything fitted.
class FitScrollArea : public QScrollArea {
protected:
    bool viewportEvent(QEvent* e) override {
        if (e->type() == QEvent::Resize) fit();
        return QScrollArea::viewportEvent(e);
    }
    void resizeEvent(QResizeEvent* e) override {
        QScrollArea::resizeEvent(e);
        fit();
    }

private:
    void fit() {
        QWidget* w = widget();
        if (!w) return;
        const QSize v = viewport()->size(), m = w->minimumSizeHint().expandedTo(w->minimumSize());
        w->resize(std::max(v.width(), m.width()), std::max(v.height(), m.height()));
    }
};

}  // namespace

// ---------------------------------------------------------------- SpectrumWidget

SpectrumWidget::SpectrumWidget(QWidget* p) : QWidget(p) { setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Expanding); setMinimumHeight(110); }

void SpectrumWidget::setLook(const QVector<float>& spec, double cf_hz, double span_hz, double nb_mhz) {
    spec_ = spec; cf_ = cf_hz; span_ = span_hz; nb_mhz_ = nb_mhz;
    update();
}

void SpectrumWidget::clear() { spec_.clear(); update(); }

void SpectrumWidget::paintEvent(QPaintEvent*) {
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing, false);
    const QPalette& pal = palette();
    p.fillRect(rect(), pal.color(QPalette::Base));
    const QColor fg = pal.color(QPalette::Text), grid = pal.color(QPalette::Mid);
    const QFont sf = plotFont(font());
    const QFontMetrics fm(sf);
    p.setFont(sf);
    const int L = plotLeft(fm), R = PLOT_RIGHT, T = fm.height() / 2 + 2, B = fm.height() + 6;   // L / R shared with the waterfall
    const QRect plot(L, T, width() - L - R, height() - T - B);
    p.setPen(grid);
    p.drawRect(plot);

    double lo = 1e9, hi = -1e9;
    for (float v : spec_) if (std::isfinite(v)) { lo = std::min<double>(lo, v); hi = std::max<double>(hi, v); }
    if (spec_.size() < 2 || hi < lo || plot.width() < 10 || plot.height() < 10) {
        p.setPen(fg);
        p.drawText(plot, Qt::AlignCenter, QStringLiteral("no spectrum received ") + DASH);
        return;
    }
    double y0 = std::floor((lo - 3) / 10) * 10, y1 = std::ceil((hi + 3) / 10) * 10;
    if (y1 - y0 < 30) y1 = y0 + 30;
    double step = 10;                                       // labels at least one text line apart, whatever the height
    for (double s : {10.0, 20.0, 30.0, 50.0, 100.0}) { step = s; if (s / (y1 - y0) * plot.height() >= fm.height() + 2) break; }
    auto yp = [&](double v) { return plot.bottom() - (v - y0) / (y1 - y0) * plot.height(); };

    for (double g = std::ceil(y0 / step) * step; g <= y1 + 1e-9; g += step) {
        p.setPen(grid);
        p.drawLine(plot.left(), int(yp(g)), plot.right(), int(yp(g)));
        if (yp(g) > plot.bottom() - fm.height() / 2) continue;   // the bottom label would sit on the x labels / "dBFS"
        p.setPen(fg);
        p.drawText(QRect(0, int(yp(g)) - fm.height() / 2, L - 4, fm.height()), Qt::AlignRight | Qt::AlignVCenter, QString::number(g, 'f', 0));
    }
    // x axis: absolute MHz, 5 ticks (bin i is offset (i - N/2)/N * span from the centre; DC at N/2)
    // labels only as many as fit side by side (4 intervals, else 2, else the centre only); grid lines always at quarters
    const int w = fm.horizontalAdvance(QStringLiteral("0000.000")) + 8;
    const int every = plot.width() / 4 >= w * 3 / 2 + 4 ? 1 : (plot.width() / 2 >= w * 3 / 2 + 4 ? 2 : 4);
    for (int k = 0; k <= 4; ++k) {
        const int x = plot.left() + plot.width() * k / 4;
        p.setPen(grid);
        p.drawLine(x, plot.top(), x, plot.bottom());
        if (every == 4 ? k != 2 : k % every != 0) continue;
        p.setPen(fg);
        const double f = (cf_ + (k / 4.0 - 0.5) * span_) / 1e6;
        const Qt::Alignment a = k == 0 ? Qt::AlignLeft : (k == 4 ? Qt::AlignRight : Qt::AlignHCenter);
        const int rx = k == 0 ? x : (k == 4 ? x - w : x - w / 2);
        p.drawText(QRect(rx, plot.bottom() + 3, w, fm.height()), a | Qt::AlignTop, QString::number(f, 'f', 3));
    }
    // trace
    const int N = spec_.size();
    QPolygonF poly;
    for (int i = 0; i < N; ++i) {
        if (!std::isfinite(spec_[i])) {
            if (poly.size() > 1) { p.setPen(QPen(QColor(0, 110, 160), 1)); p.drawPolyline(poly); }
            poly.clear();
            continue;
        }
        poly << QPointF(plot.left() + (i + 0.5) / N * plot.width(), qBound<double>(plot.top(), yp(spec_[i]), plot.bottom()));
    }
    if (poly.size() > 1) { p.setPen(QPen(QColor(0, 110, 160), 1)); p.drawPolyline(poly); }
    // narrowband line marker (nb_mhz is absolute)
    if (std::isfinite(nb_mhz_)) {
        const double fr = (nb_mhz_ * 1e6 - cf_) / span_ + 0.5;
        if (fr >= 0 && fr <= 1) {
            p.setPen(QPen(QColor(220, 120, 0), 1, Qt::DashLine));
            const int x = plot.left() + int(fr * plot.width());
            p.drawLine(x, plot.top(), x, plot.bottom());
        }
    }
    p.setPen(fg);
    p.drawText(QRect(0, plot.bottom() + 3, L - 4, fm.height()), Qt::AlignRight | Qt::AlignTop, QStringLiteral("dBFS"));
}

// ---------------------------------------------------------------- WaterfallWidget
void WaterfallWidget::addRow(const QVector<float>& spec, const QString& band) {
    rows_.prepend({spec, band});
    if (rows_.size() > MAX_ROWS) rows_.resize(MAX_ROWS);
    update();
}
void WaterfallWidget::clear() { rows_.clear(); update(); }
void WaterfallWidget::paintEvent(QPaintEvent*) {
    // 2026-12-04: same left / right margins as SpectrumWidget (plotLeft / PLOT_RIGHT) so the two plots share one x axis; the band names are
    // drawn inside the plot on a dark box at the right edge, and only where there is room (one row per look is 1-2 px high,
    // so writing every change on top of each other gave a smear of text)
    QPainter p(this);
    const QFont sf = plotFont(font());
    p.setFont(sf);
    const QFontMetrics fm(sf);
    const int L = plotLeft(fm);
    const QRect r = rect().adjusted(L, 2, -PLOT_RIGHT, -2);
    p.fillRect(rect(), palette().window());
    p.fillRect(r, Qt::black);
    if (rows_.isEmpty() || r.width() < 10 || r.height() < 10) {
        p.setPen(QColor(200, 200, 200));
        p.drawText(r, Qt::AlignCenter, QStringLiteral("waterfall: no look spectrum yet"));
        return;
    }
    double lo = 1e9, hi = -1e9;                             // colour range over what is on screen
    for (const Row& w : rows_) for (float v : w.spec) if (std::isfinite(v)) { lo = std::min<double>(lo, v); hi = std::max<double>(hi, v); }
    if (hi - lo < 10) lo = hi - 10;
    const int rowh = std::max(1, r.height() / MAX_ROWS);
    for (int k = 0; k < rows_.size(); k++) {
        const int y = r.top() + k * rowh;
        if (y >= r.bottom()) break;
        const QVector<float>& sp = rows_[k].spec;
        const int N = sp.size();
        for (int i = 0; i < N; i++) {
            const double t = std::isfinite(sp[i]) ? qBound(0.0, (sp[i] - lo) / (hi - lo), 1.0) : 0.0;
            const QColor c = QColor::fromHsvF(0.66 * (1.0 - t), 1.0, 0.25 + 0.75 * t);        // blue (low) -> red (high)
            const int x0 = r.left() + i * r.width() / N, x1 = r.left() + (i + 1) * r.width() / N;
            p.fillRect(x0, y, std::max(1, x1 - x0), rowh, c);
        }
    }
    QString last;
    int nextY = r.top();                                    // the next label may start here (no overlap)
    for (int k = 0; k < rows_.size(); k++) {
        const int y = r.top() + k * rowh;
        if (y + fm.height() > r.bottom()) break;
        if (rows_[k].band == last || y < nextY) continue;
        last = rows_[k].band;
        const QString s = fm.elidedText(last, Qt::ElideRight, std::max(40, r.width() / 3));
        const QRect box(r.right() - fm.horizontalAdvance(s) - 8, y, fm.horizontalAdvance(s) + 6, fm.height());
        p.fillRect(box, QColor(0, 0, 0, 170));
        p.setPen(QColor(235, 235, 235));
        p.drawText(box, Qt::AlignCenter, s);
        nextY = y + fm.height() + 1;
    }
    p.setPen(palette().text().color());
    p.drawText(QRect(0, r.top(), L - 4, fm.height()), Qt::AlignRight | Qt::AlignTop, QString::number(hi, 'f', 0));
    p.drawText(QRect(0, r.bottom() - fm.height(), L - 4, fm.height()), Qt::AlignRight | Qt::AlignBottom, QString::number(lo, 'f', 0));
}

// ---------------------------------------------------------------- LaneCard

LaneCard::LaneCard(int lane, QWidget* p) : QGroupBox(p), lane_(lane) {
    // 2026-12-04 layout (user: alignment and sizes): one status line; spectrum over waterfall on the left (one x axis), the
    // band table on the right (draggable splitter); one row of controls; the modules as one line. Nothing has a fixed size, so
    // the card follows the window, and the dashboard scrolls only when the window is smaller than every card's minimum.
    now_ = new QLabel;
    now_->setTextFormat(Qt::RichText);
    now_->setWordWrap(true);
    pinLabel_ = new QLabel;
    pinLabel_->setTextFormat(Qt::RichText);
    agc_ = new QLabel;                         // 2026-12-22: the AGC's 3 packets (exact bytes) of the last look, and where they went
    agcview::setupLabel(agc_);                 // two lines, never wrapped (the card keeps its spectrum and table)
    agc_->setToolTip(agcview::packetsLayout());
    spec_ = new SpectrumWidget;
    fall_ = new WaterfallWidget;
    table_ = new QTableWidget;
    setupTable(table_, {"Band", "CF MHz", "Dwell ms", "Peak dB", "Floor dB", "Status", "Age", "Gain dB", "AGC packets (LNA | DCA | GAIN)"});
    table_->setColumnHidden(4, true);          // Floor dB: the v6 core sends no floor (the FPGA detects); shown when a look carries one
    table_->setMinimumSize(200, 90);
    mods_ = new QLabel;
    mods_->setWordWrap(true);
    mods_->setTextFormat(Qt::RichText);
    gain_ = new QDoubleSpinBox;
    gain_->setRange(-1, 100);                 // minimum = no value yet, shown as an em dash; the real limits come with the plan message
    gain_->setSpecialValueText(DASH);
    gain_->setValue(gain_->minimum());
    gain_->setDecimals(1);
    gain_->setSuffix(" dB");
    apply_ = new QPushButton("Apply");
    auto_ = new QPushButton("Auto");
    band_ = new QComboBox;
    band_->setMinimumContentsLength(14);
    band_->setSizeAdjustPolicy(QComboBox::AdjustToMinimumContentsLengthWithIcon);
    lock_ = new QPushButton("Lock");
    unlock_ = new QPushButton("Unlock");

    auto* plots = new QWidget;
    auto* pv = new QVBoxLayout(plots);
    pv->setContentsMargins(0, 0, 0, 0);
    pv->setSpacing(2);
    pv->addWidget(spec_, 3);
    pv->addWidget(fall_, 2);

    auto* ctl = new QGridLayout;                 // under the band table: gain and band lock
    ctl->setContentsMargins(0, 0, 0, 0);
    ctl->addWidget(new QLabel("RX gain"), 0, 0);
    ctl->addWidget(gain_, 0, 1);
    ctl->addWidget(apply_, 0, 2);
    ctl->addWidget(auto_, 0, 3);
    ctl->addWidget(new QLabel("Band"), 1, 0);
    ctl->addWidget(band_, 1, 1);
    ctl->addWidget(lock_, 1, 2);
    ctl->addWidget(unlock_, 1, 3);
    ctl->setColumnStretch(1, 1);
    auto* right = new QWidget;
    auto* rv = new QVBoxLayout(right);
    rv->setContentsMargins(0, 0, 0, 0);
    rv->setSpacing(4);
    rv->addWidget(table_, 1);
    rv->addLayout(ctl);

    auto* split = new QSplitter(Qt::Horizontal);
    split->setChildrenCollapsible(false);
    split->addWidget(plots);
    split->addWidget(right);
    split->setStretchFactor(0, 1);
    split->setStretchFactor(1, 1);

    auto* v = new QVBoxLayout(this);
    v->setSpacing(4);
    v->addWidget(now_);
    v->addWidget(agc_);
    v->addWidget(split, 1);
    auto* foot = new QHBoxLayout;                // modules on the left, the band lock state on the right (one line)
    foot->addWidget(mods_, 1);
    foot->addWidget(pinLabel_);
    v->addLayout(foot);

    connect(gain_, QOverload<double>::of(&QDoubleSpinBox::valueChanged), this, [this](double) { gainEdited_ = true; });
    connect(apply_, &QPushButton::clicked, this, [this] { if (gain_->value() > gain_->minimum()) emit command(QString("GAIN %1 %2").arg(lane_).arg(gain_->value(), 0, 'f', 1)); });
    connect(auto_, &QPushButton::clicked, this, [this] { emit command(QString("GAIN %1 AUTO").arg(lane_)); });
    connect(lock_, &QPushButton::clicked, this, [this] {
        if (!band_->currentText().isEmpty()) emit command(QString("PIN %1 %2").arg(lane_).arg(band_->currentText()));
    });
    connect(unlock_, &QPushButton::clicked, this, [this] { emit command(QString("UNPIN %1").arg(lane_)); });
    reset();
}

void LaneCard::updateTitle() {
    const QString pre = QString("Lane %1").arg(lane_);
    const QString n = name_.isEmpty() ? pre + "  " + DASH : (name_.startsWith(pre) ? name_ : pre + "  " + name_);
    setTitle(port_.isEmpty() ? n : n + "  (" + port_ + ")");
}

void LaneCard::updateEnabled() {
    for (QWidget* w : {static_cast<QWidget*>(gain_), static_cast<QWidget*>(apply_), static_cast<QWidget*>(auto_),
                       static_cast<QWidget*>(band_), static_cast<QWidget*>(lock_), static_cast<QWidget*>(unlock_)})
        w->setEnabled(connected_);
    lock_->setEnabled(connected_ && band_->count() > 0);
}

void LaneCard::setConnected(bool on) { connected_ = on; updateEnabled(); }

void LaneCard::reset() {
    name_.clear(); port_.clear();
    bands_.clear(); row_.clear();
    table_->setRowCount(0);
    mods_->setText("Modules: " + DASH);
    band_->clear();
    spec_->clear();
    fall_->clear();
    { QSignalBlocker b(gain_); gain_->setValue(gain_->minimum()); }
    gainEdited_ = false;
    now_->setText("<i>not connected</i>");
    agc_->setText("AGC packets &rarr; FPGA: " + DASH + "<br>&nbsp;");
    agc_->setToolTip(agcview::packetsLayout());
    agcKey_.clear();
    agcState_ = -1;
    pinLabel_->setText("Band: " + DASH);
    connected_ = false;
    updateTitle();
    updateEnabled();
}

void LaneCard::setPlan(const QJsonObject& m) {
    name_ = m.value("name").toString();
    port_ = m.value("port").toString();
    bands_.clear(); row_.clear();
    const QString keep = band_->currentText();
    band_->clear();
    double glo = 0, ghi = 0;
    if (num(m, "gain_min", &glo) && num(m, "gain_max", &ghi) && ghi > glo) {      // the radio's real RX gain range
        QSignalBlocker b(gain_);
        const bool none = gain_->value() <= gain_->minimum();
        gain_->setRange(glo - 1.0, ghi);                                          // one step below = "no value"
        if (none) gain_->setValue(gain_->minimum());
    }
    const QJsonArray arr = m.value("bands").toArray();
    for (const QJsonValue& bv : arr) {
        const QJsonObject b = bv.toObject();
        const QString n = b.value("name").toString();
        if (n.isEmpty() || row_.contains(n)) continue;
        Band s;
        s.name = n;
        num(b, "cf", &s.cf);
        num(b, "dwell", &s.dwell);
        s.hasGain = num(b, "gain", &s.gain);
        row_[n] = bands_.size();
        bands_.push_back(s);
        band_->addItem(n);
    }
    const int k = band_->findText(keep);
    if (k >= 0) band_->setCurrentIndex(k);
    table_->setRowCount(bands_.size());
    for (int r = 0; r < bands_.size(); ++r) updateRow(r);
    now_->setText("waiting for the first look " + DASH);
    updateTitle();
    updateEnabled();
}

void LaneCard::updateRow(int r) {
    const Band& b = bands_[r];
    const Qt::Alignment R = Qt::AlignRight | Qt::AlignVCenter;
    table_->setItem(r, 0, cell(b.name));
    table_->setItem(r, 1, cell(b.cf > 0 ? fv(b.cf / 1e6, 3) : DASH, R));
    table_->setItem(r, 2, cell(b.dwell > 0 ? fv(b.dwell, 0) : DASH, R));
    table_->setItem(r, 3, cell(b.hasLook && std::isfinite(b.peak) ? fv(b.peak, 1) : DASH, R));
    table_->setItem(r, 4, cell(!b.hasLook ? DASH : std::isfinite(b.floor) ? fv(b.floor, 1) : QStringLiteral("FPGA"), R));
    table_->setItem(r, 5, cell(!b.hasLook ? DASH : (b.active ? "ACTIVE" : "idle"), Qt::AlignCenter));
    table_->setItem(r, 6, cell(b.hasLook ? ageText(QDateTime::currentMSecsSinceEpoch() - b.lastMs) : DASH, R));
    table_->setItem(r, 7, cell(b.hasGain ? fv(b.gain, 1) : DASH, R));
    table_->setItem(r, 8, cell(b.pkt.isEmpty() ? DASH : b.pkt));     // the AGC's packets of the band's last look, exact bytes
    if (QTableWidgetItem* it = table_->item(r, 8)) it->setFont(QFontDatabase::systemFont(QFontDatabase::FixedFont));
    for (int c = 0; c < table_->columnCount(); ++c) {
        QTableWidgetItem* it = table_->item(r, c);
        if (b.hasLook && b.active) { it->setBackground(QColor(255, 205, 190)); it->setForeground(QColor(120, 20, 0)); }
    }
}

void LaneCard::refreshAge() {
    const qint64 now = QDateTime::currentMSecsSinceEpoch();
    for (int r = 0; r < bands_.size(); ++r)
        if (bands_[r].hasLook && table_->item(r, 6)) table_->item(r, 6)->setText(ageText(now - bands_[r].lastMs));
}

void LaneCard::setLook(const QJsonObject& m) {
    const QString name = m.value("band").toString();
    double cf = 0, span = 0, v;
    const bool haveCf = num(m, "cf", &cf), haveSpan = num(m, "span_hz", &span);
    // band table row (only for bands of the plan)
    const auto it = row_.constFind(name);
    if (it != row_.constEnd()) {
        Band& b = bands_[*it];
        b.hasLook = true;                       // MAIN_APP_V6: a look line arrived; peak only when the FPGA sent samples, no floor (FPGA)
        b.peak = num(m, "peak", &v) ? v : NAN;
        b.floor = num(m, "floor", &v) ? v : NAN;
        if (std::isfinite(b.floor) && table_->isColumnHidden(4)) table_->setColumnHidden(4, false);
        b.active = m.value("active").toBool(false);
        b.lastMs = QDateTime::currentMSecsSinceEpoch();
        const QJsonObject d = m.value("agc").toObject();   // empty: the look ran at no AGC decision
        b.pkt = d.isEmpty() ? QString() : agcview::packetsText(d);
        updateRow(*it);
    }
    // header line
    QString lo = DASH;
    if (m.value("lo_locked").isBool()) lo = m.value("lo_locked").toBool() ? "locked" : "<b style='color:#b00000'>NOT locked</b>";
    QString idx = DASH, frame = DASH;
    if (num(m, "idx", &v)) idx = QString::number(int(v));
    if (num(m, "frame", &v)) frame = QString::number(qint64(v));
    dfOn_ = false;   // a monitoring look: DF is over for this card
    now_->setText(QString("Now: <b>%1</b> &nbsp;&middot;&nbsp; CF %2 MHz &nbsp;&middot;&nbsp; gain %3 dB &nbsp;&middot;&nbsp; LO %4 &nbsp;&middot;&nbsp; look %5 / frame %6")
                      .arg(name.toHtmlEscaped(), haveCf ? fv(cf / 1e6, 3) : DASH, fnum(m, "gain", 1), lo, idx, frame));
    // AGC (2026-12-22): the 3 packets this look ran at, exact bytes as the AGC sent them; the FPGA register path is not built yet
    const QJsonValue av = m.value("agc");
    if (av.isObject()) {
        const QJsonObject d = av.toObject();
        agc_->setText("AGC packets &rarr; FPGA: " + agcview::writtenHtml(d) + "<br>" + agcview::packetsHtml(d, true));
        agc_->setToolTip(agcview::detailsText(d));
        const QString key = agcview::wordsKey(d), was = agcKey_.value(name);
        if (key != was) {                                  // the change log: once per new decision (other words) on this band
            agcKey_[name] = key;
            double t;
            const QDateTime when = num(m, "time", &t) ? QDateTime::fromMSecsSinceEpoch(qint64(t * 1000)) : QDateTime::currentDateTime();
            const QString note = agcview::writtenText(d);
            emit agcChanged(QString("%1 lane %2 %3 %4 MHz  AGC packets -> FPGA: %5  [%6]")
                                .arg(when.toString("HH:mm:ss"))
                                .arg(lane_)
                                .arg(name, -20)
                                .arg(haveCf ? fv(cf / 1e6, 3) : DASH)
                                .arg(agcview::packetsText(d), note));
        }
    } else {
        static const char* why[] = {"AGC not connected: plan gain", "AGC OFF: plan gain", "no AGC decision for this band yet: plan gain"};
        agc_->setText("AGC packets &rarr; FPGA: " + (agcState_ >= 0 && agcState_ <= 2 ? QString("none (") + why[agcState_] + ")" : DASH) +
                      "<br>&nbsp;");
        agc_->setToolTip(agcview::packetsLayout());
    }
    // spectrum
    const QJsonArray sa = m.value("spec").toArray();
    QVector<float> spec;
    spec.reserve(sa.size());
    for (const QJsonValue& x : sa) spec.push_back(x.isDouble() ? float(x.toDouble()) : std::nanf(""));
    double nb = std::nan("");
    if (m.value("nb_active").toBool(false)) num(m, "nb_mhz", &nb);
    if (spec.size() >= 2 && haveCf && haveSpan && span > 0) { spec_->setLook(spec, cf, span, nb); fall_->addRow(spec, name); }
    else spec_->clear();
}

void LaneCard::setModules(const QJsonArray& clients) {
    if (clients.isEmpty()) { mods_->setText("Modules: none connected"); return; }
    QStringList parts;
    for (const QJsonValue& cv : clients) {
        const QJsonObject c = cv.toObject();
        double d = 0;
        const bool drops = num(c, "drops", &d) && d > 0;
        parts << QString("<b>%1</b> sent %2, drops %3").arg(c.value("name").toString(DASH).toHtmlEscaped(), fnum(c, "sent", 0),
                                                          drops ? "<b style='color:#b00000'>" + fnum(c, "drops", 0) + "</b>" : fnum(c, "drops", 0));
    }
    mods_->setText("Modules: " + parts.join(" &nbsp;|&nbsp; "));
}

void LaneCard::setStatus(double gain, bool haveGain, const QString& pin, double planGain, bool havePlanGain) {
    pinLabel_->setText(pin.isEmpty() ? "Band: MON plan" : "Band: <b>LOCKED</b> on " + pin.toHtmlEscaped());
    // the spinbox is only an input field: seed it once from the real plan gain (else the live gain), never over the user's edit
    if (!gainEdited_ && gain_->value() <= gain_->minimum() && (havePlanGain || haveGain)) {
        QSignalBlocker b(gain_);
        gain_->setValue(havePlanGain ? planGain : gain);
    }
}

void LaneCard::setDf(bool on, double cf_hz, double rate_hz) {
    if (on) {
        if (!dfOn_) { nowSaved_ = now_->text(); agcSaved_ = agc_->text(); }
        dfOn_ = true;
        now_->setText(cf_hz > 0 ? QString("<b style='color:#b06000'>DF: on %1 MHz with all 4 lanes</b> &nbsp; one shared LO, "
                                          "%2 MS/s &nbsp; (monitoring paused)").arg(cf_hz / 1e6, 0, 'f', 3).arg(rate_hz / 1e6, 0, 'f', 3)
                                : QString("<b style='color:#b06000'>DF has the radio</b> (monitoring paused)"));
    } else if (dfOn_) {
        dfOn_ = false;
        now_->setText(nowSaved_);
        agc_->setText(agcSaved_);
    }
}

void LaneCard::setAgcState(int st) { agcState_ = st; }

void LaneCard::setDfAgc(const QJsonObject& lane, bool have) {
    if (!dfOn_) return;                                    // only while DF has the radio; the monitoring words come back after it
    if (!have) { agc_->setText("AGC packets &rarr; FPGA (DF): " + DASH + "<br>&nbsp;"); return; }
    if (!lane.value("used").toBool(false)) {
        agc_->setText(QString("AGC packets &rarr; FPGA (DF): none (no AGC decision on this antenna: P1 gain %1 dB)<br>&nbsp;")
                          .arg(agcview::num(lane, "gain_set", 1)));
        return;
    }
    agc_->setText("AGC packets &rarr; FPGA (DF): " + agcview::writtenHtml(lane) + "<br>" + agcview::packetsHtml(lane, true));
    agc_->setToolTip(agcview::detailsText(lane));
}

// ---------------------------------------------------------------- Dashboard

Dashboard::Dashboard(const QString& host, quint16 port, quint16 df_sub_port, quint16 df_module_port, QWidget* p)
    : QMainWindow(p), host_(host), port_(port) {
    setWindowTitle("MON dashboard");
    // 2026-12-04 layout (user: "alignment is issue & also its sizes issues"): top bar = feed state + the controls that act on
    // every lane; the 4 lane cards in a 2 x 2 grid with equal shares; DF and the activity log side by side below, behind a
    // draggable splitter. The whole page is in a scroll area: it scrolls only below the layout's own minimum size (an explicit
    // minimum size had let the cards be squeezed under their contents, so the tables covered the controls).
    auto* root = new QWidget;
    auto* v = new QVBoxLayout(root);
    v->setContentsMargins(8, 6, 8, 6);
    v->setSpacing(6);

    auto* top = new QHBoxLayout;
    top_ = new QLabel;
    top_->setTextFormat(Qt::RichText);
    top_->setWordWrap(true);
    top->addWidget(top_, 1);
    thr_ = new QDoubleSpinBox;                // MAIN_APP_V6: the v6 FPGA's activity detector (one value for every lane; < 6 dB has no effect)
    thr_->setRange(5.5, 24.0);                // 5.5 = no value received yet (em dash); the detector takes 6 .. 24 dB
    thr_->setSpecialValueText(DASH);
    thr_->setDecimals(1);
    thr_->setSingleStep(0.5);
    thr_->setValue(thr_->minimum());
    thr_->setSuffix(" dB");
    thrApply_ = new QPushButton("Apply");
    ant_ = new QLineEdit;
    ant_->setPlaceholderText("1,2,3 / all / none");
    ant_->setMaximumWidth(150);
    antApply_ = new QPushButton("Apply");
    auto* all = new QLabel("<b>All lanes:</b>");
    top->addWidget(all);
    top->addWidget(new QLabel("detector thr"));
    top->addWidget(thr_);
    top->addWidget(thrApply_);
    top->addSpacing(14);
    top->addWidget(new QLabel("antennas (1-7)"));
    top->addWidget(ant_);
    top->addWidget(antApply_);
    v->addLayout(top);
    connect(thr_, QOverload<double>::of(&QDoubleSpinBox::valueChanged), this, [this](double) { thrEdited_ = true; });
    connect(thrApply_, &QPushButton::clicked, this, [this] {
        if (thr_->value() > thr_->minimum()) send(QString("THR %1").arg(thr_->value(), 0, 'f', 1));
    });
    connect(antApply_, &QPushButton::clicked, this, [this] {
        const QString a = ant_->text().trimmed();
        if (!a.isEmpty()) send(QString("ANT %1").arg(a));
    });

    auto* lanes = new QWidget;
    auto* grid = new QGridLayout(lanes);
    grid->setContentsMargins(0, 0, 0, 0);
    grid->setSpacing(8);
    for (int i = 0; i < mon::NLANES; ++i) {
        cards_[i] = new LaneCard(i);
        grid->addWidget(cards_[i], i / 2, i % 2);
        connect(cards_[i], &LaneCard::command, this, &Dashboard::send);
        connect(cards_[i], &LaneCard::agcChanged, this, [this](const QString& line) { log_->appendPlainText(line); });
    }
    for (int k = 0; k < 2; ++k) { grid->setRowStretch(k, 1); grid->setColumnStretch(k, 1); }

    df_ = new DfPanel(host, df_sub_port, df_module_port);   // DF results + operator request (DF inside the core)
    log_ = new QPlainTextEdit;
    log_->setReadOnly(true);
    log_->setMaximumBlockCount(500);
    log_->setFont(QFontDatabase::systemFont(QFontDatabase::FixedFont));
    log_->setPlaceholderText("ACTIVE detections and AGC word changes appear here");
    log_->setMinimumHeight(60);
    auto* logBox = new QGroupBox("Activity log (ACTIVE detections, AGC word changes)");
    auto* lv = new QVBoxLayout(logBox);
    lv->addWidget(log_);
    auto* bottom = new QWidget;
    auto* bh = new QHBoxLayout(bottom);
    bh->setContentsMargins(0, 0, 0, 0);
    bh->setSpacing(8);
    bh->addWidget(df_, 3);
    bh->addWidget(logBox, 2);

    auto* split = new QSplitter(Qt::Vertical);
    split->setChildrenCollapsible(false);
    split->addWidget(lanes);
    split->addWidget(bottom);
    split->setStretchFactor(0, 4);
    split->setStretchFactor(1, 1);
    split->setSizes({10000, 1});          // start with DF + log at their minimum height: the lane cards get the rest (drag to change)
    v->addWidget(split, 1);

    auto* scroll = new FitScrollArea;
    scroll->setWidgetResizable(false);
    scroll->setFrameShape(QFrame::NoFrame);
    scroll->setWidget(root);
    setCentralWidget(scroll);
    // start at the size of the screen's free area (in the main UI the tab sets the size instead)
    const QRect avail = QGuiApplication::primaryScreen() ? QGuiApplication::primaryScreen()->availableGeometry() : QRect(0, 0, 1600, 1000);
    if (avail.width() >= 1280 && avail.height() >= 800) resize(std::min(1880, avail.width() - 20), std::min(1040, avail.height() - 40));
    else resize(1500, 940);                   // e.g. the offscreen platform (800 x 600) of the tests' --screenshot

    connect(&sock_, &QTcpSocket::readyRead, this, &Dashboard::onReadyRead);
    connect(&sock_, &QTcpSocket::connected, this, &Dashboard::onConnected);
    connect(&sock_, &QTcpSocket::disconnected, this, &Dashboard::onDisconnected);
    connect(&reconnect_, &QTimer::timeout, this, &Dashboard::tryConnect);
    connect(&tick_, &QTimer::timeout, this, &Dashboard::onTick);
    reconnect_.start(2000);
    tick_.start(500);
    clearState();
    tryConnect();
}

// 2026-12-22 (found by AddressSanitizer while screenshotting the AGC words; the code before that change had it too): the feed
// socket is a member declared before the texts its slots write. Members are destroyed in reverse order, so when the window
// closed while connected, ~QTcpSocket emitted disconnected() and onDisconnected() -> clearState() wrote into QStrings already
// destroyed (heap-use-after-free; glibc: "malloc_consolidate(): unaligned fastbin chunk detected", abort at exit).
// Cut the socket's connections to this window first.
Dashboard::~Dashboard() {
    sock_.disconnect(this);
    reconnect_.stop();
    tick_.stop();
}

void Dashboard::setConn(const QString& text) {
    conn_ = text;
    top_->setToolTip(QString("scheduler feed %1:%2").arg(host_).arg(port_));
    updateTop();
}

void Dashboard::updateTop() {
    top_->setText(QStringList{conn_, uptime_, overflows_, rate_, agcTop_, skipped_}.join(" &nbsp;&nbsp;&nbsp; "));
}

void Dashboard::clearState() {
    for (LaneCard* c : cards_) c->reset();
    for (QWidget* w : {static_cast<QWidget*>(thr_), static_cast<QWidget*>(thrApply_), static_cast<QWidget*>(ant_), static_cast<QWidget*>(antApply_)})
        w->setEnabled(false);
    { QSignalBlocker b(thr_); thr_->setValue(thr_->minimum()); }
    thrEdited_ = false;
    ant_->setPlaceholderText("1,2,3 / all / none");
    uptime_ = "Uptime " + DASH;
    overflows_ = "UHD overflows " + DASH;
    rate_ = "Rate " + DASH;
    agcTop_ = "AGC " + DASH;
    skipped_ = QString("Skipped %1").arg(skippedLines_);
    updateTop();
    buf_.clear();
}

void Dashboard::tryConnect() {
    if (sock_.state() != QAbstractSocket::UnconnectedState) return;
    setConn(QString("Feed <b style='color:#b00000'>not connected</b> to %1:%2 (retrying)").arg(host_).arg(port_));
    sock_.connectToHost(host_, port_);
}

void Dashboard::onConnected() {
    buf_.clear();
    setConn(QString("Feed connected <b style='color:#007700'>(waiting for hello)</b>"));
    for (LaneCard* c : cards_) c->setConnected(true);
    for (QWidget* w : {static_cast<QWidget*>(thr_), static_cast<QWidget*>(thrApply_), static_cast<QWidget*>(ant_), static_cast<QWidget*>(antApply_)})
        w->setEnabled(true);
}

void Dashboard::onDisconnected() {
    clearState();
    df_->setMonPaused(false, false);
    setConn(QString("Feed <b style='color:#b00000'>not connected</b> to %1:%2 (retrying)").arg(host_).arg(port_));
}

void Dashboard::onTick() {
    for (LaneCard* c : cards_) c->refreshAge();
}

void Dashboard::send(const QString& line) {
    if (sock_.state() != QAbstractSocket::ConnectedState) return;
    sock_.write(line.toUtf8() + "\n");
}

bool Dashboard::laneOf(const QJsonObject& o, int* lane) {
    double v;
    if (!num(o, "lane", &v) || v < 0 || v >= mon::NLANES || v != std::floor(v)) return false;
    *lane = int(v);
    return true;
}

void Dashboard::onReadyRead() {
    buf_ += sock_.readAll();
    int nl;
    while ((nl = buf_.indexOf('\n')) >= 0) {
        const QByteArray line = buf_.left(nl).trimmed();
        buf_.remove(0, nl + 1);
        if (!line.isEmpty()) handleLine(line);
    }
    if (buf_.size() > (4 << 20)) { buf_.clear(); ++skippedLines_; }   // no newline in 4 MB: not our feed
    skipped_ = QString("Skipped %1").arg(skippedLines_);
    updateTop();
}

void Dashboard::handleLine(const QByteArray& line) {
    QJsonParseError err;
    const QJsonDocument doc = QJsonDocument::fromJson(line, &err);
    if (err.error != QJsonParseError::NoError || !doc.isObject()) { ++skippedLines_; return; }
    const QJsonObject o = doc.object();
    const QString type = o.value("type").toString();
    int lane = 0;
    double v;
    if (type == "hello") {
        setConn(QString("Feed <b style='color:#007700'>connected, scheduler up</b>"));
        QString r = DASH;
        if (num(o, "samp_rate", &v)) r = fv(v / 1e6, 3) + " MS/s";
        QString sw = num(o, "switch_ms", &v) ? fv(v, 0) + " ms" : DASH;
        rate_ = "Rate " + r + " &middot; switch " + sw;
        updateTop();
    } else if (type == "plan") {
        if (!laneOf(o, &lane)) { ++skippedLines_; return; }
        cards_[lane]->setPlan(o);
    } else if (type == "look") {
        if (!laneOf(o, &lane)) { ++skippedLines_; return; }
        cards_[lane]->setLook(o);
        if (o.value("active").toBool(false)) {
            double t;
            const QDateTime when = num(o, "time", &t) ? QDateTime::fromMSecsSinceEpoch(qint64(t * 1000)) : QDateTime::currentDateTime();
            QString s = QString("%1 lane %2 %3  %4 MHz  peak %5 dBFS")
                            .arg(when.toString("HH:mm:ss"))
                            .arg(lane)
                            .arg(o.value("band").toString(), -20)
                            .arg(num(o, "cf", &t) ? fv(t / 1e6, 3) : DASH)
                            .arg(fnum(o, "peak", 1));
            if (num(o, "floor", &t)) s += QString("  floor %1 dBFS").arg(fv(t, 1));   // the v6 core sends no floor
            if (o.value("nb_active").toBool(false))
                s += QString("  NB line %1 MHz %2 dB bw %3 kHz").arg(fnum(o, "nb_mhz", 6), fnum(o, "nb_db", 1), fnum(o, "nb_bw_khz", 1));
            log_->appendPlainText(s);
        }
    } else if (type == "modules") {
        if (!laneOf(o, &lane)) { ++skippedLines_; return; }
        cards_[lane]->setModules(o.value("clients").toArray());
    } else if (type == "status") {
        uptime_ = num(o, "uptime", &v) ? "Uptime " + fv(v, 0) + " s" : "Uptime " + DASH;
        overflows_ = num(o, "overflows", &v) ? "UHD overflows " + fv(v, 0) : "UHD overflows " + DASH;
        updateTop();
        // the threshold / antennas the core runs with (not a fixed 9.0 in the box): seeded once, never over the user's edit
        if (num(o, "thr_db", &v) && !thrEdited_) { QSignalBlocker b(thr_); thr_->setValue(v); }
        const QString ant = o.value("antennas").toString();
        ant_->setPlaceholderText(ant.isEmpty() ? QString("1,2,3 / all / none") : "now: " + ant);
        const QJsonArray g = o.value("gain").toArray(), pg = o.value("plan_gain").toArray(), pin = o.value("pin").toArray();
        for (int i = 0; i < mon::NLANES; ++i) {
            const bool hg = i < g.size() && g[i].isDouble(), hp = i < pg.size() && pg[i].isDouble();
            cards_[i]->setStatus(hg ? g[i].toDouble() : 0, hg, i < pin.size() ? pin[i].toString() : QString(), hp ? pg[i].toDouble() : 0, hp);
        }
        const QJsonValue dfa = o.value("df_active");                   // only a core with DF inside sends it
        df_->setMonPaused(dfa.toBool(false), dfa.isBool());
        for (int i = 0; i < mon::NLANES; ++i)                              // while DF has the radio: all 4 cards show the DF CF
            cards_[i]->setDf(dfa.toBool(false), o.value("df_cf").toDouble(0), o.value("df_rate").toDouble(0));
        // AGC (2026-12-22): the link state in the top bar; the DF words in the DF panel and, while DF runs, in each lane card
        const QJsonValue av = o.value("agc");
        int st = -1;
        if (!av.isObject()) agcTop_ = "AGC " + DASH + " (the core has no AGC port)";
        else {
            const QJsonObject a = av.toObject();
            const bool conn = a.value("connected").toBool(false), on = a.value("on").toBool(true);
            st = !conn ? 0 : !on ? 1 : 2;
            agcTop_ = !conn ? QString("AGC <b style='color:#b00000'>not connected</b> (port %1)").arg(agcview::num(a, "port", 0))
                      : !on ? QString("AGC <b style='color:#b06000'>OFF</b> (plan gains)")
                      : a.value("show_only").toBool(false)   // AGC SHOW (2026-12-22)
                            ? QString("AGC <b style='color:#1b4b82'>SHOW</b> (calculated only, plan gains) &middot; decisions %1")
                                  .arg(agcview::num(a, "decisions", 0))
                            : QString("AGC <b style='color:#007700'>ON</b> &middot; decisions %1 &middot; rejected %2")
                                  .arg(agcview::num(a, "decisions", 0), agcview::num(a, "rejected", 0));
        }
        updateTop();
        const QJsonObject dag = o.value("df_agc").toObject();
        const QJsonArray dl = dag.value("lanes").toArray();
        for (int i = 0; i < mon::NLANES; ++i) {
            cards_[i]->setAgcState(st);
            cards_[i]->setDfAgc(i < dl.size() ? dl[i].toObject() : QJsonObject(), i < dl.size());
        }
        df_->setAgc(dag, dfa.toBool(false));
    } else {
        ++skippedLines_;   // unknown or missing type
    }
}
