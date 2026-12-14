// Dashboard feed: a local TCP server broadcasting JSON lines to every connected dashboard and receiving its control
// lines (GAIN / PIN / UNPIN). See ../../PROTOCOL.md section 2. broadcast() never blocks the scan.
#pragma once
#include <atomic>
#include <condition_variable>
#include <deque>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace mon {

class FeedServer {
public:
    typedef std::function<std::vector<std::string>()> HelloFn;       // lines sent first to a new client
    typedef std::function<void(const std::string&)> ControlFn;       // one control line (no newline)
    FeedServer(int port, HelloFn hello, ControlFn control);
    ~FeedServer();
    bool start();
    void stop();
    void broadcast(const std::string& json_line);                    // line without trailing newline
    int clients() const;

private:
    struct Client;
    void accept_loop();
    void writer_loop(Client* c);
    void reader_loop(Client* c);

    int port_;
    HelloFn hello_;
    ControlFn control_;
    int lfd_ = -1;
    std::atomic<bool> run_{false};
    std::thread acc_;
    mutable std::mutex mu_;
    std::vector<std::unique_ptr<Client>> clients_;
};

}  // namespace mon
