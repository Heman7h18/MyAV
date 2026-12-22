// Wire protocol of the C++ monitoring system (see ../../PROTOCOL.md). Header only; shared by the scheduler,
// the reference module client and tests. The Qt dashboard uses only the port numbers and the JSON feed.
#pragma once
#include <cstdint>
#include <cstring>

namespace mon {

constexpr int NLANES = 4;                // v6 FPGA lanes 0..3 (one 1:4 channelizer each; docs/NAMING.md)
constexpr int MODULE_BASE_PORT = 5301;   // lane IQ buffers on 127.0.0.1: lane 0 5301, lane 1 5302, lane 2 5304, lane 3 5303
// The ports stay where they were before the lane naming (2026-12-03: old CH1..CH4 = 5301..5304, CH3 = lane 3, CH4 = lane 2),
// so no module moves: port = MODULE_BASE_PORT + lane_port_offset(lane), never + lane.
constexpr int LANE_PORT_OFFSET[NLANES] = {0, 1, 3, 2};
inline int lane_port_offset(int lane) { return LANE_PORT_OFFSET[lane]; }
constexpr int FEED_PORT = 5310;          // dashboard feed (JSON lines) + control (text lines) (127.0.0.1)
constexpr uint32_t PROTO_VERSION = 2;  // 2 (2026-12-03): StreamHello and the feed carry the FPGA lane 0..3 (1: channel 1..4)

// ---- module buffer, one TCP connection per module per lane ----
//  module    -> scheduler : ModuleHello            (once, on connect)
//  scheduler -> module    : StreamHello            (once)
//  module    -> scheduler : 'R' (RECV_READY)       one byte each time it can take ONE entry
//  scheduler -> module    : EntryHeader + n * cf32 (SEND_READY + IQ), only against a received 'R'
// With no 'R' outstanding the scheduler drops that look for that module and counts it (it never waits).
constexpr char RECV_READY = 'R';
// Module -> core requests on the same connection (the `SRC, CF` line of the block diagram): a module that sees a call on a band asks the core
// to HOLD that band, so the decoders get a continuous stream. 'H' + HoldRequest: hold the band of this lane whose CF is nearest to cf_hz
// (within 50 kHz) for hold_ms (<= 60000; repeat the request to renew it); 'U': release. The dashboard's lock (PIN) has priority; a request for a
// CF that is not a band of the lane is refused and counted. The core answers nothing: the held band shows in its status and in the looks.
constexpr char HOLD_REQUEST = 'H';
constexpr char HOLD_RELEASE = 'U';
// Cycle done (DF plan 2026-12-21, one byte, no payload): the module has finished one pass over all of its bands (the drone module: one
// "drone cycle"). The core counts them per lane and shows the count in its status ("module_cycles"); df_gate checks its DF queue after
// every 5 drone cycles. A core older than this ignores the byte (any unknown byte is ignored), so a module may always send it.
constexpr char CYCLE_DONE = 'C';
// Timed entries (2026-12-01, opt-in): a module that says hello with "MODT" instead of "MODH" gets TimedEntryHeader ("MONT") instead of
// EntryHeader ("MONB"), everything else the same. Modules saying "MODH" see no change. Every entry is contiguous: the core ends an entry
// at a radio overflow, so sample i of an entry is at t0_ns + i / samp_rate (radio time, ns). The time is the first packet's stamp after
// the timed stream start + samples / rate (the X310's later packet stamps step at 2x); after an overflow entries claim no time until
// the streams start again.
constexpr uint32_t ENTRY_TIME_VALID = 1;    // t0_ns is the radio's own time of the first sample (UHD time_spec)
constexpr uint32_t ENTRY_RADIO_GAP = 2;     // the radio lost samples (overflow / time jump) since this lane's previous entry

#pragma pack(push, 1)
struct ModuleHello {                // 32 bytes
    char magic[4];                  // "MODH"
    char name[28];                  // module name, NUL padded
    ModuleHello() { std::memset(this, 0, sizeof *this); std::memcpy(magic, "MODH", 4); }
};
struct StreamHello {                // 20 bytes
    char magic[4];                  // "MONS"
    uint32_t version;               // PROTO_VERSION
    uint32_t lane;                  // FPGA lane 0..3 (version 1: "ch" 1..4)
    double samp_rate;               // IQ rate of every entry on this port (fixed for the session)
    StreamHello() : version(PROTO_VERSION), lane(0), samp_rate(0) { std::memcpy(magic, "MONS", 4); }
};
struct EntryHeader {                // 16 bytes: IQ + CF only (user spec); n is needed to frame the TCP stream
    char magic[4];                  // "MONB"
    double cf_hz;                   // centre frequency of this look
    uint32_t n;                     // number of complex samples that follow (8 bytes each: float I, float Q)
    EntryHeader() : cf_hz(0), n(0) { std::memcpy(magic, "MONB", 4); }
};
struct TimedEntryHeader {           // 28 bytes ("MODT" modules only)
    char magic[4];                  // "MONT"
    double cf_hz;
    uint32_t n;
    int64_t t0_ns;                  // radio time of sample 0 (valid only with ENTRY_TIME_VALID)
    uint32_t flags;                 // ENTRY_TIME_VALID | ENTRY_RADIO_GAP
    TimedEntryHeader() : cf_hz(0), n(0), t0_ns(0), flags(0) { std::memcpy(magic, "MONT", 4); }
};
struct HoldRequest {                // 12 bytes, after the 'H'
    double cf_hz;
    uint32_t hold_ms;
};
#pragma pack(pop)

static_assert(sizeof(HoldRequest) == 12, "HoldRequest size");
static_assert(sizeof(ModuleHello) == 32, "ModuleHello size");
static_assert(sizeof(StreamHello) == 20, "StreamHello size");
static_assert(sizeof(EntryHeader) == 16, "EntryHeader size");
static_assert(sizeof(TimedEntryHeader) == 28, "TimedEntryHeader size");

}  // namespace mon
