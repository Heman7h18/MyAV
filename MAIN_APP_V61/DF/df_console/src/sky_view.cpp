#include "sky_view.hpp"

#include <QPainter>
#include <QtMath>
#include <algorithm>
#include <cmath>

SkyView::SkyView(QWidget* p) : QWidget(p) { setMinimumSize(220, 220); }

void SkyView::set(const std::vector<Src>& s, const QString& empty_text, const QString& top_text) {
    src_ = s;
    empty_ = empty_text;
    top_ = top_text;
    update();
}

void SkyView::paintEvent(QPaintEvent*) {
    QPainter g(this);
    g.setRenderHint(QPainter::Antialiasing);
    const QPalette pal = palette();
    g.fillRect(rect(), pal.base());
    const double top_h = top_.isEmpty() ? 0 : 22;                  // room for the newest answer's line above the compass
    const double r = std::min<double>(width(), height() - top_h) / 2.0 - 24;
    const QPointF c(width() / 2.0, top_h + (height() - top_h) / 2.0);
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
    std::vector<const Src*> order;                                 // older answers first, the current source on top
    for (const Src& s : src_) if (s.old) order.push_back(&s);
    for (const Src& s : src_) if (!s.old && !s.current) order.push_back(&s);
    for (const Src& s : src_) if (!s.old && s.current) order.push_back(&s);
    for (const Src* sp : order) {
        const Src& s = *sp;
        if (!std::isfinite(s.az)) continue;                        // no AZ: nothing to draw (the AoA's "not found")
        const bool el_ok = std::isfinite(s.el) && s.el >= 0 && s.el <= 90;
        const double t = qDegreesToRadians(s.az), rr = el_ok ? r * (90.0 - s.el) / 90.0 : r;
        const QPointF p = c + QPointF(rr * std::sin(t), -rr * std::cos(t)), rim = c + QPointF(r * std::sin(t), -r * std::cos(t));
        QColor col = s.drone ? QColor(214, 90, 32) : QColor(36, 110, 200);
        if (s.old) col.setAlphaF(0.45);
        g.setPen(QPen(col, s.current ? 2.5 : 1.2, s.current || s.old ? Qt::SolidLine : Qt::DashLine));
        g.drawLine(c, rim);                                        // the bearing (AZ) as a spoke to the rim
        const double d = s.current ? 7 : 5;
        if (el_ok) {
            g.setPen(Qt::NoPen);
            g.setBrush(col);
        } else {                                                   // EL outside 0..90 (or none): hollow mark on the rim
            g.setPen(QPen(col, 2));
            g.setBrush(Qt::NoBrush);
        }
        g.drawEllipse(p, d, d);
        QColor tc = pal.text().color();
        if (s.old) tc.setAlphaF(0.6);
        g.setPen(tc);
        const QString lbl = el_ok ? s.label : s.label + (std::isfinite(s.el) ? QString("  EL %1° (not 0..90)").arg(s.el, 0, 'f', 0)
                                                                           : QString("  EL -"));
        const double tw = g.fontMetrics().horizontalAdvance(lbl);
        g.drawText(p.x() + 9 + tw > width() - 2 ? p + QPointF(-9 - tw, -6) : p + QPointF(9, -6), lbl);   // stays inside
        ++shown;
    }
    if (!top_.isEmpty()) {                                         // the newest answer in numbers
        QFont f = g.font();
        f.setBold(true);
        g.setFont(f);
        g.setPen(pal.text().color());
        g.drawText(QRectF(6, 4, width() - 12, 20), Qt::AlignLeft | Qt::AlignVCenter, top_);
    }
    if (!shown) {
        g.setPen(pal.text().color());
        g.drawText(rect(), Qt::AlignCenter, empty_);
    }
}
