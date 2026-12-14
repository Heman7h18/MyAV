// polar.hpp - compass view of the DF answers: one line per answer (AZ), newest bright, older fading. Draws only what it was
// given (P4 answers from the DF sub port); an empty plot says so.
#pragma once
#include <QWidget>
#include <deque>

class PolarView : public QWidget {
public:
    explicit PolarView(QWidget* p = nullptr);
    void add(double az_deg, double el_deg, int source_no, qint64 ms);
    void clearAll();
    QSize sizeHint() const override { return {260, 260}; }

protected:
    void paintEvent(QPaintEvent*) override;

private:
    struct Pt { double az, el; int src; qint64 ms; };
    std::deque<Pt> pts_;
};
