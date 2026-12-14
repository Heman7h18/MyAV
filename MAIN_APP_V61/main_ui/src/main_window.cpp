#include "main_window.hpp"

#include "x11_windows.hpp"

#include <QApplication>
#include <QCloseEvent>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QHBoxLayout>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QListWidget>
#include <QMessageBox>
#include <QPainter>
#include <QPixmap>
#include <QProcess>
#include <QPushButton>
#include <QStackedWidget>
#include <QTimer>
#include <QVBoxLayout>
#include <QCursor>
#include <QResizeEvent>
#include <QScrollArea>
#include <QShowEvent>

#include <csignal>
#include <cstdio>
#include <sys/types.h>
#include <unistd.h>

namespace {
const bool g_dbg = qEnvironmentVariableIsSet("MAIN_UI_DEBUG");   // keyboard trace on stderr

// our native window that holds another program's window; keeps it the same size as itself
class EmbedHost : public QWidget {
public:
    explicit EmbedHost(QWidget* parent) : QWidget(parent) {
        setAttribute(Qt::WA_NativeWindow);
        setAttribute(Qt::WA_DontCreateNativeAncestors);
        setAttribute(Qt::WA_OpaquePaintEvent);
        setMinimumSize(200, 150);
        setFocusPolicy(Qt::NoFocus);
    }
    uint32_t child = 0;
    QSize child_min;
    void follow_min() {                           // never smaller than the program allows: the scroll area scrolls instead
        const QSize m = x11::min_size(child);
        if (m == child_min) return;
        child_min = m;
        const qreal r = devicePixelRatioF();
        setMinimumSize(std::max(200, int(m.width() / r)), std::max(150, int(m.height() / r)));
    }
    void fit() {
        if (!child) return;
        const qreal r = devicePixelRatioF();
        x11::resize(child, int(width() * r), int(height() * r));
    }
protected:
    void resizeEvent(QResizeEvent* ev) override { QWidget::resizeEvent(ev); fit(); }
    void showEvent(QShowEvent* ev) override { QWidget::showEvent(ev); fit(); }
};

const QColor kGreen(0x2e, 0xa0, 0x43), kYellow(0xd4, 0xa0, 0x17), kGrey(0x8a, 0x8a, 0x8a), kRed(0xc0, 0x39, 0x2b);

QIcon dot(const QColor& c) {
    QPixmap p(14, 14);
    p.fill(Qt::transparent);
    QPainter g(&p);
    g.setRenderHint(QPainter::Antialiasing);
    g.setBrush(c);
    g.setPen(Qt::NoPen);
    g.drawEllipse(1, 1, 12, 12);
    return QIcon(p);
}

QString expand(QString s, const QString& root) {
    s.replace("${ROOT}", root);
    s.replace("${HOME}", QDir::homePath());
    const QByteArray qt6 = qgetenv("MAIN_UI_QT6_ROOT");
    s.replace("${QT6}", QString::fromLocal8Bit(qt6));
    return s;
}
}  // namespace

MainWindow::MainWindow(const QString& config_path, QWidget* parent) : QMainWindow(parent) {
    load_config(config_path);
    build_ui();
    uptime_.start();
    timer_ = new QTimer(this);
    connect(timer_, &QTimer::timeout, this, &MainWindow::refresh);
    timer_->start(1000);
    QTimer::singleShot(300, this, &MainWindow::refresh);
    focus_timer_ = new QTimer(this);
    connect(focus_timer_, &QTimer::timeout, this, &MainWindow::follow_focus);
    focus_timer_->start(150);
    qApp->installEventFilter(this);
    qApp->installNativeEventFilter(this);
    x11::watch_root();
}

// Keys that reach our own window while an embedded program owns the keyboard are sent on to it and not used here (a typed letter
// would otherwise also move the side menu). Keys typed with the pointer over the program reach it directly and never come here.
bool MainWindow::nativeEventFilter(const QByteArray& type, void* message, qintptr*) {
    if (type != "xcb_generic_event_t") return false;
    if (const uint32_t t = x11::time_of(message)) last_time_ = t;
    uint32_t pop = 0;
    if (x11::mapped_override(message, &pop)) {                // an embedded program's popup: on top of our window
        const uint32_t base = x11::owner_base(pop);
        for (auto& e : entries_)
            if (e.win && x11::owner_base(e.win) == base) {
                x11::raise(pop);
                if (g_dbg) fprintf(stderr, "[pop] raised 0x%x of embedded 0x%x\n", pop, e.win);
                break;
            }
    }
    const uint8_t rt = *(const uint8_t*)message & 0x7f;
    if (g_dbg && (rt == 2 || rt == 3)) fprintf(stderr, "[kbd] key %s at window 0x%x, owner 0x%x\n", rt == 2 ? "press" : "release",
                                               ((const uint32_t*)message)[3], kbd_owner_);
    if ((rt == 2 || rt == 3) && kbd_owner_) {                // XCB_KEY_PRESS / XCB_KEY_RELEASE
        for (auto& e : entries_)
            if (e.win == kbd_owner_ && e.container && e.container->isVisible()) return x11::forward_key(message, kbd_owner_);
    }
    return false;
}

void MainWindow::set_kbd_owner(uint32_t win) {
    if (win == kbd_owner_) return;
    if (g_dbg) fprintf(stderr, "[kbd] owner 0x%x -> 0x%x (active %d, X focus 0x%x)\n", kbd_owner_, win, int(isActiveWindow()), x11::input_focus());
    if (kbd_owner_ && x11::alive(kbd_owner_)) x11::tell_focus(kbd_owner_, false, last_time_);
    kbd_owner_ = win;
    if (win) x11::tell_focus(win, true, last_time_);
}

// 2026-12-05 (user: "unable to type in some tabs"): the keyboard used to follow the mouse both ways -- moving the pointer off
// the embedded UI onto our side menu / buttons took the keys back, so a field clicked a moment before stopped receiving
// typing. Now the hover only GIVES the keys to an embedded UI; our window takes them back only when one of our own widgets
// is clicked (that click reaches Qt here; clicks inside an embedded UI go to that program, never to us).
bool MainWindow::eventFilter(QObject* o, QEvent* ev) {
    if (ev->type() == QEvent::MouseButtonPress && o->isWidgetType() && static_cast<QWidget*>(o)->window() == this) set_kbd_owner(0);
    return QMainWindow::eventFilter(o, ev);
}

MainWindow::~MainWindow() {
    for (auto& e : entries_) release(e, true);
}

void MainWindow::load_config(const QString& path) {
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) {
        load_error_ = "cannot read " + path;
        return;
    }
    QJsonParseError err;
    const QJsonDocument doc = QJsonDocument::fromJson(f.readAll(), &err);
    if (doc.isNull()) {
        load_error_ = path + ": " + err.errorString();
        return;
    }
    const QJsonObject o = doc.object();
    root_ = QDir(QFileInfo(path).absolutePath()).absoluteFilePath(o.value("root").toString(".."));
    root_ = QDir::cleanPath(root_);
    for (const auto& v : o.value("entries").toArray()) {
        const QJsonObject j = v.toObject();
        Entry e;
        e.name = j.value("name").toString();
        e.note = j.value("note").toString();
        e.match_class = QRegularExpression(j.value("match_class").toString());
        e.match_title = QRegularExpression(j.value("match_title").toString());
        for (const auto& a : j.value("start").toArray()) e.start << expand(a.toString(), root_);
        e.cwd = expand(j.value("cwd").toString("${ROOT}"), root_);
        const QJsonObject env = j.value("env").toObject();
        for (auto it = env.begin(); it != env.end(); ++it) e.env.insert(it.key(), expand(it.value().toString(), root_));
        e.can_stop = j.value("can_stop").toBool(true);
        e.autostart = j.value("autostart").toBool(false) && !e.start.isEmpty();
        QString key = e.name.toLower();
        key.replace(QRegularExpression("[^a-z0-9]+"), "_");
        e.log = QDir::tempPath() + "/main_ui_" + key + ".log";
        entries_.push_back(e);
    }
}

void MainWindow::build_ui() {
    setWindowTitle("MAIN_APP - Monitoring console");
    auto* central = new QWidget(this);
    auto* h = new QHBoxLayout(central);
    h->setContentsMargins(0, 0, 0, 0);
    h->setSpacing(0);
    menu_ = new QListWidget(central);
    menu_->setFixedWidth(230);
    menu_->setIconSize(QSize(14, 14));
    menu_->setStyleSheet("QListWidget { font-size: 11pt; } QListWidget::item { padding: 10px 6px; }");
    stack_ = new QStackedWidget(central);
    h->addWidget(menu_);
    h->addWidget(stack_, 1);
    setCentralWidget(central);
    for (auto& e : entries_) {
        e.item = new QListWidgetItem(dot(kGrey), e.name, menu_);
        e.item->setToolTip(e.note);
        stack_->addWidget(make_page(e));
    }
    connect(menu_, &QListWidget::currentRowChanged, stack_, &QStackedWidget::setCurrentIndex);
    if (!entries_.empty()) menu_->setCurrentRow(0);
}

QWidget* MainWindow::make_page(Entry& e) {
    e.page = new QWidget;
    e.body = new QVBoxLayout(e.page);
    e.body->setContentsMargins(4, 4, 4, 4);
    auto* bar = new QHBoxLayout;
    auto* title = new QLabel("<b>" + e.name.toHtmlEscaped() + "</b>", e.page);
    e.status = new QLabel(e.page);
    e.start_btn = new QPushButton("Start", e.page);
    e.stop_btn = new QPushButton("Stop", e.page);
    e.pop_btn = new QPushButton("Pop out", e.page);
    e.start_btn->setToolTip(e.start.isEmpty() ? "Started elsewhere: " + e.note : "Runs: " + e.start.join(' '));
    e.start_btn->setEnabled(!e.start.isEmpty());
    e.stop_btn->setToolTip(e.can_stop ? "Closes this UI (SIGTERM)" : "Not stopped from here: " + e.note);
    e.pop_btn->setToolTip("Show this UI in its own window / take it back in here");
    bar->addWidget(title);
    bar->addSpacing(12);
    bar->addWidget(e.status, 1);
    bar->addWidget(e.start_btn);
    bar->addWidget(e.stop_btn);
    bar->addWidget(e.pop_btn);
    e.body->addLayout(bar);
    e.placeholder = new QLabel(e.page);
    e.placeholder->setAlignment(Qt::AlignCenter);
    e.placeholder->setWordWrap(true);
    e.placeholder->setStyleSheet("color: #777; font-size: 12pt;");
    e.body->addWidget(e.placeholder, 1);
    Entry* ep = &e;   // entries_ is never resized after load_config
    connect(e.start_btn, &QPushButton::clicked, this, [this, ep] { start(*ep); });
    connect(e.stop_btn, &QPushButton::clicked, this, [this, ep] { stop(*ep); });
    connect(e.pop_btn, &QPushButton::clicked, this, [this, ep] { toggle_pop(*ep); });
    show_state(e, "not running", kGrey);
    return e.page;
}

void MainWindow::show_state(Entry& e, const QString& text, const QColor& c) {
    e.status->setText(text);
    e.item->setIcon(dot(c));
    const bool here = e.win != 0, out = e.outside != 0;
    e.stop_btn->setEnabled(e.can_stop && (here || out));
    e.pop_btn->setEnabled(here || out);
    e.pop_btn->setText(here ? "Pop out" : "Embed");
    e.start_btn->setEnabled(!e.start.isEmpty() && !here && !out);
    if (!here) {
        QString p = out ? "Running in its own window. Press Embed to show it here."
                        : (e.start.isEmpty() ? "Not running.\n" + e.note : "Not running. Press Start.\n" + e.note);
        e.placeholder->setText(p);
        e.placeholder->show();
    } else {
        e.placeholder->hide();
    }
}

void MainWindow::refresh() {
    if (!x11::available()) {
        for (auto& e : entries_) show_state(e, "X11 not available: cannot embed (start with QT_QPA_PLATFORM=xcb)", kRed);
        return;
    }
    const auto wins = x11::top_level_windows();
    const uint32_t me = (uint32_t)::getpid();
    for (auto& e : entries_) {
        if (e.win) {                                  // embedded: still there?
            // gone, or no longer inside our host: X can give a restarted program's new window the SAME id as its old one
            // (seen 2026-11-28 with the drone UI), so "alive" alone kept the old entry and the new window was never taken
            const bool ours = e.host && x11::parent_of(e.win) == (uint32_t)static_cast<EmbedHost*>(e.host)->winId();
            if (!x11::alive(e.win) || !ours) {
                release(e, false);
                show_state(e, "closed", kGrey);
            } else if (e.host) {
                static_cast<EmbedHost*>(e.host)->follow_min();
            }
            continue;
        }
        const x11::Win* found = nullptr;
        for (const auto& w : wins) {
            if (w.pid == me || !w.viewable || w.w < 200 || w.h < 150) continue;
            const bool cls_ok = e.match_class.pattern().isEmpty() || e.match_class.match(w.instance).hasMatch() ||
                                e.match_class.match(w.cls).hasMatch();
            const bool title_ok = e.match_title.pattern().isEmpty() || e.match_title.match(w.title).hasMatch();
            if (cls_ok && title_ok) { found = &w; break; }
        }
        if (!found) {
            if (e.outside) { e.outside = 0; e.popped_out = false; }
            if (e.autostart && !e.autostart_done && uptime_.elapsed() > 4000) {   // give already running UIs time to be found first
                e.autostart_done = true;
                start(e);
                continue;
            }
            if (!e.started_pid) show_state(e, "not running", kGrey);
            continue;
        }
        e.autostart_done = true;          // autostart = start it if it is not running when the main UI starts; never re-spawn it later
        if (e.popped_out) {
            e.outside = found->id;
            e.win_pid = found->pid;
            show_state(e, "running in its own window", kYellow);
            continue;
        }
        embed(e, found->id, found->pid);
    }
}

void MainWindow::embed(Entry& e, uint32_t id, uint32_t pid) {
    auto* scroll = new QScrollArea(e.page);       // a UI whose minimum size is bigger than the space scrolls
    scroll->setWidgetResizable(true);
    scroll->setFrameShape(QFrame::NoFrame);
    auto* host = new EmbedHost(scroll);
    scroll->setWidget(host);
    e.body->addWidget(scroll, 1);
    e.placeholder->hide();
    const uint32_t hid = (uint32_t)host->winId();      // creates our native window
    if (!x11::take(id, hid)) {
        e.body->removeWidget(scroll);
        scroll->deleteLater();
        show_state(e, "could not take its window (closed meanwhile?)", kRed);
        return;
    }
    host->child = id;
    host->follow_min();
    host->fit();
    e.container = scroll;
    e.host = host;
    e.win = id;
    e.win_pid = pid;
    e.outside = 0;
    show_state(e, QString("shown here (window 0x%1, pid %2)").arg(id, 0, 16).arg(pid), kGreen);
}

void MainWindow::follow_focus() {
    // While our window is the active one, the embedded UI under the mouse gets the keyboard; it keeps it (also when the mouse
    // moves away) until one of our own widgets is clicked, its page is left, or our window loses the focus to another program.
    // "our window has the user" = X input focus on our window (or on the owner itself). Not Qt's isActiveWindow(): when the
    // embedded program grabs the keyboard for one of its popups (a drop-down list), Qt marks us inactive for the grab; taking
    // the keyboard back then sent the program a focus-out, and Qt closes popups on focus-out (the list vanished after 0.25 s)
    const uint32_t f = x11::input_focus();
    if (f != (uint32_t)winId() && !(kbd_owner_ && f == kbd_owner_)) { set_kbd_owner(0); return; }
    uint32_t want = kbd_owner_;
    bool owner_shown = false;
    const QPoint g = QCursor::pos();
    for (auto& e : entries_) {
        if (!e.win || !e.container || !e.container->isVisible()) continue;
        if (e.win == kbd_owner_) owner_shown = true;
        QWidget* vp = static_cast<QScrollArea*>(e.container)->viewport();
        if (vp->rect().contains(vp->mapFromGlobal(g))) { want = e.win; owner_shown = true; }
    }
    if (!owner_shown) want = 0;                               // its page was left, popped out or closed
    set_kbd_owner(want);
}

// to_desktop: hand the (still running) window back to the desktop as a normal window; otherwise it is already gone
void MainWindow::release(Entry& e, bool to_desktop) {
    if (!e.win) return;
    const uint32_t id = e.win;
    if (kbd_owner_ == id) { x11::tell_focus(id, false, last_time_); kbd_owner_ = 0; }
    if (to_desktop && x11::alive(id)) {
        const QPoint p = mapToGlobal(QPoint(60, 60));
        x11::release_to_desktop(id, p.x(), p.y());
    }
    if (e.container) {
        e.body->removeWidget(e.container);
        if (e.host) static_cast<EmbedHost*>(e.host)->child = 0;
        e.container->hide();
        e.container->deleteLater();       // only our host window: the program's window was handed back above (or is gone)
    }
    e.container = nullptr;
    e.host = nullptr;
    e.win = 0;
    x11::flush();
}

void MainWindow::start(Entry& e) {
    if (e.start.isEmpty()) return;
    QProcess p;
    p.setProgram(e.start.first());
    p.setArguments(e.start.mid(1));
    p.setWorkingDirectory(e.cwd);
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    // the main UI runs with the private Qt6 in its environment; a module UI gets the environment the main UI was started with
    // (a Qt5 program would otherwise try to load the Qt6 plugins), plus its own settings from the config
    env.remove("QT_PLUGIN_PATH");
    env.remove("QT_QPA_PLATFORM");
    if (env.contains("MAIN_UI_PARENT_LD_LIBRARY_PATH")) env.insert("LD_LIBRARY_PATH", env.value("MAIN_UI_PARENT_LD_LIBRARY_PATH"));
    else env.remove("LD_LIBRARY_PATH");
    if (env.value("LD_LIBRARY_PATH").isEmpty()) env.remove("LD_LIBRARY_PATH");
    for (auto it = e.env.begin(); it != e.env.end(); ++it) env.insert(it.key(), it.value());
    p.setProcessEnvironment(env);
    p.setStandardOutputFile(e.log);
    p.setStandardErrorFile(e.log, QIODevice::Append);
    qint64 pid = 0;
    if (!p.startDetached(&pid)) {
        show_state(e, "start failed: " + p.errorString() + " (" + e.start.first() + ")", kRed);
        return;
    }
    e.started_pid = pid;
    e.popped_out = false;
    show_state(e, QString("starting (pid %1, log %2) ...").arg(pid).arg(e.log), kYellow);
}

void MainWindow::stop(Entry& e) {
    const uint32_t pid = e.win_pid ? e.win_pid : (uint32_t)e.started_pid;
    if (!e.can_stop || !pid) {
        QMessageBox::information(this, e.name, pid ? "This UI is not stopped from here.\n" + e.note
                                                   : "Its process id is unknown (the window does not tell it); close it from its own window.");
        return;
    }
    if (QMessageBox::question(this, "Stop " + e.name, QString("Close the %1 UI (pid %2)?").arg(e.name).arg(pid)) != QMessageBox::Yes) return;
    ::kill((pid_t)pid, SIGTERM);
    show_state(e, "stopping ...", kYellow);
}

void MainWindow::toggle_pop(Entry& e) {
    if (e.win) {
        e.popped_out = true;
        const uint32_t id = e.win;
        release(e, true);
        show_state(e, "running in its own window", kYellow);
        // bring it to the front: once the window manager has framed it, ask for activation every 300 ms until it really has the
        // focus (mutter ignores a request that arrives while it is still mapping the window), for up to 3 s. Timestamp 0: mutter
        // then takes the current server time. The Pop out click's own time is OLDER than the focus change the release itself
        // causes (focus back to this window), and mutter turns such a request into a "... is ready" notice (2026-12-07)
        auto* poll = new QTimer(this);
        auto* tries = new int(0);
        connect(poll, &QTimer::timeout, this, [poll, tries, id] {
            const bool done = !x11::alive(id) || x11::input_focus() == id || ++*tries > 30;
            if (!done && x11::framed(id) && *tries % 3 == 0) {
                x11::activate(id, 0);
                if (g_dbg) std::fprintf(stderr, "[pop] activate 0x%x (try %d)\n", id, *tries);
            }
            if (done && g_dbg) std::fprintf(stderr, "[pop] 0x%x %s after %d tries\n", id, x11::input_focus() == id ? "has the focus" : "NOT focused", *tries);
            if (done) { poll->stop(); poll->deleteLater(); delete tries; }
        });
        poll->start(100);
    } else if (e.outside || e.popped_out) {
        e.popped_out = false;
        e.outside = 0;
        refresh();
    }
}

void MainWindow::closeEvent(QCloseEvent* ev) {
    // the module UIs keep running: give every embedded window back to the desktop
    for (auto& e : entries_) release(e, true);
    ev->accept();
}
