#include "module_server.hpp"

#include <poll.h>
#include <sys/socket.h>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <deque>

#include "net.hpp"

namespace mon {

struct ModuleServer::Client {
    int fd = -1;
    std::string name;
    std::mutex m;
    std::condition_variable cv;
    int credit = 0;                // 'R' bytes received and not yet used
    // 2026-12-16 (HemP: "no packet drops"): entries waiting for the sender thread, as many as the module gave credits for (was ONE slot
    // whatever the credits: an entry published while the previous one was still on the wire was dropped). A module that keeps one credit
    // outstanding gets exactly the old behaviour.
    struct Pending { double cf; IqPtr iq; int64_t t0_ns; uint32_t flags; };
    std::deque<Pending> q;
    static constexpr size_t MAX_Q = 64;
    bool timed = false;            // said hello with "MODT": gets TimedEntryHeader
    bool dropped = false;          // 2026-12-15: an entry was dropped for this client (no credit): its next entry carries ENTRY_RADIO_GAP
    std::atomic<bool> dead{false};
    std::atomic<uint64_t> sent{0}, drops{0}, stale{0};
    std::thread tx, rx;
};

ModuleServer::ModuleServer(int lane, int port, double rate) : ch_(lane), port_(port), rate_(rate) {}
ModuleServer::~ModuleServer() { stop(); }

bool ModuleServer::start() {
    lfd_ = tcp_listen_local(port_);
    if (lfd_ < 0) return false;
    run_ = true;
    acc_ = std::thread(&ModuleServer::accept_loop, this);
    return true;
}

void ModuleServer::stop() {
    if (!run_.exchange(false)) return;
    if (lfd_ >= 0) ::shutdown(lfd_, SHUT_RDWR);
    if (acc_.joinable()) acc_.join();
    close_fd(lfd_);
    lfd_ = -1;
    std::lock_guard<std::mutex> g(mu_);
    for (auto& c : clients_) {
        c->dead = true;
        ::shutdown(c->fd, SHUT_RDWR);
        c->cv.notify_all();
    }
    for (auto& c : clients_) {
        if (c->tx.joinable()) c->tx.join();
        if (c->rx.joinable()) c->rx.join();
        close_fd(c->fd);
    }
    clients_.clear();
}

void ModuleServer::accept_loop() {
    while (run_) {
        pollfd p{lfd_, POLLIN, 0};
        if (::poll(&p, 1, 200) <= 0) {
            // reap clients that went away
            std::lock_guard<std::mutex> g(mu_);
            for (auto it = clients_.begin(); it != clients_.end();) {
                if ((*it)->dead) {
                    (*it)->cv.notify_all();
                    if ((*it)->tx.joinable()) (*it)->tx.join();
                    if ((*it)->rx.joinable()) (*it)->rx.join();
                    close_fd((*it)->fd);
                    it = clients_.erase(it);
                } else ++it;
            }
            continue;
        }
        int fd = ::accept(lfd_, nullptr, nullptr);
        if (fd < 0) continue;
        ModuleHello mh;
        if (!recv_all(fd, &mh, sizeof mh) || (std::memcmp(mh.magic, "MODH", 4) != 0 && std::memcmp(mh.magic, "MODT", 4) != 0)) {
            close_fd(fd);
            continue;
        }
        // MAIN_APP_V61 review 2026-12-14 S4: the hello and the add happen under mu_, so set_rate() can never fall in between
        // (a module greeted with the old rate and not in the list would keep it). 20 bytes on a fresh socket: never blocks.
        std::lock_guard<std::mutex> g(mu_);
        StreamHello sh;
        sh.lane = (uint32_t)(ch_ + 1);
        sh.samp_rate = rate_;
        if (!send_all(fd, &sh, sizeof sh)) {
            close_fd(fd);
            continue;
        }
        std::unique_ptr<Client> c(new Client);
        c->fd = fd;
        c->name.assign(mh.name, strnlen(mh.name, sizeof mh.name));
        c->timed = std::memcmp(mh.magic, "MODT", 4) == 0;
        Client* cp = c.get();
        cp->tx = std::thread(&ModuleServer::sender_loop, this, cp);
        cp->rx = std::thread(&ModuleServer::reader_loop, this, cp);
        clients_.push_back(std::move(c));
    }
}

void ModuleServer::reader_loop(Client* c) {
    char b;
    while (!c->dead && recv_all(c->fd, &b, 1)) {
        if (b == RECV_READY) {
            std::lock_guard<std::mutex> g(c->m);
            if (c->credit < 1000) c->credit++;
        } else if (b == HOLD_REQUEST) {
            HoldRequest h;
            if (!recv_all(c->fd, &h, sizeof h)) break;
            {   // 2026-12-17 (stale data): entries still queued for this module at another CF belong to its previous look; it
                // asked for a new one, so drop them here (not sent, not a radio gap) and give their credits back. Entries at the
                // same CF stay (a hold renewal during a capture).
                std::lock_guard<std::mutex> g(c->m);
                size_t k = 0;
                for (auto it = c->q.begin(); it != c->q.end();) {
                    if (std::fabs(it->cf - h.cf_hz) > 1e3) { it = c->q.erase(it); ++k; } else ++it;
                }
                if (k) { c->credit = std::min(1000, c->credit + (int)k); c->stale += k; }
            }
            if (on_hold_) on_hold_(c->name, h.cf_hz, h.hold_ms);
        } else if (b == HOLD_RELEASE) {
            if (on_release_) on_release_(c->name);
        } else if (b == CYCLE_DONE) {                       // DF plan 2026-12-21: the module finished one pass over its bands
            if (on_cycle_) on_cycle_(c->name);
        }                                                   // any other byte is ignored
    }
    c->dead = true;
    c->cv.notify_all();
    ::shutdown(c->fd, SHUT_RDWR);
}

void ModuleServer::sender_loop(Client* c) {
    while (!c->dead) {
        double cf;
        IqPtr iq;
        int64_t t0 = 0;
        uint32_t fl = 0;
        {
            std::unique_lock<std::mutex> g(c->m);
            c->cv.wait(g, [&] { return !c->q.empty() || c->dead; });
            if (c->dead) break;
            Client::Pending& e = c->q.front();
            cf = e.cf;
            iq = std::move(e.iq);
            t0 = e.t0_ns;
            fl = e.flags;
            c->q.pop_front();
        }
        bool ok;
        if (c->timed) {                                    // ready to send: header, then the IQ
            TimedEntryHeader h;
            h.cf_hz = cf;
            h.n = (uint32_t)iq->size();
            h.t0_ns = t0;
            h.flags = fl;
            ok = send_all(c->fd, &h, sizeof h);
        } else {
            EntryHeader h;
            h.cf_hz = cf;
            h.n = (uint32_t)iq->size();
            ok = send_all(c->fd, &h, sizeof h);
        }
        if (!ok || !send_all(c->fd, iq->data(), iq->size() * sizeof(cf32))) break;
        c->sent++;
    }
    c->dead = true;
    ::shutdown(c->fd, SHUT_RDWR);
}

void ModuleServer::publish(double cf_hz, const IqPtr& iq, int64_t t0_ns, uint32_t flags) {
    if (!iq || iq->empty()) return;
    std::lock_guard<std::mutex> g(mu_);
    for (auto& c : clients_) {
        if (c->dead) continue;
        std::lock_guard<std::mutex> cg(c->m);
        if (c->credit > 0 && c->q.size() < Client::MAX_Q) {
            c->credit--;
            c->q.push_back({cf_hz, iq, t0_ns, flags | (c->dropped ? ENTRY_RADIO_GAP : 0u)});   // a dropped entry before: the stream jumped
            c->dropped = false;
            c->cv.notify_one();
        } else {
            c->drops++;
            c->dropped = true;
        }
    }
}

void ModuleServer::set_rate(double samp_rate) {
    rate_ = samp_rate;
    std::lock_guard<std::mutex> g(mu_);
    for (auto& c : clients_) {                       // the accept loop reaps them; the modules reconnect (new StreamHello)
        c->dead = true;
        ::shutdown(c->fd, SHUT_RDWR);
        c->cv.notify_all();
    }
}

std::vector<ModuleInfo> ModuleServer::clients() const {
    std::vector<ModuleInfo> v;
    std::lock_guard<std::mutex> g(mu_);
    for (auto& c : clients_) {
        if (c->dead) continue;
        ModuleInfo m;
        m.name = c->name;
        m.sent = c->sent;
        m.drops = c->drops;
        m.stale = c->stale;
        v.push_back(m);
    }
    return v;
}

}  // namespace mon
