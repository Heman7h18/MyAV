// ops_console - the Operations tab of the main application (see ops_window.hpp).
//   ops_console [--root MAIN_APP] [--feed-port 5310] [--gate-port 5812] [--sub-port 5803] [--core-log FILE] [--conf FILE]
//               [--runall FILE] [--script FILE] [--screenshot FILE.png --wait MS]
// --script: test / automation, one action per line "MS action args" (MS after the start), the same code as the buttons:
//   enable L | disable L | gain L DB|AUTO | lock L BAND | unlock L | approve ID | reject ID | end ID | approve-first |
//   reject-first | set-rate L HZ | set-on L 0|1 | save | select-lane L | shot FILE.png | quit      (L = FPGA lane 0..3)
#include "ops_window.hpp"

#include <algorithm>

#include <QApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QScreen>
#include <QTextStream>
#include <QTimer>
#include <csignal>

static volatile std::sig_atomic_t g_stop = 0;
static void on_stop_signal(int) { g_stop = 1; }   // only a flag: quit() is not safe inside a signal handler

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    app.setApplicationName("ops_console");           // X11 WM_CLASS: the main UI embeds the window by it
    OpsConfig cfg;
    cfg.root = QDir(QCoreApplication::applicationDirPath() + "/../..").absolutePath();
    QString script, shot;
    int wait_ms = 0;
    const QStringList a = app.arguments();
    for (int i = 1; i < a.size(); i++) {
        auto next = [&]() { return i + 1 < a.size() ? a[++i] : QString(); };
        if (a[i] == "--root") cfg.root = next();
        else if (a[i] == "--feed-port") cfg.feed_port = quint16(next().toInt());
        else if (a[i] == "--gate-port") cfg.gate_port = quint16(next().toInt());
        else if (a[i] == "--sub-port") cfg.sub_port = quint16(next().toInt());
        else if (a[i] == "--core-log") cfg.core_log = next();
        else if (a[i] == "--conf") cfg.conf = next();
        else if (a[i] == "--runall") cfg.runall = next();
        else if (a[i] == "--script") script = next();
        else if (a[i] == "--screenshot") shot = next();
        else if (a[i] == "--wait") wait_ms = next().toInt();
        else { fprintf(stderr, "unknown option %s\n", qPrintable(a[i])); return 2; }
    }
    if (cfg.core_log.isEmpty()) cfg.core_log = cfg.root + "/cpp/mon_scheduler.log";
    if (cfg.conf.isEmpty()) cfg.conf = cfg.root + "/config/lanes.conf";
    if (cfg.runall.isEmpty()) cfg.runall = cfg.root + "/run_all.sh";

    OpsWindow w(cfg);
    w.setWindowTitle("Operations: MON + DF");
    // 2026-12-04: start at the screen's free area (was a fixed 1500 x 950, which squeezed the settings grid; in the main UI
    // the tab sets the size)
    const QScreen* s = QGuiApplication::primaryScreen();
    if (s && s->availableGeometry().width() >= 1280 && s->availableGeometry().height() >= 800) {
        const QRect a = s->availableGeometry();
        w.resize(std::min(1880, a.width() - 20), std::min(1040, a.height() - 40));
    } else {                                  // e.g. the offscreen platform (800 x 600) of the offline test's screenshot
        w.resize(1500, 950);
    }
    w.show();

    std::signal(SIGINT, on_stop_signal);
    std::signal(SIGTERM, on_stop_signal);
    QTimer stop_poll;
    QObject::connect(&stop_poll, &QTimer::timeout, &app, [] { if (g_stop) QApplication::quit(); });
    stop_poll.start(100);

    if (!script.isEmpty()) {
        QFile f(script);
        if (!f.open(QIODevice::ReadOnly | QIODevice::Text)) { fprintf(stderr, "cannot read %s\n", qPrintable(script)); return 2; }
        QTextStream in(&f);
        while (!in.atEnd()) {
            const QString l = in.readLine().trimmed();
            if (l.isEmpty() || l.startsWith('#')) continue;
            const QStringList p = l.split(' ', Qt::SkipEmptyParts);
            const int ms = p[0].toInt();
            const QStringList act = p.mid(1);
            QTimer::singleShot(ms, &w, [&w, act] {
                printf("script: %s\n", qPrintable(act.join(' ')));
                fflush(stdout);
                if (act.value(0) == "quit") QApplication::quit();
                else if (act.value(0) == "shot") w.grab().save(act.value(1));
                else w.action(act);
            });
        }
    }
    if (!shot.isEmpty())
        QTimer::singleShot(wait_ms, &w, [&w, shot] { w.grab().save(shot); QApplication::quit(); });
    return app.exec();
}
