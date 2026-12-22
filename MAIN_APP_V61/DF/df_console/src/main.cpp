// df_console - the operator's DF window (see df_console.hpp).
//   df_console [--gate H:P (127.0.0.1:5812)] [--status H:P (127.0.0.1:5804)] [--sub H:P (127.0.0.1:5803, the AZ / EL answers)]
//              [--script FILE] [--screenshot FILE.png --wait MS]
// --script: test / automation, one action per line "MS action args" (MS after the start), the same code as the buttons:
//   approve ID | reject ID | hold ID | end ID | auto | manual | cycles N | default | custom | group drone|other|all |
//   bands all|MHz,MHz | stop | tomon | dump FILE.json | shot FILE.png | quit
#include "df_console.hpp"

#include <QApplication>
#include <QFile>
#include <QGuiApplication>
#include <QScreen>
#include <QTextStream>
#include <QTimer>
#include <csignal>
#include <cstdio>

static volatile std::sig_atomic_t g_stop = 0;
static void on_stop_signal(int) { g_stop = 1; }   // only a flag: quit() is not safe inside a signal handler

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    app.setApplicationName("df_console");           // X11 WM_CLASS: the main UI embeds the window by it
    QString gate = "127.0.0.1:5812", status = "127.0.0.1:5804", sub = "127.0.0.1:5803", script, shot;
    int wait_ms = 0;
    const QStringList a = app.arguments();
    for (int i = 1; i < a.size(); i++) {
        auto next = [&]() { return i + 1 < a.size() ? a[++i] : QString(); };
        if (a[i] == "--gate") gate = next();
        else if (a[i] == "--status") status = next();
        else if (a[i] == "--sub") sub = next();
        else if (a[i] == "--script") script = next();
        else if (a[i] == "--screenshot") shot = next();
        else if (a[i] == "--wait") wait_ms = next().toInt();
        else { std::fprintf(stderr, "unknown option %s (see the top of src/main.cpp)\n", qPrintable(a[i])); return 2; }
    }
    DfConsole w(gate, status, sub);
    const QScreen* s = QGuiApplication::primaryScreen();
    if (s && s->availableGeometry().width() >= 1400 && s->availableGeometry().height() >= 800) w.resize(1600, 900);
    else w.resize(1500, 900);                          // e.g. the offscreen platform of the offline test's screenshot
    w.show();

    std::signal(SIGINT, on_stop_signal);
    std::signal(SIGTERM, on_stop_signal);
    QTimer stop_poll;
    QObject::connect(&stop_poll, &QTimer::timeout, &app, [] { if (g_stop) QApplication::quit(); });
    stop_poll.start(100);

    if (!script.isEmpty()) {
        QFile f(script);
        if (!f.open(QIODevice::ReadOnly | QIODevice::Text)) { std::fprintf(stderr, "cannot read %s\n", qPrintable(script)); return 2; }
        QTextStream in(&f);
        while (!in.atEnd()) {
            const QString l = in.readLine().trimmed();
            if (l.isEmpty() || l.startsWith('#')) continue;
            const QStringList p = l.split(' ', Qt::SkipEmptyParts);
            const QStringList act = p.mid(1);
            QTimer::singleShot(p[0].toInt(), &w, [&w, act] {
                std::printf("script: %s\n", qPrintable(act.join(' ')));
                std::fflush(stdout);
                if (act.value(0) == "quit") QApplication::quit();
                else if (act.value(0) == "shot") w.grab().save(act.value(1));
                else w.action(act);
            });
        }
    }
    if (!shot.isEmpty()) QTimer::singleShot(wait_ms, &w, [&w, shot] { w.grab().save(shot); QApplication::quit(); });
    return app.exec();
}
