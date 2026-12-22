// Qt dashboard of the C++ monitoring system. Talks only the JSON-lines feed + text control lines (PROTOCOL.md, section 2).
// Everything shown comes from a received message; a value that was not received is shown as an em dash.
#pragma once
#include <QGroupBox>
#include <QHash>
#include <QJsonArray>
#include <QJsonObject>
#include <QMainWindow>
#include <QTcpSocket>
#include <QTimer>
#include <QVector>

class QComboBox;
class QDoubleSpinBox;
class QLabel;
class QPlainTextEdit;
class QPushButton;
class QTableWidget;
class DfPanel;

// Spectrum of the last look: `spec` bins in dBFS over span_hz around cf_hz, DC at bin N/2.
class SpectrumWidget : public QWidget {
    Q_OBJECT
public:
    explicit SpectrumWidget(QWidget* p = nullptr);
    void setLook(const QVector<float>& spec, double cf_hz, double span_hz, double nb_mhz);  // nb_mhz NaN = none
    void clear();
    QSize minimumSizeHint() const override { return QSize(240, 110); }
    QSize sizeHint() const override { return QSize(480, 170); }

protected:
    void paintEvent(QPaintEvent*) override;

private:
    QVector<float> spec_;
    double cf_ = 0, span_ = 0, nb_mhz_ = 0;
};

// Waterfall (2026-12-03, HemP): one row per look spectrum, newest at the top, colour = dBFS. On a locked band it is a true
// waterfall of that band; while scanning, each row is the look of that moment (its band name is drawn at the right edge where it changes).
class WaterfallWidget : public QWidget {
    Q_OBJECT
public:
    explicit WaterfallWidget(QWidget* p = nullptr) : QWidget(p) { setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Expanding); }
    void addRow(const QVector<float>& spec, const QString& band);
    void clear();
    QSize minimumSizeHint() const override { return QSize(240, 70); }
    QSize sizeHint() const override { return QSize(480, 150); }

protected:
    void paintEvent(QPaintEvent*) override;

private:
    struct Row { QVector<float> spec; QString band; };
    QVector<Row> rows_;                                     // newest first
    static constexpr int MAX_ROWS = 150;
};

class LaneCard : public QGroupBox {
    Q_OBJECT
public:
    explicit LaneCard(int lane, QWidget* p = nullptr);  // lane 1..4
    void reset();                                         // scheduler not connected: drop everything shown
    void setConnected(bool on);
    void setPlan(const QJsonObject& m);
    void setLook(const QJsonObject& m);
    void setModules(const QJsonArray& clients);
    void setStatus(double gain, bool haveGain, const QString& pin, double planGain, bool havePlanGain);
    // DF has the radio: this lane is on the DF CF with the other 3 (shared LO); cf 0 = not tuned yet
    void setDf(bool on, double cf_hz, double rate_hz);
    // AGC words (2026-12-22): the AGC link state from the status line (-1 no AGC port / unknown, 0 not connected, 1 OFF, 2 ON)
    // and, while DF has the radio, the words this lane's DF antenna runs at (one lane of the status line's df_agc)
    void setAgcState(int st);
    void setDfAgc(const QJsonObject& lane, bool have);
    void refreshAge();

signals:
    void command(const QString& line);  // control line for the scheduler (no newline)
    void agcChanged(const QString& line);   // a band's AGC words changed (one line for the activity log)

private:
    struct Band {
        QString name;
        double cf = 0, dwell = 0, peak = 0, floor = 0, gain = 0;
        bool hasLook = false, active = false, hasGain = false;
        QString pkt;                        // the AGC's 3 packets of the band's last look, exact bytes ("" = no AGC decision)
        qint64 lastMs = 0;
    };
    int lane_;
    QString name_, port_;
    QVector<Band> bands_;
    QHash<QString, int> row_;
    QLabel* now_;
    bool dfOn_ = false;
    QString nowSaved_;
    QLabel* agc_;                               // AGC words the lane's last look ran at (2026-12-22)
    QString agcSaved_;                          // agc_ while DF shows the DF words
    int agcState_ = -1;
    QHash<QString, QString> agcKey_;            // band -> its last words (change log)
    QLabel* pinLabel_;
    SpectrumWidget* spec_;
    WaterfallWidget* fall_ = nullptr;
    QTableWidget* table_;
    QLabel* mods_;                              // modules on this lane's buffer (one line; was a 3-column table)
    QDoubleSpinBox* gain_;
    QPushButton *apply_, *auto_, *lock_, *unlock_;
    QComboBox* band_;
    bool connected_ = false, gainEdited_ = false;
    void updateTitle();
    void updateRow(int r);
    void updateEnabled();
};

class Dashboard : public QMainWindow {
    Q_OBJECT
public:
    Dashboard(const QString& host, quint16 port, quint16 df_sub_port, quint16 df_module_port, QWidget* p = nullptr);
    ~Dashboard() override;
    DfPanel* dfPanel() const { return df_; }

private slots:
    void onReadyRead();
    void onConnected();
    void onDisconnected();
    void onTick();
    void tryConnect();

private:
    void handleLine(const QByteArray& line);
    void send(const QString& line);
    void clearState();
    void setConn(const QString& text);
    bool laneOf(const QJsonObject& o, int* lane);

    QString host_;
    quint16 port_;
    QTcpSocket sock_;
    QByteArray buf_;
    QTimer reconnect_, tick_;
    LaneCard* cards_[4];
    QLabel* top_;                               // the feed state line (wraps at large fonts instead of widening the window)
    QString conn_, uptime_, overflows_, skipped_, rate_, agcTop_;
    void updateTop();
    QPlainTextEdit* log_;
    DfPanel* df_;
    // 2026-12-04: the detector threshold and the antenna switch act on every lane, so they are set once in the top bar
    // (they were repeated in each of the 4 lane cards)
    QDoubleSpinBox* thr_;                       // MAIN_APP_V6: FPGA detector threshold (all lanes) -> "THR <dB>"
    class QLineEdit* ant_;                      // MAIN_APP_V6: antenna switch selection -> "ANT <1..7 list | all | none>"
    QPushButton *thrApply_, *antApply_;
    bool thrEdited_ = false;
    qint64 skippedLines_ = 0;
};
