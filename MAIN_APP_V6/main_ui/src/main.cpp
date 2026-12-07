// main_ui [--config FILE] [--select NAME] [--screenshot FILE.png --after SEC]
//   One window with a side menu; every module's own UI (MON dashboard, drone, terrestrial, air-maritime, cellular/IMSI, GNSS, AoA)
//   is shown inside it unchanged. Entries and their start commands: config/main_ui.json. Start it with run.sh.
#include <QApplication>
#include <QDir>
#include <QListWidget>
#include <QMessageBox>
#include <QScreen>
#include <QTimer>

#include "main_window.hpp"

#include <atomic>
#include <csignal>

static std::atomic<bool> g_quit{false};
static void on_signal(int) { g_quit = true; }

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    QApplication::setApplicationName("main_ui");
    const QStringList a = app.arguments();
    QString cfg = QDir(QCoreApplication::applicationDirPath()).absoluteFilePath("../config/main_ui.json"), select, shot;
    double after = 5;
    for (int i = 1; i < a.size(); ++i) {
        if (a[i] == "--config" && i + 1 < a.size()) cfg = a[++i];
        else if (a[i] == "--select" && i + 1 < a.size()) select = a[++i];
        else if (a[i] == "--screenshot" && i + 1 < a.size()) shot = a[++i];
        else if (a[i] == "--after" && i + 1 < a.size()) after = a[++i].toDouble();
        else {
            fprintf(stderr, "usage: main_ui [--config FILE] [--select NAME] [--screenshot FILE.png --after SEC]\n");
            return 2;
        }
    }
    MainWindow w(cfg);
    if (!w.load_error().isEmpty()) {
        QMessageBox::critical(nullptr, "main_ui", w.load_error());
        return 1;
    }
    if (!select.isEmpty())
        if (auto* m = w.findChild<QListWidget*>())
            for (int i = 0; i < m->count(); ++i)
                if (m->item(i)->text().contains(select, Qt::CaseInsensitive)) m->setCurrentRow(i);
    const QRect r = app.primaryScreen()->availableGeometry();
    w.resize(r.width() * 9 / 10, r.height() * 9 / 10);
    w.show();
    // Ctrl-C / SIGTERM: close the window normally, so every embedded UI is handed back to the desktop first
    std::signal(SIGINT, on_signal);
    std::signal(SIGTERM, on_signal);
    QTimer quit_poll;
    QObject::connect(&quit_poll, &QTimer::timeout, [&] { if (g_quit) { w.close(); app.quit(); } });
    quit_poll.start(200);
    if (!shot.isEmpty())
        QTimer::singleShot(int(after * 1000), [&] {
            // grab the screen area of the window: the embedded programs draw their own windows, a widget grab would not see them
            app.primaryScreen()->grabWindow(0, w.x(), w.y(), w.frameGeometry().width(), w.frameGeometry().height()).save(shot);
            app.quit();
        });
    return app.exec();
}
