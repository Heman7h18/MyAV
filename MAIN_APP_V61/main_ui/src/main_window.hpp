// Main UI: one window, a side menu, every module's own UI shown inside it unchanged.
#pragma once
#include <QElapsedTimer>
#include <QHash>
#include <QAbstractNativeEventFilter>
#include <QMainWindow>
#include <QRegularExpression>
#include <QStringList>

#include <cstdint>
#include <vector>

class QLabel;
class QListWidget;
class QListWidgetItem;
class QPushButton;
class QStackedWidget;
class QVBoxLayout;
class QWindow;
class QTimer;

struct Entry {
    // from config/main_ui.json
    QString name, note, cwd, log;
    QRegularExpression match_class, match_title;     // both must match (an empty one matches everything)
    QStringList start;                               // program + arguments; empty = started elsewhere (e.g. by the core)
    QHash<QString, QString> env;
    bool can_stop = true;
    bool autostart = false;        // start it once by itself when no window is found a few seconds after the main UI starts
    bool autostart_done = false;
    // runtime
    uint32_t win = 0;              // the embedded X11 window (0 = none)
    uint32_t win_pid = 0;          // its _NET_WM_PID
    uint32_t outside = 0;          // a matching window that runs in its own window (popped out)
    bool popped_out = false;       // the user asked for its own window: do not embed it again until "Embed"
    qint64 started_pid = 0;        // what Start launched (may exit at once when it is a launcher)
    QWidget* container = nullptr; // scroll area holding the host
    QWidget* host = nullptr;      // EmbedHost: our native window the program's window lives in
    // page widgets
    QListWidgetItem* item = nullptr;
    QWidget* page = nullptr;
    QVBoxLayout* body = nullptr;
    QLabel *status = nullptr, *placeholder = nullptr;
    QPushButton *start_btn = nullptr, *stop_btn = nullptr, *pop_btn = nullptr;
};

class MainWindow : public QMainWindow, public QAbstractNativeEventFilter {
    Q_OBJECT
public:
    MainWindow(const QString& config_path, QWidget* parent = nullptr);
    ~MainWindow() override;
    QString load_error() const { return load_error_; }

protected:
    void closeEvent(QCloseEvent* e) override;
    bool eventFilter(QObject* o, QEvent* ev) override;   // a click on our own widgets takes the keyboard back
public:
    bool nativeEventFilter(const QByteArray& type, void* message, qintptr* result) override;   // keys -> the embedded program

private:
    void load_config(const QString& path);
    void build_ui();
    QWidget* make_page(Entry& e);
    void refresh();                       // every second: find / embed / notice closed windows
    void embed(Entry& e, uint32_t id, uint32_t pid);
    void release(Entry& e, bool to_desktop);
    void start(Entry& e);
    void stop(Entry& e);
    void toggle_pop(Entry& e);
    void show_state(Entry& e, const QString& text, const QColor& dot);
    void follow_focus();                  // keyboard to the embedded UI under the mouse / clicked last (see set_kbd_owner)
    void set_kbd_owner(uint32_t win);     // which embedded window gets the keys (0 = our own widgets); tells both sides

    std::vector<Entry> entries_;
    QString root_, load_error_;
    QListWidget* menu_ = nullptr;
    QStackedWidget* stack_ = nullptr;
    QTimer* timer_ = nullptr;
    QTimer* focus_timer_ = nullptr;
    QElapsedTimer uptime_;
    uint32_t kbd_owner_ = 0;              // embedded window that receives the keyboard (never X focus: see x11::tell_focus)
    uint32_t last_time_ = 0;              // newest X server time seen (XEmbed messages carry one)
};
