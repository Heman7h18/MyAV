// df_console.hpp - the operator's DF window (DF plan 2026-12-21, 2nd cuts/DF_BUILD_PLAN.html).
//
//   df_gate control port (5812)  <-- "list" every second; approve / reject / hold / release / end / stop / tomon / mode / cycles /
//                                    prio (order) / looks / priority / custom group / custom bands (the gate's own commands); the gate
//                                    passes the order and the looks on to the DF scheduler
//   DF scheduler status (5804)   --> one "df_status" JSON line on every change (phase, bands, track plan, AZ / EL per source)
//   DF scheduler sub port (5803) --> every P4 answer (AZ / EL, no IQ): the same feed as the Operations window's DF results
//                                    (2026-12-22, HemP: AZ / EL shown there but not here: the status only has the live track plan,
//                                    empty between cycles and after DF; the answers now stay in a table and on the sky view)
//
// What it shows:
//   header      gate / core / DF scheduler / AoA connected, and the state: MONITORING | DF STARTING | DF RUNNING (monitoring paused N s)
//   Switch      Automatic (DF every N drone cycles) / Manual (only on Approve); "drone cycle k of N"; N can be changed
//   Priority    the order (drone > GNSS > IMSI, Up / Down) and the looks per round (drone 5, other 2), both live; then
//               Default (every waiting band) / Custom (group drone / other / all, and the bands to DF; the band list is the
//               requests received)
//   Requests    the gate's queue (band, from, group, state); Approve / Reject / Hold / End on the selected row
//   Current run the DF scheduler's phase, the bands and their sources, the track plan (looks, answers, AZ / EL), a sky view
//   STOP DF     ends the whole run (mode unchanged); Back to MON ends it and switches to Manual
// It holds no state of its own: everything shown is what the gate and the DF scheduler report; every button is one gate command.
#pragma once
#include <QDateTime>
#include <QJsonArray>
#include <QJsonObject>
#include <QStringList>
#include <QTcpSocket>
#include <QWidget>
#include <deque>

class QLabel;
class QListWidget;
class QPushButton;
class QRadioButton;
class QSpinBox;
class QTableWidget;
class SkyView;

class DfConsole : public QWidget {
public:
    DfConsole(QString gate, QString status, QString sub = "127.0.0.1:5803");
    ~DfConsole() override;
    // test / automation (--script): the same code as the buttons
    //   approve ID | reject ID | hold ID | end ID | auto | manual | cycles N | up NAME | down NAME | looks D O | default | custom |
    //   group drone|other|all | bands all|MHz,MHz | stop | tomon | dump FILE.json
    void action(const QStringList& a);

private:
    void tick();
    void gate_send(const QString& cmd);
    void on_gate_data();
    void on_status_data();
    void on_sub_data();
    void refresh_answers();
    void apply_list(const QJsonObject& o, bool controls);
    void refresh();
    void refresh_header();
    void refresh_switch(bool controls);
    void refresh_priority(bool controls);
    void refresh_queue();
    void refresh_run();
    int selected_id() const;
    int target(bool waiting) const;     // the selected row if it fits, else the first waiting (by priority) / running row
    void row_command(const QString& cmd, bool waiting);
    void send_bands();
    void move_order(int d);             // the selected source one place up (-1) / down (+1)
    void send_looks();
    void select_id(int id);
    void note(const QString& s);
    void dump(const QString& file) const;

    QString gate_addr_, status_addr_, sub_addr_;
    QTcpSocket gate_, status_, sub_;
    QByteArray gate_buf_, status_buf_, sub_buf_;
    // the AoA's answers from the sub port, newest first (at most 300); az / el NaN = "not found"
    struct Answer { qint64 ms; double cf; int src, source; double az, el; quint32 req; };
    std::deque<Answer> answers_;
    const Answer* last_valid(double cf) const;            // the newest answer with AZ on this band
    std::deque<QString> pending_;       // commands sent to the gate, answers come back in order
    QJsonObject list_, st_;             // the gate's last "list" answer, the DF scheduler's last status
    bool status_seen_ = false;
    QDateTime st_time_;                 // when the last status line came
    // the last cycle's track plan: a cycle is a scan period + track round(s); while the next cycle scans the scheduler has no track
    // plan, and the last AZ / EL stay on the screen (marked) until DF ends
    QJsonArray last_track_;
    int last_track_cycle_ = 0;

    QLabel *badge_, *gate_lbl_, *core_lbl_, *sched_lbl_, *aoa_lbl_;
    QRadioButton *auto_rb_, *manual_rb_;
    QSpinBox* cycles_sb_;
    QLabel* cycle_lbl_;
    QRadioButton *def_rb_, *custom_rb_, *g_drone_, *g_other_, *g_all_;
    QLabel* prio_lbl_;
    QListWidget* order_;                // the gate's priority order (item data: source number)
    QPushButton *order_up_, *order_down_;
    QSpinBox *looks_d_, *looks_o_;
    QListWidget* bands_;
    QTableWidget* queue_;
    QPushButton *approve_, *reject_, *hold_, *end_;
    QLabel *run_lbl_, *phase_lbl_, *bands_lbl_;
    QTableWidget* track_;
    SkyView* sky_;
    QTableWidget* answers_tbl_;
    QLabel* answers_lbl_;
    QPushButton *stop_, *tomon_;
    QLabel *paused_lbl_, *note_lbl_;
};
