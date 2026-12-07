#include <QApplication>
#include <QCommandLineParser>
#include <QTimer>
#include <cstdio>

#include "dashboard.h"
#include "df_panel.h"
#include "protocol.hpp"

int main(int argc, char** argv) {
    QApplication app(argc, argv);
    QCommandLineParser cl;
    cl.setApplicationDescription("MON dashboard: 4 lane cards fed by the scheduler (JSON lines on one TCP port)");
    cl.addHelpOption();
    cl.addOption({"host", "scheduler host (default 127.0.0.1)", "H", "127.0.0.1"});
    cl.addOption({"port", QString("scheduler feed port (default %1)").arg(mon::FEED_PORT), "P", QString::number(mon::FEED_PORT)});
    cl.addOption({"df-sub-port", "DF results port (default 5803)", "P", "5803"});
    cl.addOption({"df-module-port", "DF request port for the operator (default 5801)", "P", "5801"});
    cl.addOption({"df-request", "send an operator DF request for this CF (MHz) at start, as the Request DF button does", "MHz"});
    cl.addOption({"df-velocity", "target velocity (m/s) for --df-request (default: unknown)", "M_S", ""});
    cl.addOption({"screenshot", "grab the window to FILE.png after --wait ms and quit", "FILE"});
    cl.addOption({"wait", "ms to wait before the screenshot (default 2000)", "MS", "2000"});
    cl.process(app);

    bool ok = false;
    const int port = cl.value("port").toInt(&ok);
    if (!ok || port < 1 || port > 65535) { std::fprintf(stderr, "bad --port\n"); return 2; }
    const int dsub = cl.value("df-sub-port").toInt(&ok);
    if (!ok || dsub < 1 || dsub > 65535) { std::fprintf(stderr, "bad --df-sub-port\n"); return 2; }
    const int dmod = cl.value("df-module-port").toInt(&ok);
    if (!ok || dmod < 1 || dmod > 65535) { std::fprintf(stderr, "bad --df-module-port\n"); return 2; }
    Dashboard w(cl.value("host"), quint16(port), quint16(dsub), quint16(dmod));
    w.show();
    if (cl.isSet("df-request")) {
        const double mhz = cl.value("df-request").toDouble(&ok);
        if (!ok) { std::fprintf(stderr, "bad --df-request\n"); return 2; }
        const QString vel = cl.value("df-velocity");
        QTimer::singleShot(500, &app, [&w, mhz, vel] { w.dfPanel()->startRequest(mhz, vel); });
    }
    int rc = 0;
    if (cl.isSet("screenshot")) {
        const QString file = cl.value("screenshot");
        QTimer::singleShot(cl.value("wait").toInt(), &app, [&] {
            if (!w.grab().save(file)) { std::fprintf(stderr, "cannot write %s\n", qPrintable(file)); rc = 1; }
            app.quit();
        });
    }
    const int r = app.exec();
    return rc ? rc : r;
}
