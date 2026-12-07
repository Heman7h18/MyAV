#include "polar.hpp"

#include <QDateTime>
#include <QPainter>
#include <QtMath>
#include <cmath>

PolarView::PolarView(QWidget* p) : QWidget(p) { setMinimumSize(180, 180); }

void PolarView::add(double az, double el, int src, qint64 ms) {
    pts_.push_back({az, el, src, ms});
    while (pts_.size() > 60) pts_.pop_front();
    update();
}

void PolarView::clearAll() { pts_.clear(); update(); }

void PolarView::paintEvent(QPaintEvent*) {
    QPainter g(this);
    g.setRenderHint(QPainter::Antialiasing);
    const QPalette pal = palette();
    g.fillRect(rect(), pal.base());
    const double r = std::min(width(), height()) / 2.0 - 22;
    const QPointF c(width() / 2.0, height() / 2.0);
    g.setPen(QPen(pal.mid().color(), 1));
    for (double f : {1.0, 0.66, 0.33}) g.drawEllipse(c, r * f, r * f);
    for (int a = 0; a < 360; a += 45) {
        const double t = qDegreesToRadians(double(a));
        g.drawLine(c, c + QPointF(r * std::sin(t), -r * std::cos(t)));
        g.setPen(pal.text().color());
        const QPointF lp = c + QPointF((r + 12) * std::sin(t), -(r + 12) * std::cos(t));
        g.drawText(QRectF(lp.x() - 16, lp.y() - 8, 32, 16), Qt::AlignCenter, QString::number(a));
        g.setPen(QPen(pal.mid().color(), 1));
    }
    if (pts_.empty()) {
        g.setPen(pal.text().color());
        g.drawText(rect(), Qt::AlignCenter, "no DF answer yet");
        return;
    }
    const qint64 now = QDateTime::currentMSecsSinceEpoch();
    static const QColor cols[] = {QColor(220, 60, 40), QColor(40, 120, 220), QColor(30, 160, 80), QColor(200, 140, 20)};
    for (size_t i = 0; i < pts_.size(); i++) {
        const Pt& p = pts_[i];
        if (!std::isfinite(p.az)) continue;
        const bool last = i + 1 == pts_.size();
        const double age = (now - p.ms) / 1000.0;
        QColor col = cols[(p.src > 0 ? p.src - 1 : 0) % 4];
        col.setAlphaF(last ? 1.0 : std::max(0.12, 0.7 - age / 60.0));
        const double t = qDegreesToRadians(p.az);
        g.setPen(QPen(col, last ? 3 : 1.5));
        g.drawLine(c, c + QPointF(r * std::sin(t), -r * std::cos(t)));
    }
    const Pt& l = pts_.back();
    g.setPen(pal.text().color());
    g.drawText(QRectF(4, 4, width() - 8, 18), Qt::AlignLeft,
               QString("S%1  AZ %2  EL %3").arg(l.src).arg(std::isfinite(l.az) ? QString::number(l.az, 'f', 1) : "null")
                   .arg(std::isfinite(l.el) ? QString::number(l.el, 'f', 1) : "null"));
}
