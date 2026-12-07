#include "feed_server.hpp"

#include <poll.h>
#include <sys/socket.h>

#include "net.hpp"

namespace mon {

struct FeedServer::Client {
    int fd = -1;
    std::mutex m;
    std::condition_variable cv;
    std::deque<std::string> q;            // lines waiting to be written (bounded: oldest dropped)
    std::atomic<bool> dead{false};
    std::thread tx, rx;
};

static const size_t MAX_QUEUE = 512;

FeedServer::FeedServer(int port, HelloFn hello, ControlFn control)
    : port_(port), hello_(std::move(hello)), control_(std::move(control)) {}
FeedServer::~FeedServer() { stop(); }

bool FeedServer::start() {
    lfd_ = tcp_listen_local(port_);
    if (lfd_ < 0) return false;
    run_ = true;
    acc_ = std::thread(&FeedServer::accept_loop, this);
    return true;
}

void FeedServer::stop() {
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

void FeedServer::accept_loop() {
    while (run_) {
        pollfd p{lfd_, POLLIN, 0};
        if (::poll(&p, 1, 200) <= 0) {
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
        std::unique_ptr<Client> c(new Client);
        c->fd = fd;
        if (hello_)
            for (const std::string& l : hello_()) c->q.push_back(l + "\n");
        Client* cp = c.get();
        cp->tx = std::thread(&FeedServer::writer_loop, this, cp);
        cp->rx = std::thread(&FeedServer::reader_loop, this, cp);
        std::lock_guard<std::mutex> g(mu_);
        clients_.push_back(std::move(c));
    }
}

void FeedServer::writer_loop(Client* c) {
    while (!c->dead) {
        std::string line;
        {
            std::unique_lock<std::mutex> g(c->m);
            c->cv.wait(g, [&] { return !c->q.empty() || c->dead; });
            if (c->dead) break;
            line = std::move(c->q.front());
            c->q.pop_front();
        }
        if (!send_all(c->fd, line.data(), line.size())) break;
    }
    c->dead = true;
    ::shutdown(c->fd, SHUT_RDWR);
}

void FeedServer::reader_loop(Client* c) {
    std::string buf;
    char tmp[512];
    while (!c->dead) {
        ssize_t k = ::recv(c->fd, tmp, sizeof tmp, 0);
        if (k <= 0) break;
        buf.append(tmp, (size_t)k);
        size_t nl;
        while ((nl = buf.find('\n')) != std::string::npos) {
            std::string line = buf.substr(0, nl);
            buf.erase(0, nl + 1);
            while (!line.empty() && (line.back() == '\r' || line.back() == ' ')) line.pop_back();
            if (!line.empty() && control_) control_(line);
        }
        if (buf.size() > 4096) buf.clear();                // runaway line without newline
    }
    c->dead = true;
    c->cv.notify_all();
    ::shutdown(c->fd, SHUT_RDWR);
}

void FeedServer::broadcast(const std::string& json_line) {
    std::lock_guard<std::mutex> g(mu_);
    for (auto& c : clients_) {
        if (c->dead) continue;
        std::lock_guard<std::mutex> cg(c->m);
        if (c->q.size() >= MAX_QUEUE) c->q.pop_front();
        c->q.push_back(json_line + "\n");
        c->cv.notify_one();
    }
}

int FeedServer::clients() const {
    std::lock_guard<std::mutex> g(mu_);
    int n = 0;
    for (auto& c : clients_) if (!c->dead) n++;
    return n;
}

}  // namespace mon
