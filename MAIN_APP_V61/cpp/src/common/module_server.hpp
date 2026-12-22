// One lane's module buffer: a local TCP server. The scheduler publish()es every finished look (IQ + CF); each
// connected module gets it only against a ready-to-receive credit ('R'); otherwise that look is dropped for that
// module and counted. See ../../PROTOCOL.md section 1.
#pragma once
#include <atomic>
#include <condition_variable>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "dsp.hpp"
#include "protocol.hpp"

namespace mon {

struct ModuleInfo {
    std::string name;
    uint64_t sent = 0;
    uint64_t drops = 0;
    uint64_t stale = 0;     // 2026-12-17: queued entries of an older look dropped when the module held a new CF (credits given back)
};

typedef std::shared_ptr<const std::vector<cf32>> IqPtr;

class ModuleServer {
public:
    ModuleServer(int lane /*0..3*/, int port, double samp_rate);
    ~ModuleServer();
    bool start();                                   // false: could not listen
    void stop();
    // never blocks; t0_ns / flags reach only the modules that asked for timed entries ("MODT")
    void publish(double cf_hz, const IqPtr& iq, int64_t t0_ns = 0, uint32_t flags = 0);
    typedef std::function<void(const std::string& module, double cf_hz, uint32_t hold_ms)> HoldFn;
    typedef std::function<void(const std::string& module)> ReleaseFn;
    void set_hold_handlers(HoldFn h, ReleaseFn r) { on_hold_ = std::move(h); on_release_ = std::move(r); }   // call before start()
    typedef std::function<void(const std::string& module)> CycleFn;
    void set_cycle_handler(CycleFn c) { on_cycle_ = std::move(c); }   // 'C' (CYCLE_DONE) from a module; call before start()
    std::vector<ModuleInfo> clients() const;
    int port() const { return port_; }
    // MAIN_APP_V61: a new IQ rate for this port. Every connected module is disconnected; each reconnects and gets a
    // StreamHello with the new rate (samp_rate stays fixed per CONNECTION, PROTOCOL.md section 1).
    void set_rate(double samp_rate);
    double rate() const { return rate_; }

private:
    struct Client;
    void accept_loop();
    void sender_loop(Client* c);
    void reader_loop(Client* c);

    HoldFn on_hold_;
    ReleaseFn on_release_;
    CycleFn on_cycle_;
    int ch_, port_;
    std::atomic<double> rate_;
    int lfd_ = -1;
    std::atomic<bool> run_{false};
    std::thread acc_;
    mutable std::mutex mu_;                          // guards clients_
    std::vector<std::unique_ptr<Client>> clients_;
};

}  // namespace mon
