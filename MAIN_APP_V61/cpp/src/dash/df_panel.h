// DF panel of the dashboard (2026-11-25, DF integrated into the main application).
//
// * Results: listens on the DF scheduler's sub port (default 5803) and shows every P4 with AZ/EL (binary DF packets,
//   DF_design/packets_v0.md): one row per frequency + source, newest values, age; each result also goes to the DF log.
// * Operator request: CF (MHz) + target velocity (m/s, empty = unknown) -> a module request on the DF module port
//   (default 5801), SRC 0 (operator). "Stop" closes that connection, which ends the operator's request.
// * Monitoring state: "monitoring paused: DF active" from the core's status message (df_active).
// * AGC (2026-12-22): the LNA / DCA words, 2945 gain and the three packets the DF antennas run at (the core's status df_agc);
//   after DF they stay as "last DF".
// Everything shown comes from a received packet / message; nothing is filled in.
#pragma once
#include <QGroupBox>
#include <QHash>
#include <QJsonObject>
#include <QTcpSocket>
#include <QTimer>

class QDoubleSpinBox;
class QLabel;
class QLineEdit;
class QPlainTextEdit;
class QPushButton;
class QTableWidget;

class DfPanel : public QGroupBox {
    Q_OBJECT
public:
    DfPanel(const QString& host, quint16 sub_port, quint16 module_port, QWidget* p = nullptr);
    ~DfPanel() override;
    void setMonPaused(bool paused, bool known);   // from the core's status message
    void setAgc(const QJsonObject& df_agc, bool df_active);   // from the core's status message (df_agc; empty = none yet)
    void startRequest(double cf_mhz, const QString& velocity);   // same as typing the values and pressing Request DF

private slots:
    void subRead();
    void reqRead();
    void requestDf();
    void stopDf();
    void tick();

private:
    struct Row {
        double cf = 0, az = 0, el = 0, vel = 0;
        int src = 0, source = 0;
        quint32 req_id = 0;
        qint64 ms = 0;
    };
    void showResult(const Row& r);
    void updateState();

    QString host_;
    quint16 sub_port_, module_port_;
    QTcpSocket sub_, req_;
    QByteArray sub_buf_, req_buf_;
    QTimer reconnect_, tick_;
    QHash<QString, int> row_of_;
    QVector<Row> rows_;
    QLabel *state_, *mon_, *agc_;
    QTableWidget* table_;
    QDoubleSpinBox* cf_;
    QLineEdit* vel_;
    QPushButton *req_btn_, *stop_btn_;
    QPlainTextEdit* log_;
    quint64 results_ = 0;
};
