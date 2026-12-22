// agc_text.h - how the MON dashboard shows an AGC decision (2026-12-22, user: "we are not going through the USRP (FPGA) yet,
// so the UI must show which word is being sent").
//
// Input: the decision object the core puts in a look line ("agc") and in the status line's df_agc lanes (PROTOCOL.md):
//   action, gain (2945 setting), lna (4 bits LNA1..LNA4, 1 = on), lnas_on, dca_db, dca_code, dca_word (6 bits, 0.5 dB steps),
//   seq, p_dbm, dbfs, clipped, lane_used, pkt [3 x "41 D7 82 4B 0D 0F": LNA, DCA, GAIN as the AGC sent them],
//   rffe_set (the radio took the LNA / DCA words), rffe_none (the radio has no RFFE control: the words were NOT written).
// Everything shown comes from the message; a missing value is an em dash.
//
// 2026-12-22, user: "I need to see the exact packet word, don't decode it; the same way we will send it to the FPGA": the view
// shows the three 6-byte packets LNA, DCA, GAIN byte for byte (hex, in sending order) as the AGC sent them, and whether they
// were written; nothing decoded. The decoded meaning is only in the tooltip (hover), for checking.
// Layout rule (the cards must keep their spectrum and table): lines that never wrap (exact height; a narrow card cuts the end).
#pragma once

#include <QJsonArray>
#include <QJsonObject>
#include <QLabel>
#include <QString>
#include <QStringList>

#include <cmath>

namespace agcview {

inline QString dash() { return QStringLiteral("—"); }

inline QString num(const QJsonObject& o, const char* k, int prec, const QString& unit = QString()) {
    const QJsonValue v = o.value(QLatin1String(k));
    return v.isDouble() && std::isfinite(v.toDouble()) ? QString::number(v.toDouble(), 'f', prec) + unit : dash();
}

inline QString str(const QJsonObject& o, const char* k) {
    const QString s = o.value(QLatin1String(k)).toString();
    return s.isEmpty() ? dash() : s.toHtmlEscaped();
}

// "0110" -> "LNA2 LNA3" (bit 3 = LNA1 ... bit 0 = LNA4)
inline QString lnaNames(const QString& w) {
    QStringList on;
    for (int i = 0; i < w.size() && i < 4; ++i)
        if (w[i] == QLatin1Char('1')) on << QString("LNA%1").arg(i + 1);
    return on.isEmpty() ? QStringLiteral("all bypassed") : on.join(' ');
}

// where the packets went: written to the radio, NOT written (no FPGA register path yet), or not yet
inline QString writtenHtml(const QJsonObject& d) {
    if (d.value("show_only").toBool(false))   // AGC SHOW (2026-12-22): the AGC's answer to this look's IQ, nothing applied
        return "<b style='color:#1b4b82'>CALCULATED</b><span style='color:#1b4b82'> from the look's IQ, NOT applied "
               "(AGC SHOW: plan gain kept, nothing to UHD / FPGA)</span>";
    if (d.value("rffe_set").toBool(false)) return "<span style='color:#007700'>written to the radio</span>";
    if (d.value("rffe_none").toBool(false))
        return "<b style='color:#b00000'>NOT written</b><span style='color:#b00000'> (no FPGA register path yet: shown here only)</span>";
    return "<span style='color:#b06000'>not written yet</span>";
}
inline QString writtenText(const QJsonObject& d) {
    if (d.value("show_only").toBool(false)) return "CALCULATED from the look's IQ, NOT applied (AGC SHOW: plan gain kept, nothing to UHD / FPGA)";
    if (d.value("rffe_set").toBool(false)) return "written to the radio";
    if (d.value("rffe_none").toBool(false)) return "NOT written to the FPGA (no register path yet: shown here only)";
    return "not written yet";
}

// the three packets as sent: "LNA 41 D7 82 4B 0D 0F | DCA ... | GAIN ..." (the names only say which packet)
inline QString packetsText(const QJsonObject& d) {
    const QJsonArray p = d.value("pkt").toArray();
    const char* names[] = {"LNA", "DCA", "GAIN"};
    QStringList parts;
    for (int i = 0; i < 3; ++i) parts << QString("%1 %2").arg(names[i], i < p.size() && !p[i].toString().isEmpty() ? p[i].toString() : dash());
    return parts.join(" | ");
}
// small = the lane cards' half-width line (every byte must fit; the DF panel uses the full size)
inline QString packetsHtml(const QJsonObject& d, bool small = false) {
    return QString("<span style='font-family:monospace%1'>").arg(small ? "; font-size:small" : "") +
           packetsText(d).toHtmlEscaped().replace(' ', "&nbsp;") + "</span>";
}

inline QString packetsLayout() {
    return "Packets = the AGC's three 6-byte packets as the core received them (what goes to the FPGA register once that path exists):\n"
           "  byte 0 = type << 6 | seq (type 1 LNA, 2 DCA, 3 GAIN; seq 0..63, the same in the three)\n"
           "  bytes 1-4 = LO / 2 in Hz, little-endian\n"
           "  byte 5 = LNA bits (LNA1..LNA4, 1 = on) / DCA code (0.5 dB steps) / 2945 gain x 2";
}

// the long form for the tooltip
inline QString detailsText(const QJsonObject& d) {
    QString s = QString("AGC decision: %1\nLNA word %2 = %3\nDCA word %4 = code %5 = %6 attenuation\n2945 gain setting %7\n"
                        "input power P %8, ADC %9 dBFS%10\nseq %11")
                    .arg(d.value("action").toString(dash()), d.value("lna").toString(dash()), lnaNames(d.value("lna").toString()),
                         d.value("dca_word").toString(dash()), num(d, "dca_code", 0), num(d, "dca_db", 1, " dB"), num(d, "gain", 1, " dB"),
                         num(d, "p_dbm", 1, " dBm"), num(d, "dbfs", 1))
                    .arg(d.value("clipped").toBool(false) ? " (CLIPPED: the real level is higher)" : "", num(d, "seq", 0));
    if (d.value("lane_used").isDouble()) s += QString("\nset by lane %1's level").arg(d.value("lane_used").toInt());
    const QJsonArray p = d.value("pkt").toArray();
    const char* names[] = {"LNA ", "DCA ", "GAIN"};
    for (int i = 0; i < 3; ++i) s += QString("\n  %1 %2").arg(names[i], i < p.size() ? p[i].toString(dash()) : dash());
    return s + "\nLNA/DCA: " + writtenText(d) + "\n\n" + packetsLayout();
}

// a label for these lines: never wraps (exact height: the card's layout keeps its minimum) and never widens the card (a
// narrow card cuts the end of a line; the tooltip has everything)
inline void setupLabel(QLabel* l) {
    l->setTextFormat(Qt::RichText);
    l->setWordWrap(false);
    l->setTextInteractionFlags(Qt::TextSelectableByMouse);
    l->setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Fixed);
    l->setMinimumWidth(1);
}

// a compact key of the words, for the change log
inline QString wordsKey(const QJsonObject& d) {
    return d.value("lna").toString() + '/' + d.value("dca_word").toString() + '/' + num(d, "gain", 1);
}

}  // namespace agcview
