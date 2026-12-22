// sky_view.hpp - the current DF run's sources on one compass: azimuth clockwise from antenna 0 (up), ring = elevation (centre =
// 90 deg, edge = 0 deg). One mark per source with its last AZ / EL answer; the source being looked at now is drawn larger.
// Draws only what it is given (the DF scheduler's status, the AZ / EL answers); with no answer it says so.
// 2026-12-22 (HemP: "unable to see AZ/EL in the DF console"): every answer with an AZ is a spoke to the rim; an EL outside 0..90 is a
// hollow mark on the rim and says so in its label (the AoA answered EL 102-138 on 12-22: all of it was one dot at the centre); earlier
// answers (DF over) are drawn faded; the newest answer in numbers in the top-left corner.
#pragma once
#include <QColor>
#include <QString>
#include <QWidget>
#include <vector>

class SkyView : public QWidget {
public:
    struct Src { QString label; double az, el; bool drone, current; bool old = false; };   // old = an earlier answer (faded)
    explicit SkyView(QWidget* p = nullptr);
    void set(const std::vector<Src>& s, const QString& empty_text, const QString& top_text = QString());
    QSize sizeHint() const override { return {300, 300}; }

protected:
    void paintEvent(QPaintEvent*) override;

private:
    std::vector<Src> src_;
    QString empty_, top_;
};
