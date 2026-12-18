=== USRP 2945 Dual 10GbE v6 PFB Channelizer Deployment Package ===
Date: 2026-11-26

Contents:
1. bitstream/
   - usrp_x310_4x4_v6_xg_20261114.bin: v6 XG FPGA bitstream (4x4 PFB Quad Channelizer)
     Flash with: uhd_image_loader --args "type=x300,addr=192.168.40.2" --fpga-path usrp_x310_4x4_v6_xg_20261114.bin

2. host/
   - rx_channelize_v6: precompiled C++ streaming engine (with auto CPU placement, 51 MS/s, 72+72 MS/s)
   - rx_channelize_v6.cpp, v6_sys.hpp, v6_plan.hpp, v6_taps.hpp, v6_packet.hpp, v6_stream.hpp
   - test_v6_host.cpp: 136 unit tests
   Run host:
     ./rx_channelize_v6 --lanes 0,1,2,3 --addr 192.168.40.2 --addr2 192.168.30.2 --bw 72e6 --oversubscribe

3. gui/
   - quad_v6_operator.py: 4-Lane PyQt5 operator GUI
   - quad_v6_operator_src.py, quad_v6_operator_v6link.py: embedded runtime blocks
   - quad_v6_operator.grc: flowgraph source
   Run GUI:
     taskset -c 0,16 python3 quad_v6_operator.py --lanes 0,1,2,3 --bw-msps 72
