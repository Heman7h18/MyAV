#include "sky_view.hpp"

#include <QPainter>
#include <QtMath>
#include <algorithm>
#include <cmath>

SkyView::SkyView(QWidget* p) : QWidget(p) { setMinimumSize(220, 220); }

void SkyView::set(const std::vector<Src>& s, const QString& empty_text) {
    src_ = s;
    empty_ = empty_text;
    update();
}

void SkyView::paintEvent(QPaintEvent*) {
    QPainter g(this);
    g.setRenderHint(QPainter::Antialiasing);
    const QPalette pal = palette();
    g.fillRect(rect(), pal.base());
    const double r = std::min(width(), height()) / 2.0 - 24;
    const QPointF c(width() / 2.0, height() / 2.0);
    QColor grid = pal.text().color();
    grid.setAlphaF(0.25);
    g.setPen(QPen(grid, 1));
    for (int el : {0, 30, 60}) {                                   // elevation rings
        const double rr = r * (90 - el) / 90.0;
        g.drawEllipse(c, rr, rr);
        g.drawText(QPointF(c.x() + 3, c.y() - rr + 12), QString("%1°").arg(el));
    }
    for (int a = 0; a < 360; a += 45) {                            // azimuth spokes, 0 = antenna 0, clockwise
        const double t = qDegreesToRadians(double(a));
        g.setPen(QPen(grid, 1));
        g.drawLine(c, c + QPointF(r * std::sin(t), -r * std::cos(t)));
        g.setPen(pal.text().color());
        const QPointF lp = c + QPointF((r + 13) * std::sin(t), -(r + 13) * std::cos(t));
        g.drawText(QRectF(lp.x() - 18, lp.y() - 8, 36, 16), Qt::AlignCenter, QString::number(a));
    }
    int shown = 0;
    for (const Src& s : src_) {
        if (!std::isfinite(s.az) || !std::isfinite(s.el)) continue;
        const double t = qDegreesToRadians(s.az), rr = r * std::clamp(90.0 - s.el, 0.0, 90.0) / 90.0;
        const QPointF p = c + QPointF(rr * std::sin(t), -rr * std::cos(t));
        const QColor col = s.drone ? QColor(214, 90, 32) : QColor(36, 110, 200);
        g.setPen(QPen(col, s.current ? 2.5 : 1.2, s.current ? Qt::SolidLine : Qt::DashLine));
        g.drawLine(c, p);
        g.setPen(Qt::NoPen);
        g.setBrush(col);
        const double d = s.current ? 7 : 5;
        g.drawEllipse(p, d, d);
        g.setPen(pal.text().color());
        const double tw = g.fontMetrics().horizontalAdvance(s.label);
        g.drawText(p.x() + 9 + tw > width() - 2 ? p + QPointF(-9 - tw, -6) : p + QPointF(9, -6), s.label);   // stays inside
        ++shown;
    }
    if (!shown) {
        g.setPen(pal.text().color());
        g.drawText(rect(), Qt::AlignCenter, empty_);
    }
}
