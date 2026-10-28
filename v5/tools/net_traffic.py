#!/usr/bin/env python3
"""net_traffic.py -- live traffic on the USRP Ethernet port (read-only: kernel counters only, never touches the USRP).

Every --every seconds it prints what the NIC actually received / sent and every place a packet can be lost on the PC:
  RX / TX     Gb/s and % of the link speed, packets/s, average packet size (L2 bytes as the kernel counts them:
              Ethernet header + IP + UDP + CHDR + payload; no preamble / FCS / gap)
  drops       nic  = rx_dropped + rx_missed_errors + rx_fifo_errors + rx_errors (/sys/class/net/<if>/statistics)
              dma  = InDroppedDma (ethtool -S, Aquantia atlantic driver; '-' if the driver has no such counter)
              udp  = RcvbufErrors from /proc/net/snmp: datagrams thrown away because a UDP socket buffer was full
                     (the UHD streamer did not read fast enough) -- system-wide, any UDP socket
With --rate and --chains it also prints the ceiling: what the cable carries when ALL 16 channels of every chain are
open (the gated v5 image sends only open channels; in silence the cable carries almost nothing).

Run (no conda needed):  python3 v5/tools/net_traffic.py --if enp3s0 --rate 40e6 --chains 2
Log to CSV as well:     ... --csv v5/runs/net_<stamp>.csv          Stop: Ctrl-C (prints a summary)
"""
import argparse, os, subprocess, sys, time

STATS = ("rx_bytes", "rx_packets", "tx_bytes", "tx_packets", "rx_dropped", "rx_missed_errors", "rx_fifo_errors", "rx_errors")

# v5 gated packet with every channel open (chan_pkt_gate.v:13: F = min(fcap 22, floor(349 / k)) frames, k = 16 open
# -> F = 21; 3 header words + 21 x 16 records, 4 B each = 339 words)
FRAMES_ALL_OPEN = min(22, 349 // 16)
WORDS_ALL_OPEN = 3 + FRAMES_ALL_OPEN * 16
L2_OVERHEAD = 14 + 20 + 8 + 8          # Ethernet header, IPv4, UDP, CHDR header (has_time 0)
WIRE_EXTRA = 4 + 8 + 12                # FCS, preamble + SFD, inter-frame gap: on the cable, not in the kernel counters


def read_sys(ifn):
    d = {}
    for k in STATS:
        try:
            with open("/sys/class/net/%s/statistics/%s" % (ifn, k)) as f:
                d[k] = int(f.read())
        except OSError:
            d[k] = 0
    return d


def read_udp():
    try:
        lines = [l.split() for l in open("/proc/net/snmp") if l.startswith("Udp:")]
        h, v = lines[0], lines[1]
        return int(v[h.index("RcvbufErrors")])
    except (OSError, ValueError, IndexError):
        return 0


def read_dma(ifn):
    try:
        out = subprocess.run(["ethtool", "-S", ifn], capture_output=True, text=True, timeout=1.0).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for l in out.splitlines():
        k, _, v = l.strip().partition(":")
        if k == "InDroppedDma":
            try:
                return int(v)
            except ValueError:
                return None
    return None


def link(ifn):
    try:
        sp = int(open("/sys/class/net/%s/speed" % ifn).read())
    except (OSError, ValueError):
        sp = -1
    try:
        mtu = int(open("/sys/class/net/%s/mtu" % ifn).read())
    except (OSError, ValueError):
        mtu = -1
    try:
        st = open("/sys/class/net/%s/operstate" % ifn).read().strip()
    except OSError:
        st = "?"
    return sp, mtu, st


def ceiling(rate, chains):
    """(packets/s, kernel-counted Gb/s, on-the-wire Gb/s) with all 16 channels of every chain open"""
    pkt_bytes = WORDS_ALL_OPEN * 4 + L2_OVERHEAD
    pps = chains * (2.0 * rate / 16.0) / FRAMES_ALL_OPEN  # output frames/s per chain = 2 x rate / 16 (2x oversampled PFB)
    return pps, pps * pkt_bytes * 8 / 1e9, pps * (pkt_bytes + WIRE_EXTRA) * 8 / 1e9, pkt_bytes


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--if", dest="ifn", default="enp3s0", help="interface (10G USRP port here: enp3s0)")
    ap.add_argument("--every", type=float, default=1.0, help="seconds per line")
    ap.add_argument("--secs", type=float, default=0, help="stop after this many seconds (0 = until Ctrl-C)")
    ap.add_argument("--rate", type=float, default=0, help="DDC rate per chain in S/s, for the all-open ceiling line")
    ap.add_argument("--chains", type=int, default=2, help="number of chains streaming, for the ceiling line")
    ap.add_argument("--csv", default="", help="also append every line to this CSV file")
    a = ap.parse_args()
    if not os.path.isdir("/sys/class/net/%s" % a.ifn):
        sys.exit("no interface %s (ip -br link)" % a.ifn)
    if a.every < 0.2:
        sys.exit("--every must be >= 0.2 s")

    sp, mtu, st = link(a.ifn)
    print("interface %s: %s, %s Mb/s, MTU %s" % (a.ifn, st, sp if sp > 0 else "?", mtu))
    if a.rate > 0:
        pps, gk, gw, pb = ceiling(a.rate, a.chains)
        print("ceiling, ALL 16 channels open on %d chain(s) at %.3f MS/s: %.0f pkt/s of %d B, %.2f Gb/s counted here "
              "= %.2f Gb/s on the cable (%.0f %% of %s)" % (a.chains, a.rate / 1e6, pps, pb, gk, gw,
              100.0 * gw * 1000 / sp if sp > 0 else 0, "%d Mb/s" % sp if sp > 0 else "the link"))
    print("silent channels are not sent (gated image): in silence the cable carries almost nothing.\n")
    hdr = "%8s | %8s %6s %9s %6s | %8s %8s | %5s %5s %6s" % ("time", "RX Gb/s", "% link", "RX pkt/s", "avg B",
                                                              "TX Mb/s", "TX pkt/s", "nic", "dma", "udpbuf")
    print(hdr); print("-" * len(hdr))
    csv = open(a.csv, "a") if a.csv else None
    if csv and csv.tell() == 0:
        csv.write("unix_s,rx_bits_s,rx_pkt_s,tx_bits_s,tx_pkt_s,nic_drop,dma_drop,udp_rcvbuf_err\n")

    s0, u0, d0, t0 = read_sys(a.ifn), read_udp(), read_dma(a.ifn), time.monotonic()
    first = dict(s0); u_first, d_first, t_first = u0, d0, t0
    peak = 0.0
    try:
        while a.secs <= 0 or time.monotonic() - t_first < a.secs:
            time.sleep(a.every)
            s1, u1, d1, t1 = read_sys(a.ifn), read_udp(), read_dma(a.ifn), time.monotonic()
            dt = t1 - t0
            rxb = (s1["rx_bytes"] - s0["rx_bytes"]) * 8 / dt
            rxp = (s1["rx_packets"] - s0["rx_packets"]) / dt
            txb = (s1["tx_bytes"] - s0["tx_bytes"]) * 8 / dt
            txp = (s1["tx_packets"] - s0["tx_packets"]) / dt
            nic = sum(s1[k] - s0[k] for k in ("rx_dropped", "rx_missed_errors", "rx_fifo_errors", "rx_errors"))
            dma = (d1 - d0) if (d1 is not None and d0 is not None) else None
            udp = u1 - u0
            avg = (s1["rx_bytes"] - s0["rx_bytes"]) / max(1, s1["rx_packets"] - s0["rx_packets"])
            peak = max(peak, rxb)
            print("%8.1f | %8.3f %5.1f%% %9.0f %6.0f | %8.2f %8.0f | %5d %5s %6d%s" % (
                t1 - t_first, rxb / 1e9, 100.0 * rxb / (sp * 1e6) if sp > 0 else 0, rxp, avg, txb / 1e6, txp, nic,
                "-" if dma is None else str(dma), udp, "   <-- LOSS" if (nic or udp or dma) else ""), flush=True)
            if csv:
                csv.write("%.3f,%.0f,%.0f,%.0f,%.0f,%d,%s,%d\n" % (time.time(), rxb, rxp, txb, txp, nic,
                                                                    "" if dma is None else dma, udp)); csv.flush()
            s0, u0, d0, t0 = s1, u1, d1, t1
    except KeyboardInterrupt:
        pass
    T = time.monotonic() - t_first
    s1, u1, d1 = read_sys(a.ifn), read_udp(), read_dma(a.ifn)
    rx = s1["rx_bytes"] - first["rx_bytes"]
    print("\nsummary over %.1f s: RX %.3f GB, mean %.3f Gb/s, peak %.3f Gb/s; drops nic %d, dma %s, udp rcvbuf %d" % (
        T, rx / 1e9, rx * 8 / max(T, 1e-9) / 1e9, peak / 1e9,
        sum(s1[k] - first[k] for k in ("rx_dropped", "rx_missed_errors", "rx_fifo_errors", "rx_errors")),
        "-" if (d1 is None or d_first is None) else d1 - d_first, u1 - u_first))


if __name__ == "__main__":
    main()
