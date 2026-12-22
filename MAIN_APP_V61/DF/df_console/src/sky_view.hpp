// sky_view.hpp - the current DF run's sources on one compass: azimuth clockwise from antenna 0 (up), ring = elevation (centre =
// 90 deg, edge = 0 deg). One dot per tracked source with its last AZ / EL answer; the source being looked at now is drawn larger.
// Draws only what it is given (the DF scheduler's status); with no answer it says so.
#pragma once
#include <QColor>
#include <QString>
#include <QWidget>
#include <vector>

class SkyView : public QWidget {
public:
    struct Src { QString label; double az, el; bool drone, current; };
    explicit SkyView(QWidget* p = nullptr);
    void set(const std::vector<Src>& s, const QString& empty_text);
    QSize sizeHint() const override { return {300, 300}; }

protected:
    void paintEvent(QPaintEvent*) override;

private:
    std::vector<Src> src_;
    QString empty_;
};
