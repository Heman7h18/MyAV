// rx_channelize_multi -- stream through SEVERAL 1:16 channelizer instances at once.
//
//   Radio_k -> DDC_0 chain k -> pfbchannelizer_<inst_k> -> host -> ZMQ (base+k)
//
// The 1:16 gated core is SELF-CONFIGURING: taps self-load from ROM at reset,
// the channel mask defaults to 0xFFFF, M=16 and packet size are hardwired.
// So there is NO tap load and NO mask load here -- and passing the old
// 65536-word tap file would CORRUPT the 512-word ROM.  Do not add it back.
//
// Build (rfnoc3 / UHD 3.15):
//   g++ -std=c++14 rx_channelize_multi.cpp -o rx_channelize_multi \
//     -I$CONDA_PREFIX/include -L$CONDA_PREFIX/lib -luhd -lzmq -lpthread \
//     -Wl,-rpath,$CONDA_PREFIX/lib
#include <uhd/device3.hpp>
#include <uhd/rfnoc/block_ctrl_base.hpp>
#include <uhd/rfnoc/radio_ctrl.hpp>
#include <uhd/rfnoc/ddc_block_ctrl.hpp>
#include <uhd/rfnoc/graph.hpp>
#include <uhd/stream.hpp>
#include <zmq.h>
#include <atomic>
#include <cmath>
#include <chrono>
#include <complex>
#include <cstdio>
#include <string>
#include <thread>
#include <vector>

static const double MASTER_CLOCK = 200e6;
static const uint32_t RB_NUM_TAPS = 128, RB_FFT_MAX = 137, RB_OVERFLOW = 141;

struct Stat { size_t samps=0, ovf=0, tmo=0, zsent=0, zdrop=0; };

// v3 image: FOUR dedicated DDC blocks, one per antenna, each stock 2-chain
// but only chain 0 used.  A noc_shell presents ONE crossbar port regardless
// of NUM_CHAINS (noc_shell.v:33-35), so sharing a block between antennas
// puts 2 x 800 MB/s into a 1,500 MB/s port.  One block per antenna fixes it.
struct AntMap { const char* radio; size_t rport; const char* ddc;
                const char* dboard; const char* frontend; };
static const AntMap ANT[4] = {
    { "0/Radio_0", 0, "0/DDC_0", "A", "0" },   // antenna 0
    { "0/Radio_0", 1, "0/DDC_1", "A", "1" },   // antenna 1 -- needs a 2-channel dboard
    { "0/Radio_1", 0, "0/DDC_2", "B", "0" },   // antenna 2
    { "0/Radio_1", 1, "0/DDC_3", "B", "1" },   // antenna 3 -- needs a 2-channel dboard
};
static const int NANT = 4, NINST = 4;

// Reject a bad command line BEFORE opening the device, and say why.
// Three real crashes motivated this:
//   --ant 1,3          -> LookupError deep inside set_rx_antenna
//   --inst 1,2,3,4 with 2 ants -> "Radio_1 output port 0 is already connected"
//                                 (a silent fallback reused an antenna)
//   --inst 3,4         -> LookupError after a ZMQ socket was already bound
static bool check_list(const std::vector<int>& v, int lo, int hi,
                       const char* plural, const char* singular, const char* flag)
{
    if (v.empty()) { std::printf("  %s: no %s given\n", flag, plural); return false; }
    for (size_t i = 0; i < v.size(); ++i) {
        if (v[i] < lo || v[i] > hi) {
            std::printf("  %s %d is out of range -- valid %s are %d..%d\n",
                        flag, v[i], plural, lo, hi);
            return false;
        }
        for (size_t j = i+1; j < v.size(); ++j)
            if (v[i] == v[j]) {
                std::printf("  %s lists %d twice -- each %s may be used once\n",
                            flag, v[i], singular);
                return false;
            }
    }
    return true;
}

int main(int argc, char** argv)
{
    std::vector<int> insts{0,1};
    std::vector<int> ants {0,2};   // 2942 has RF only on Radio_0:0 and Radio_1:0
    double freq=446.10625e6, rate=200e3, gain=30.0, secs=30.0;
    int zbase=5555;
    std::string devargs;          // e.g. num_recv_frames=1024
    std::string sargs;            // STREAM args -- where the FC window is sized
    bool bypass=false;            // stream DDC_0 chain k straight to the host
    for (int i=1;i<argc;++i){ std::string a=argv[i];
        auto nx=[&]{ return std::string(argv[++i]); };
        if      (a=="--inst"){ insts.clear(); std::string s=nx(),c; for(char ch:s){ if(ch==','){insts.push_back(std::stoi(c));c.clear();} else c+=ch;} if(!c.empty())insts.push_back(std::stoi(c)); }
        else if (a=="--ant"){ ants.clear(); std::string t=nx(),c; for(char ch:t){ if(ch==','){ants.push_back(std::stoi(c));c.clear();} else c+=ch;} if(!c.empty())ants.push_back(std::stoi(c)); }
        else if (a=="--freq") freq=std::stod(nx());
        else if (a=="--rate") rate=std::stod(nx());
        else if (a=="--gain") gain=std::stod(nx());
        else if (a=="--secs") secs=std::stod(nx());
        else if (a=="--zmq-base") zbase=std::stoi(nx());
        else if (a=="--devargs") devargs=nx();
        else if (a=="--sargs")   sargs=nx();
        else if (a=="--bypass")  bypass=true;
    }
    // ---------------- ARGUMENT VALIDATION (no hardware touched yet) -------
    if (!check_list(insts, 0, NINST-1, "channelizer instances", "channelizer instance", "--inst")) return 2;
    if (!check_list(ants,  0, NANT-1,  "antennas", "antenna", "--ant"))  return 2;
    if (ants.size() != insts.size()) {
        std::printf("  --ant lists %zu antenna(s) but --inst lists %zu instance(s).\n",
                    ants.size(), insts.size());
        std::printf("  They must match one-to-one: every stream needs its OWN antenna,\n"
                    "  its OWN DDC block and its OWN channelizer. Re-using an antenna\n"
                    "  fails at graph->connect with \"output port 0 is already connected\".\n");
        return 2;
    }

    const size_t N = insts.size();
    std::printf("\n=== rx_channelize_multi: %zu instance(s) ===\n", N);

    std::string addr = "type=x300,addr=192.168.10.2";
    if (!devargs.empty()) addr += "," + devargs;
    std::printf("  device args: %s\n", addr.c_str());
    auto dev = uhd::device3::make(uhd::device_addr_t(addr));
    // one DDC block controller per stream -- fetched inside the loop below

    // ---------------- HARDWARE VALIDATION --------------------------------
    // Ask the property tree which RX frontends are actually fitted. An SBX is
    // one RX per daughterboard, so antennas 1 and 3 do not exist on a 2942;
    // a 2-channel daughterboard (TwinRX class) makes all four real. Checking
    // the tree means this works on either board with no code change.
    {
        auto tree = dev->get_tree();
        bool bad = false;
        for (size_t k = 0; k < N; ++k) {
            const AntMap& m = ANT[ants[k]];
            const std::string fe = std::string("/mboards/0/dboards/") + m.dboard
                                 + "/rx_frontends/" + m.frontend;
            if (!tree->exists(fe)) {
                std::printf("  antenna %d does not exist on this board.\n", ants[k]);
                std::printf("    it would be %s:%zu = daughterboard %s, RX frontend %s,\n",
                            m.radio, m.rport, m.dboard, m.frontend);
                std::printf("    but %s is not in the property tree.\n", fe.c_str());
                bad = true;
            }
        }
        if (bad) {
            std::printf("\n  RX frontends this board actually has:\n");
            for (int i = 0; i < NANT; ++i) {
                const AntMap& m = ANT[i];
                const std::string fe = std::string("/mboards/0/dboards/") + m.dboard
                                     + "/rx_frontends/" + m.frontend;
                std::printf("    --ant %d  %s:%zu  dboard %s fe %s   %s\n",
                            i, m.radio, m.rport, m.dboard, m.frontend,
                            tree->exists(fe) ? "PRESENT" : "absent");
            }
            std::printf("\n  An SBX v5 is ONE RX per daughterboard, so a 2942 fitted with\n"
                        "  two of them has antennas 0 and 2 only. Four antennas needs a\n"
                        "  2-channel daughterboard on each slot.\n\n");
            return 3;
        }
    }
    auto graph = dev->create_graph("rx_multi");

    std::vector<uhd::rx_streamer::sptr> rxs(N);
    std::vector<void*> zsock(N,nullptr);
    void* zctx = zmq_ctx_new();

    // ---- PASS 1: configure every chain and wire the ENTIRE graph. --------
    for (size_t k=0;k<N;++k) {
        const int a = ants[k];   // sizes were checked to match above
        const uhd::rfnoc::block_id_t RADIO(ANT[a].radio);
        const uhd::rfnoc::block_id_t DDCB (ANT[a].ddc);
        const size_t RPORT = ANT[a].rport;
        const uhd::rfnoc::block_id_t CHAN ("0/pfbchannelizer_"+std::to_string(insts[k]));
        auto ddc = dev->get_block_ctrl<uhd::rfnoc::ddc_block_ctrl>(DDCB);

        if (bypass) {
            std::printf("  [%zu] BYPASS -- %s:%zu -> %s ch0 -> host (no channelizer)\n",
                        k, RADIO.to_string().c_str(), RPORT, DDCB.to_string().c_str());
        } else {
        auto chan = dev->get_block_ctrl(CHAN);
        uint64_t taps=chan->user_reg_read64(RB_NUM_TAPS), fmax=chan->user_reg_read64(RB_FFT_MAX);
        std::printf("  [%zu] %s  NUM_TAPS=%llu FFT_MAX=%llu %s\n", k, CHAN.to_string().c_str(),
            (unsigned long long)taps,(unsigned long long)fmax,
            (taps==512&&fmax==16)?"OK (1:16 gated core)":"*** NOT the 1:16 core ***");
        }

        auto radio = dev->get_block_ctrl<uhd::rfnoc::radio_ctrl>(RADIO);
        radio->set_rate(MASTER_CLOCK);
        radio->set_rx_antenna("RX2", RPORT);
        double af=radio->set_rx_frequency(freq,RPORT), ag=radio->set_rx_gain(gain,RPORT);
        ddc->set_arg<double>("input_rate", MASTER_CLOCK, 0);   // chain 0 of ITS OWN block
        ddc->set_arg<double>("output_rate", rate, 0);
        ddc->set_arg<double>("freq", 0.0, 0);
        // Read the rate BACK.  Setting output_rate on chain k and never
        // verifying it is why "chain 1 silently stayed at 200 MS/s" could
        // never be ruled out.  decim must read 1000 for --rate 200e3.
        const double rb_in  = ddc->get_arg<double>("input_rate",  0);
        const double rb_out = ddc->get_arg<double>("output_rate", 0);
        std::printf("       ant%d  %s:%zu  LO %.6f MHz gain %.1f -> %s ch0 (DEDICATED port)\n"
                    "            ddc: in %.3f MS/s -> out %.6f MS/s  decim %.0f%s\n"
                    "            -> %s\n",
                    a, RADIO.to_string().c_str(), RPORT, af/1e6, ag, DDCB.to_string().c_str(),
                    rb_in/1e6, rb_out/1e6,
                    (rb_out>0.0) ? rb_in/rb_out : 0.0,
                    (std::fabs(rb_out-rate)>1.0) ? "   *** RATE DID NOT TAKE ***" : "",
                    CHAN.to_string().c_str());

        graph->connect(RADIO, RPORT, DDCB, 0);
        if (!bypass) graph->connect(DDCB, 0, CHAN, 0);

        std::string ep = "tcp://127.0.0.1:"+std::to_string(zbase+int(k));
        zsock[k]=zmq_socket(zctx, ZMQ_PUB);
        int hwm=32; zmq_setsockopt(zsock[k], ZMQ_SNDHWM, &hwm, sizeof(hwm));
        if (zmq_bind(zsock[k], ep.c_str())!=0) { std::printf("  zmq_bind FAILED %s\n", ep.c_str()); return 1; }
        std::printf("       zmq PUB %s\n", ep.c_str());
    }

    // ---- PASS 2: streamers LAST, only once the graph is complete. --------
    // get_rx_stream() calls set_rx_streamer(true) on the tail block, and
    // node_ctrl_base::set_rx_streamer() walks every upstream node
    // recursively.  Creating streamers inside the build loop means k=1's
    // walk re-enters an upstream radio that
    // k=0's already-live streamer depends on.  rx_channelize.cpp (proven,
    // 0 overflows over 45.5 M records) wires the whole graph first.
    for (size_t k=0;k<N;++k) {
        uhd::stream_args_t sa("sc16","sc16");
        const int a2 = ants[k];
        sa.args["block_id"]  = bypass ? std::string(ANT[a2].ddc)
                                      : "0/pfbchannelizer_"+std::to_string(insts[k]);
        sa.args["block_port"] = std::string("0");
        // TRANSPORT HINTS BELONG HERE, NOT IN THE DEVICE ADDRESS.  UHD 3.15
        // sizes the RX flow-control window from the transport's receive
        // buffer, and the hints that size it come from stream_args.args --
        // a different dictionary from the device_addr.  Passing them as
        // device args (as --devargs does) is invisible to that calculation.
        if (!sargs.empty()) {
            std::string kv, s = sargs + ",";
            for (char c : s) {
                if (c != ',') { kv += c; continue; }
                size_t e = kv.find('=');
                if (e != std::string::npos)
                    sa.args[kv.substr(0,e)] = kv.substr(e+1);
                kv.clear();
            }
        }
        if (k==0 && !sargs.empty()) {
            std::printf("  stream args:");
            for (const auto& key : sa.args.keys())
                if (key!="block_id" && key!="block_port")
                    std::printf(" %s=%s", key.c_str(), sa.args[key].c_str());
            std::printf("\n");
        }
        rxs[k]=dev->get_rx_stream(sa);
    }

    std::vector<Stat> st(N);
    std::atomic<bool> run{true};
    std::vector<std::thread> th;
    for (size_t k=0;k<N;++k) th.emplace_back([&,k]{
        uhd::stream_cmd_t cmd(uhd::stream_cmd_t::STREAM_MODE_START_CONTINUOUS);
        cmd.stream_now=true;
        try { rxs[k]->issue_stream_cmd(cmd); } catch(...){}
        std::vector<std::complex<int16_t>> buf(rxs[k]->get_max_num_samps()*8);
        std::vector<float> fbuf;
        uhd::rx_metadata_t md;
        while (run) {
            size_t n = rxs[k]->recv(&buf.front(), buf.size(), md, 1.0);
            if (md.error_code==uhd::rx_metadata_t::ERROR_CODE_OVERFLOW){ st[k].ovf++; st[k].samps+=n; continue; }
            if (md.error_code==uhd::rx_metadata_t::ERROR_CODE_TIMEOUT){ st[k].tmo++; continue; }
            if (!n) continue;
            st[k].samps+=n;
            size_t whole = (n/16)*16;                 // keep whole 16-ch frames
            if (whole && zsock[k]) {
                fbuf.resize(whole*2);
                for (size_t i=0;i<whole;++i){ fbuf[2*i]=buf[i].real()/32768.f; fbuf[2*i+1]=buf[i].imag()/32768.f; }
                if (zmq_send(zsock[k], fbuf.data(), fbuf.size()*sizeof(float), ZMQ_DONTWAIT)<0) st[k].zdrop++;
                else st[k].zsent++;
            }
        }
        uhd::stream_cmd_t stop(uhd::stream_cmd_t::STREAM_MODE_STOP_CONTINUOUS);
        try { rxs[k]->issue_stream_cmd(stop); } catch(...){}
    });

    const auto t0=std::chrono::steady_clock::now();
    std::vector<size_t> prev(N,0), prev_ovf(N,0);
    int tick=0;
    std::printf("\n  live rate -- expect %.0f rec/s per instance (%s)\n",
                bypass ? rate : 2.0*rate,
                bypass ? "DDC output rate, no channelizer"
                       : "2 x input rate, M/2 oversampled");
    while (secs<=0 || std::chrono::duration<double>(std::chrono::steady_clock::now()-t0).count()<secs) {
        std::this_thread::sleep_for(std::chrono::milliseconds(200));
        if (++tick % 5) continue;                       // report once per second
        std::printf("  t=%3ds ", tick/5);
        for (size_t k=0;k<N;++k) {
            std::printf("| inst%d %8zu rec/s  ovf %6zu ", insts[k],
                        st[k].samps-prev[k], st[k].ovf-prev_ovf[k]);
            prev[k]=st[k].samps; prev_ovf[k]=st[k].ovf;
        }
        std::printf("\n"); std::fflush(stdout);
    }
    run=false;
    for (auto& t:th) t.join();

    std::printf("\n=== SUMMARY ===\n");
    for (size_t k=0;k<N;++k) {
        auto chan=dev->get_block_ctrl(uhd::rfnoc::block_id_t("0/pfbchannelizer_"+std::to_string(insts[k])));
        uint64_t ovf_sticky=0;
        if (!bypass) try{ ovf_sticky=chan->user_reg_read64(RB_OVERFLOW);}catch(...){}
        std::printf("  inst %d: %zu records, %zu overflow, %zu timeout, zmq %zu sent / %zu dropped,"
                    " RB_OVERFLOW=%llu %s\n",
            insts[k], st[k].samps, st[k].ovf, st[k].tmo, st[k].zsent, st[k].zdrop,
            (unsigned long long)ovf_sticky, ovf_sticky?"*** FIFO OVERFLOWED ***":"");
    }
    for (size_t k=0;k<N;++k) if (zsock[k]) zmq_close(zsock[k]);
    zmq_ctx_destroy(zctx);
    return 0;
}
