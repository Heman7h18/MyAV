// xpair.hpp -- the A-B pair stream of the v5 host: match chain A's and chain B's taps of the chosen channel
// by (restart number, gate frame within that restart). Pure C++14, tested offline (test_v5_host.cpp).
// Local only (HemP / Avgarde Systems), 2026-10-15.
// Why: the GUI subscribes to each chain's data stream separately, and each subscription starts at whatever
// message comes next, so two GUI streams are offset by an unknown number of frames. Only pairs built here are
// guaranteed to be the same frame: within one coherent restart, gate frame g of every chain was built from the same
// DDC samples (every radio started on tick T, every channelizer was reset before T).
// Review 2026-10-15 (B/S1): a chain whose frame numbering may have slipped inside a restart (UHD overflow, a
// reconstruction re-base) stops tagging (rid = -1) until the next coherent restart, so no misaligned pair is ever
// published. The key is (rid, g), not the published stream position, so the stream padding plays no part.
#pragma once
#include <complex>
#include <cstdint>
#include <deque>
#include <vector>

namespace v5 {

struct XS { long long rid; long long g; int ch; std::complex<float> v; };   // restart id, gate frame, channel, sample

inline bool xs_less(const XS& a, const XS& b) { return a.rid < b.rid || (a.rid == b.rid && a.g < b.g); }

// Appends [A.re, A.im, B.re, B.im] for every (rid, g) present in both queues with channel ch, at most max_pairs.
// Entries of another channel (just after an xch change) or of an older restart are dropped; keys without a partner
// are dropped and counted.
inline size_t pair_queues(std::deque<XS>& qa, std::deque<XS>& qb, int ch, std::vector<float>& out,
                          size_t max_pairs, uint64_t& unmatched)
{
    size_t n = 0;
    while (n < max_pairs && !qa.empty() && !qb.empty()) {
        if (qa.front().ch != ch) { qa.pop_front(); continue; }
        if (qb.front().ch != ch) { qb.pop_front(); continue; }
        const XS& a = qa.front(); const XS& b = qb.front();
        if (xs_less(a, b)) { qa.pop_front(); ++unmatched; continue; }
        if (xs_less(b, a)) { qb.pop_front(); ++unmatched; continue; }
        out.push_back(a.v.real()); out.push_back(a.v.imag()); out.push_back(b.v.real()); out.push_back(b.v.imag());
        qa.pop_front(); qb.pop_front(); ++n;
    }
    return n;
}

// which (rid, g) an output frame gets: none (false) while the chain's epoch is invalid or before its gate frame 0
inline bool xs_key(long long ep_rid, long long ep_frame0, long long out_idx, long long& g) {
    if (ep_rid < 0 || out_idx < ep_frame0) return false;
    g = out_idx - ep_frame0; return true;
}

} // namespace v5
