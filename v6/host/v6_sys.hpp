// v6_sys.hpp -- system helpers of rx_channelize_v6 for the permanent receive-path fix (2026-11-24, PERMFIX_PROPOSAL.md
// rev 2 in v6/runs/cores_20261123): NIC RSS queue prediction (Toeplitz), thread / socket discovery in /proc/self,
// CPU topology / IRQ / RPS checks for pinning, the runtime link budget and the automatic-restart backoff.
// Linux only, no root. Pure functions first (unit-tested in test_v6_host.cpp), then /proc /sys / ioctl readers.
#pragma once
#include <arpa/inet.h>
#include <dirent.h>
#include <ifaddrs.h>
#include <linux/ethtool.h>
#include <linux/sockios.h>
#include <net/if.h>
#include <netinet/in.h>
#include <sched.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <unistd.h>
#include <cctype>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <set>
#include <iterator>
#include <sstream>
#include <string>
#include <algorithm>
#include <vector>

namespace v6sys {

// ---- pure functions -------------------------------------------------------------------------------------------
// Toeplitz hash (Microsoft RSS): for every set input bit (MSB first) XOR the 32-bit key window starting at that bit.
inline uint32_t toeplitz(const std::vector<uint8_t>& key, const std::vector<uint8_t>& data) {
    uint32_t h = 0;
    for (size_t i = 0; i < data.size(); ++i)
        for (int b = 0; b < 8; ++b) {
            if (!(data[i] & (0x80 >> b))) continue;
            const size_t bit = i * 8 + size_t(b);                    // window = key bits [bit, bit + 32)
            uint32_t w = 0;
            for (int j = 0; j < 32; ++j) {
                const size_t kb = bit + size_t(j);
                const int v = kb / 8 < key.size() ? (key[kb / 8] >> (7 - kb % 8)) & 1 : 0;
                w = (w << 1) | uint32_t(v);
            }
            h ^= w;
        }
    return h;
}
// RSS queue of an IPv4 UDP flow: hash over src ip, dst ip, src port, dst port (network order), table[hash % size]
inline int rss_queue(const std::vector<uint8_t>& key, const std::vector<uint32_t>& table,
                     uint32_t src_ip, uint32_t dst_ip, uint16_t sport, uint16_t dport) {   // host byte order inputs
    if (key.empty() || table.empty()) return -1;
    std::vector<uint8_t> d;
    for (uint32_t v : { src_ip, dst_ip }) for (int s = 24; s >= 0; s -= 8) d.push_back(uint8_t(v >> s));
    for (uint16_t v : { sport, dport }) { d.push_back(uint8_t(v >> 8)); d.push_back(uint8_t(v)); }
    return int(table[toeplitz(key, d) % table.size()]);
}
// "0-3,8,10-11" -> {0,1,2,3,8,10,11}; bad text -> empty
inline std::set<int> parse_cpu_list(const std::string& s) {
    std::set<int> r; std::stringstream ss(s); std::string t;
    while (std::getline(ss, t, ',')) {
        if (t.empty()) continue;
        char* e = nullptr; const long a = std::strtol(t.c_str(), &e, 10);
        if (e == t.c_str()) return {};
        long b = a; if (*e == '-') { char* e2 = nullptr; b = std::strtol(e + 1, &e2, 10); if (*e2 && *e2 != '\n') return {}; }
        else if (*e && *e != '\n') return {};
        for (long c = a; c <= b && c < 4096; ++c) r.insert(int(c));
    }
    return r;
}
// RPS mask text "00000000,000001ff" -> CPU set
inline std::set<int> parse_cpu_mask(const std::string& s) {
    std::set<int> r; std::string h; for (char c : s) if (std::isxdigit(static_cast<unsigned char>(c))) h += c;
    for (size_t i = 0; i < h.size(); ++i) {
        const int nib = std::isdigit(static_cast<unsigned char>(h[h.size() - 1 - i])) ? h[h.size() - 1 - i] - '0' : std::tolower(h[h.size() - 1 - i]) - 'a' + 10;
        for (int b = 0; b < 4; ++b) if (nib & (1 << b)) r.insert(int(i * 4 + size_t(b)));
    }
    return r;
}
// automatic-restart backoff: the first 3 restarts inside the 10 s window run at once, then 0.25 s, 0.5 s, 1 s ...
// capped at max_s (never the old 55 s hold). n_recent = restarts already made in the last 10 s.
inline double restart_wait_s(int n_recent, double max_s) {
    if (n_recent < 3) return 0.0;
    double w = 0.25; for (int i = 3; i < n_recent && w < max_s; ++i) w *= 2.0;
    return w < max_s ? w : max_s;
}

// runtime link budget of a `bw` change (PERMFIX H2, review S5): per-lane worst-case wire loads now (cur) and after the
// change (nw), lanes alternate links in creation order (k % nlinks). A change that does not raise the fuller link's
// load is always allowed (an oversubscribed start can still come down); a rise must stay within
// min(link, max(cap_Bps = --link-pct share, accepted_Bps = what the start accepted)), i.e. never above line rate.
inline bool runtime_bw_ok(const std::vector<double>& cur, const std::vector<double>& nw, int nlinks, double link_Bps,
                          double cap_Bps, double accepted_Bps, double& need, double& lim, const std::vector<int>* links = nullptr) {
    // every link on its own (review 2026-11-26): a link may rise only while it stays within the limit; a link already
    // above the limit may stay or fall. (The old rule compared only the fuller link, so lowering that one let the
    // other link jump above the line after an oversubscribed start.) links = each lane's MEASURED link (0 / 1), else
    // lane k on link k % 2; need = the refused link's load, else the fuller new link.
    const size_t nl = nlinks < 2 ? 1 : 2; double c[2] = { 0, 0 }, n[2] = { 0, 0 };
    auto lk = [&](size_t k) { const int v = links && k < links->size() ? (*links)[k] : -1; return (v == 0 || v == 1) && size_t(v) < nl ? size_t(v) : k % nl; };
    for (size_t k = 0; k < cur.size(); ++k) c[lk(k)] += cur[k];
    for (size_t k = 0; k < nw.size(); ++k) n[lk(k)] += nw[k];
    lim = std::min(link_Bps, std::max(cap_Bps, accepted_Bps));
    need = n[0] > n[1] ? n[0] : n[1];
    for (size_t k = 0; k < nl; ++k) if (n[k] > lim && n[k] > c[k] + 1.0) { need = n[k]; return false; }
    return true;
}

// one /proc/interrupts line "  96:  0 ... IR-PCI-MSIX-0000:b4:00.0    0-edge      enp180s0" -> irq 96, MSI-X vector 0 of
// that PCI function (dual 10 GbE 2026-11-25: an atlantic RX queue q is MSI-X vector q, the last vector is the service one)
inline bool parse_msix_line(const std::string& l, const std::string& pci, int& irq, int& vec) {
    const std::string tag = "MSIX-" + pci;
    const size_t at = l.find(tag); if (pci.empty() || at == std::string::npos) return false;
    const size_t e = at + tag.size(); if (e < l.size() && !std::isspace(static_cast<unsigned char>(l[e]))) return false;   // 0000:b4:00.0 != 0000:b4:00.01
    std::istringstream a(l); std::string t; a >> t;
    if (t.size() < 2 || t.back() != ':' || t.find_first_not_of("0123456789") != t.size() - 1) return false;
    std::istringstream b(l.substr(e)); std::string v; b >> v;
    const size_t d = v.find("-edge"); if (d == std::string::npos || d == 0 || v.find_first_not_of("0123456789") != d) return false;
    irq = std::atoi(t.c_str()); vec = std::atoi(v.c_str()); return true;
}
// UHD control channel out of step (2026-11-25, ANALYSIS.md I1): ctrl_iface throws "Block ctrl (...) packet parse error -
// ... Expected packet index: n Received index: n+1" and never recovers (ctrl_iface.cpp:142-195). A "no response packet"
// timeout pops nothing and is NOT out of step.
inline bool ctl_out_of_step(const std::string& w) {
    return w.find("packet parse error") != std::string::npos && w.find("Expected packet index") != std::string::npos;
}
// physical core of a CPU = the lowest CPU of its thread siblings (-1 if unknown); sibling_set given for unit tests
inline int core_of(const std::set<int>& sibling_set) { return sibling_set.empty() ? -1 : *sibling_set.begin(); }

// ---- /proc /sys readers ---------------------------------------------------------------------------------------
inline std::string read_text(const std::string& p) { std::ifstream f(p); std::stringstream b; b << f.rdbuf(); return b.str(); }
inline long read_long(const std::string& p, long dflt = -1) { const std::string s = read_text(p); if (s.empty()) return dflt; return std::strtol(s.c_str(), nullptr, 10); }
inline std::string trim(std::string s) { while (!s.empty() && (s.back() == '\n' || s.back() == ' ')) s.pop_back(); return s; }

// socket fds of this process: fd -> socket inode
inline std::map<int, unsigned long> socket_fds() {
    std::map<int, unsigned long> r; DIR* d = opendir("/proc/self/fd"); if (!d) return r;
    while (dirent* e = readdir(d)) {
        if (e->d_name[0] == '.') continue;
        char lnk[64] = { 0 }; const std::string p = std::string("/proc/self/fd/") + e->d_name;
        const ssize_t n = readlink(p.c_str(), lnk, sizeof lnk - 1); if (n <= 0) continue;
        unsigned long ino = 0; if (std::sscanf(lnk, "socket:[%lu]", &ino) == 1) r[std::atoi(e->d_name)] = ino;
    }
    closedir(d); return r;
}
// threads of this process: tid -> comm
inline std::map<int, std::string> tasks() {
    std::map<int, std::string> r; DIR* d = opendir("/proc/self/task"); if (!d) return r;
    while (dirent* e = readdir(d)) { if (e->d_name[0] == '.') continue; r[std::atoi(e->d_name)] = trim(read_text(std::string("/proc/self/task/") + e->d_name + "/comm")); }
    closedir(d); return r;
}
struct UdpEnds { bool ok = false; uint32_t lip = 0, rip = 0; uint16_t lport = 0, rport = 0; };   // host byte order
inline UdpEnds udp_ends(int fd) {
    UdpEnds u; sockaddr_in a{}, b{}; socklen_t la = sizeof a, lb = sizeof b; int type = 0; socklen_t lt = sizeof type;
    if (getsockopt(fd, SOL_SOCKET, SO_TYPE, &type, &lt) || type != SOCK_DGRAM) return u;
    if (getsockname(fd, reinterpret_cast<sockaddr*>(&a), &la) || getpeername(fd, reinterpret_cast<sockaddr*>(&b), &lb)) return u;
    if (a.sin_family != AF_INET || b.sin_family != AF_INET) return u;
    u.ok = true; u.lip = ntohl(a.sin_addr.s_addr); u.rip = ntohl(b.sin_addr.s_addr); u.lport = ntohs(a.sin_port); u.rport = ntohs(b.sin_port);
    return u;
}
// interface that owns a local IPv4 address ("" if none)
inline std::string iface_of_ip(uint32_t ip) {
    ifaddrs* ia = nullptr; if (getifaddrs(&ia)) return ""; std::string r;
    for (ifaddrs* p = ia; p; p = p->ifa_next)
        if (p->ifa_addr && p->ifa_addr->sa_family == AF_INET && ntohl(reinterpret_cast<sockaddr_in*>(p->ifa_addr)->sin_addr.s_addr) == ip) { r = p->ifa_name; break; }
    freeifaddrs(ia); return r;
}
// interface whose IPv4 subnet contains a remote address ("" if none)
inline std::string iface_for_peer(uint32_t ip) {
    ifaddrs* ia = nullptr; if (getifaddrs(&ia)) return ""; std::string r;
    for (ifaddrs* p = ia; p; p = p->ifa_next) {
        if (!p->ifa_addr || !p->ifa_netmask || p->ifa_addr->sa_family != AF_INET) continue;
        const uint32_t a = ntohl(reinterpret_cast<sockaddr_in*>(p->ifa_addr)->sin_addr.s_addr), m = ntohl(reinterpret_cast<sockaddr_in*>(p->ifa_netmask)->sin_addr.s_addr);
        if (m && (a & m) == (ip & m)) { r = p->ifa_name; break; }
    }
    freeifaddrs(ia); return r;
}
inline int ethtool_ioctl(const std::string& ifn, void* cmd) {
    const int s = socket(AF_INET, SOCK_DGRAM, 0); if (s < 0) return -1;
    ifreq ifr{}; std::strncpy(ifr.ifr_name, ifn.c_str(), IFNAMSIZ - 1); ifr.ifr_data = static_cast<char*>(cmd);
    const int rc = ioctl(s, SIOCETHTOOL, &ifr); close(s); return rc;
}
// RSS hash key + indirection table of an interface (ETHTOOL_GRSSH, no root); false if unavailable
inline bool read_rss(const std::string& ifn, std::vector<uint8_t>& key, std::vector<uint32_t>& table) {
    ethtool_rxfh h{}; h.cmd = ETHTOOL_GRSSH;
    if (ethtool_ioctl(ifn, &h) || !h.indir_size || !h.key_size) return false;
    std::vector<uint8_t> buf(sizeof(ethtool_rxfh) + h.indir_size * 4 + h.key_size);
    ethtool_rxfh* q = reinterpret_cast<ethtool_rxfh*>(buf.data()); *q = h; q->cmd = ETHTOOL_GRSSH;
    if (ethtool_ioctl(ifn, q)) return false;
    table.assign(q->rss_config, q->rss_config + q->indir_size);
    const uint8_t* k = reinterpret_cast<const uint8_t*>(q->rss_config + q->indir_size); key.assign(k, k + q->key_size);
    return true;
}
inline long rx_ring(const std::string& ifn) { ethtool_ringparam r{}; r.cmd = ETHTOOL_GRINGPARAM; return ethtool_ioctl(ifn, &r) ? -1 : long(r.rx_pending); }
// CPUs that serve this interface's interrupts (effective affinity of every /proc/interrupts line naming it)
inline std::set<int> irq_cpus(const std::string& ifn, int& n_irq) {
    std::set<int> r; n_irq = 0; std::ifstream f("/proc/interrupts"); std::string l;
    while (std::getline(f, l)) {
        if (ifn.empty()) continue;
        bool hit = false;                                                     // the name as a whole word (enp1s0 != enp1s0f1)
        for (size_t at = l.find(ifn); at != std::string::npos && !hit; at = l.find(ifn, at + 1)) {
            const size_t e = at + ifn.size();
            hit = (at == 0 || !std::isalnum(static_cast<unsigned char>(l[at - 1]))) && (e >= l.size() || !std::isalnum(static_cast<unsigned char>(l[e])));
        }
        if (!hit) continue;
        std::istringstream is(l); std::string tok; is >> tok;                 // "95:" -> IRQ 95 (skip "NMI:" etc.)
        if (tok.size() < 2 || tok.back() != ':' || tok.find_first_not_of("0123456789") != tok.size() - 1) continue;
        const int irq = std::atoi(tok.c_str());
        ++n_irq; for (int c : parse_cpu_list(trim(read_text("/proc/irq/" + std::to_string(irq) + "/effective_affinity_list")))) r.insert(c);
    }
    return r;
}
// union of every RX queue's RPS mask of an interface
inline std::set<int> rps_cpus(const std::string& ifn, int& n_queues) {
    std::set<int> r; n_queues = 0; const std::string base = "/sys/class/net/" + ifn + "/queues";
    DIR* d = opendir(base.c_str()); if (!d) return r;
    while (dirent* e = readdir(d)) { if (std::strncmp(e->d_name, "rx-", 3)) continue; ++n_queues; for (int c : parse_cpu_mask(read_text(base + "/" + e->d_name + "/rps_cpus"))) r.insert(c); }
    closedir(d); return r;
}
inline std::set<int> siblings(int cpu) { return parse_cpu_list(trim(read_text("/sys/devices/system/cpu/cpu" + std::to_string(cpu) + "/topology/thread_siblings_list"))); }
// PCI function of an interface ("0000:65:00.0"), "" if not a PCI device
inline std::string pci_of(const std::string& ifn) {
    char b[512] = { 0 }; const std::string p = "/sys/class/net/" + ifn + "/device";
    const ssize_t n = readlink(p.c_str(), b, sizeof b - 1); if (n <= 0) return "";
    const char* s = std::strrchr(b, '/'); return s ? s + 1 : b;
}
// the CPU that takes RX queue q's interrupt (MSI-X vector q of the interface's PCI function, effective affinity);
// -1 if not found or not exactly one CPU. irq_out = the IRQ number (-1 if not found)
inline int queue_irq_cpu(const std::string& ifn, int q, int& irq_out) {
    irq_out = -1; const std::string pci = pci_of(ifn); if (pci.empty() || q < 0) return -1;
    std::ifstream f("/proc/interrupts"); std::string l; int irq = 0, vec = 0;
    while (std::getline(f, l)) if (parse_msix_line(l, pci, irq, vec) && vec == q) { irq_out = irq; break; }
    if (irq_out < 0) return -1;
    const std::set<int> c = parse_cpu_list(trim(read_text("/proc/irq/" + std::to_string(irq_out) + "/effective_affinity_list")));
    return c.size() == 1 ? *c.begin() : -1;
}
inline bool set_affinity(int tid, const std::set<int>& cpus) {
    cpu_set_t s; CPU_ZERO(&s); for (int c : cpus) CPU_SET(c, &s); return sched_setaffinity(tid, sizeof s, &s) == 0;
}
// 2026-11-26: the host's CPUs = the CPUs it may use minus every CPU that does network work for its links (interrupts,
// RPS) AND the hyperthread twins of those (a twin shares the core: the softirq slows a thread on the other half).
// Dual 10 GbE 4 x 72 MS/s: unrestricted host threads on CPUs 1-8 / 17-24 -> 6 lane deaths + ~1 M drops in 25 s;
// restricted to 9-15 / 25-31 (taskset) -> 0 of everything for 16 min at 98 % per link.
inline std::set<int> host_cpus(const std::set<int>& allowed, const std::set<int>& net, const std::map<int, std::set<int>>& sib) {
    std::set<int> avoid = net;
    for (int c : net) { auto it = sib.find(c); if (it != sib.end()) avoid.insert(it->second.begin(), it->second.end()); }
    std::set<int> r; for (int c : allowed) if (!avoid.count(c)) r.insert(c);
    return r;
}
inline std::string cpu_list_str(const std::set<int>& s) {      // {9,10,11,25,26} -> "9-11,25-26"
    std::string r; auto it = s.begin();
    while (it != s.end()) { const int a = *it; int b = a; auto n = std::next(it); while (n != s.end() && *n == b + 1) { b = *n; ++n; }
        r += (r.empty() ? "" : ",") + std::to_string(a) + (b > a ? "-" + std::to_string(b) : ""); it = n; }
    return r.empty() ? "-" : r;
}
inline std::string ip_str(uint32_t ip) { char b[20]; std::snprintf(b, sizeof b, "%u.%u.%u.%u", ip >> 24, (ip >> 16) & 255, (ip >> 8) & 255, ip & 255); return b; }

}  // namespace v6sys
