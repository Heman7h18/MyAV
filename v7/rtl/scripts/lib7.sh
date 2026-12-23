# sourced: paths, file lists, compile helper for the v7 benches
V=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd); Y=$(cd "$V/../.." && pwd); PY=$HOME/miniforge3/envs/sdr_env/bin/python
TH=$Y/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer; R=$TH/src/verilog; GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
IPLIBS="-L xbip_utils_v3_0_9 -L axi_utils_v2_0_5 -L c_reg_fd_v12_0_5 -L xbip_dsp48_wrapper_v3_0_4 -L xbip_pipe_v3_0_5 -L xbip_dsp48_addsub_v3_0_5 \
 -L xbip_addsub_v3_0_5 -L c_addsub_v12_0_12 -L c_mux_bit_v12_0_5 -L c_shift_ram_v12_0_12 -L xbip_bram18k_v3_0_5 -L mult_gen_v12_0_14 -L cmpy_v6_0_16 \
 -L floating_point_v7_0_15 -L xfft_v9_1_1"
THEO=$(grep -v '^#' $Y/v6/rtl/core/scripts/files_theseus.txt | sed "s#^#$R/#; s#\$#.v#" | tr '\n' ' ')      # unchanged theseus modules
# FASTDSP=1 (default in the benches; 0 = the Xilinx primitives): tb/dsp48_pfb_fast.v instead of the three DSP48E1 wrappers of the PFB
[ "${FASTDSP:-1}" = 1 ] && THEO="$(echo $THEO | tr ' ' '\n' | grep -v 'dsp48_pfb_' | tr '\n' ' ') $V/tb/dsp48_pfb_fast.v"
CORE7="$V/src/v7_pfb_2x.v $V/src/v7_mem_ctrl_pfb.v $V/src/v7_tap_rom_m16.v $V/src/v7_chan_top.v $V/src/v7_chan_pkt_gate.v \
 $Y/v6/rtl/gate/src/v6_chan_activity_det.v $Y/v6/rtl/v61/src/v6_dbfs_code.v"
XFFT=$TH/ip/xfft/sim/xfft.vhd
note() { echo "$*" | tee -a $ALL; }; ok() { pass=$((pass+1)); note "PASS  $*"; }; bad() { fail=$((fail+1)); note "FAIL  $*"; }
# comp7 <build dir> <snapshot> <top> [xelab options --] files...
comp7() { local b=$1 s=$2 t=$3; shift 3; local o=""; while [ "$1" != "--" ]; do o="$o $1"; shift; done; shift
  # FASTFFT=1: the behavioural stand-in tb/xfft_fast.v instead of the encrypted IP model
  ( cd $b && rm -rf xsim.dir/$s xsim.dir/w_$s && FF="" && if [ "${FASTFFT:-0}" = 1 ]; then FF=$V/tb/xfft_fast.v; else xvhdl --relax -work w_$s $XFFT > xvhdl_$s.log 2>&1; fi && xvlog --relax -work w_$s "$@" $FF $GLBL > xvlog_$s.log 2>&1 &&
    xelab --relax --debug off $o $IPLIBS -L w_$s -L unisims_ver -L unimacro_ver -L secureip -L xpm -s $s w_$s.$t w_$s.glbl > xelab_$s.log 2>&1 ) \
  || { bad "compile $s: $(grep -h ERROR $b/xvhdl_$s.log $b/xvlog_$s.log $b/xelab_$s.log 2>/dev/null | head -2)"; return 1; }; }
throttle() { while [ $(jobs -rp | wc -l) -ge ${1:-12} ]; do wait -n; done; }
finish() { note "PASS $pass  FAIL $fail"; [ $fail = 0 ] && note "ALL EXPECTATIONS MET" || note "EXPECTATIONS NOT MET"; echo "results: $RES"; }
