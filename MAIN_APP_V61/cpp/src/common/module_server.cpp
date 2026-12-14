#include "module_server.hpp"

#include <poll.h>
#include <sys/socket.h>

#include <algorithm>
#include <cstring>

#include "net.hpp"

namespace mon {

struct ModuleServer::Client {
    int fd = -1;
    std::string name;
    std::mutex m;
    std::condition_variable cv;
    int credit = 0;                // 'R' bytes received and not yet used
    bool have = false;             // an entry is waiting for the sender thread
    double cf = 0;
    IqPtr iq;
    bool timed = false;            // said hello with "MODT": gets TimedEntryHeader
    int64_t t0_ns = 0;
    uint32_t flags = 0;
    std::atomic<bool> dead{false};
    std::atomic<uint64_t> sent{0}, drops{0};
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
            if (on_hold_) on_hold_(c->name, h.cf_hz, h.hold_ms);
        } else if (b == HOLD_RELEASE) {
            if (on_release_) on_release_(c->name);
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
            c->cv.wait(g, [&] { return c->have || c->dead; });
            if (c->dead) break;
            cf = c->cf;
            iq = std::move(c->iq);
            t0 = c->t0_ns;
            fl = c->flags;
            c->have = false;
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
        if (c->credit > 0 && !c->have) {
            c->credit--;
            c->have = true;
            c->cf = cf_hz;
            c->iq = iq;
            c->t0_ns = t0_ns;
            c->flags = flags;
            c->cv.notify_one();
        } else {
            c->drops++;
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
        v.push_back(m);
    }
    return v;
}

}  // namespace mon
