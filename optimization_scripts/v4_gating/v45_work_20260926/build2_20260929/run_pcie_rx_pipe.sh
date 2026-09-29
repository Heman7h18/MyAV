#!/usr/bin/env bash
# Exception E5 simulation (2026-09-29, revised after the fresh-context review). Local only.
# Compiles the stock Ettus sources with EITHER fifo_short_2clk model:
#   beh = IP behavioural model (sim/fifo_short_2clk.v -> fifo_generator_v13_2_3; its own note says it
#         does not model the clock-crossing synchronisation delays)
#   net = post-synthesis netlist of the same IP (fifo_short_2clk_sim_netlist.v, unisim primitives,
#         real synchronisers = hardware-accurate full/empty timing)
# and runs 3 seeds / 3 ioport2 clock ratios on each, then three negative controls (mutated
# axi_fifo_flop2, one fault each) that MUST be caught. Exit code 0 only if every verdict is as required.
# Evidence is copied to v45_work_20260926/results/e5_pcie_rx_pipe_20260929/ (tracked in git).
set -e
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
H=$(cd "$(dirname "$0")" && pwd)
U=/home/avgarde/MyAV/fpga-uhd-3.15/usrp3
IPD=$U/top/x300/build-ip/xc7k410tffg900-2/fifo_short_2clk
B=/home/avgarde/MyAV/v45_simbuild/pcie_rx_pipe
R=$H/../results/e5_pcie_rx_pipe_20260929
rm -rf $B; mkdir -p $B $R
COMMON="$U/lib/packet_proc/cvita_chunker.v $U/lib/io_port2/data_swapper_64.v $U/lib/io_port2/pcie_lossy_samp_gate.v
        $U/lib/fifo/axi_fifo_2clk.v $U/lib/control/synchronizer.v $U/lib/control/synchronizer_impl.v
        $XILINX_VIVADO/data/verilog/src/glbl.v"
FLOP=$U/lib/fifo/axi_fifo_flop2.v
LIBS="-L fifo_generator_v13_2_3 -L unisims_ver -L unimacro_ver -L secureip"
md5sum $COMMON $FLOP $IPD/sim/fifo_short_2clk.v $IPD/fifo_short_2clk_sim_netlist.v $H/tb_pcie_rx_pipe.v \
       $H/gen_pcie_rx_pipe.py $H/chk_pcie_rx_pipe.py > $B/SOURCES_MD5.txt
# ---- negative-control sources: exactly one fault each
mkdir -p $B/mut
python3 - $FLOP $B/mut <<'EOF'
import sys
src = open(sys.argv[1]).read(); out = sys.argv[2]
M = {
 "lose":    ("assign i_tready = ~i_tvalid_temp;", "assign i_tready = 1'b1;  // MUTATION lose: accepts while full"),
 "dup":     ("      i_tvalid_temp   <= 1'b0;\n    end else begin",
             "      i_tvalid_temp   <= i_tvalid_temp ? 1'b0 : i_tvalid; i_tdata_temp <= i_tdata;  // MUTATION dup\n    end else begin"),
 "reorder": ("        o_tdata       <= i_tdata_temp;", "        o_tdata       <= i_tdata;  // MUTATION reorder: skips the held word"),
}
for k, (a, b) in M.items():
    assert src.count(a) == 1, k
    open(f"{out}/axi_fifo_flop2_{k}.v", "w").write(src.replace(a, b))
EOF
build() {  # name fifo_model flop_file
  mkdir -p $B/$1; cd $B/$1
  if [ $2 = beh ]; then IPF=$IPD/sim/fifo_short_2clk.v; else IPF=$IPD/fifo_short_2clk_sim_netlist.v; fi
  xvlog --relax -work xil_defaultlib $COMMON $IPF $3 > xvlog.out 2>&1
  xvlog --relax -sv -work xil_defaultlib $H/tb_pcie_rx_pipe.v > xvlog_tb.out 2>&1
  xelab --relax --debug off $LIBS -s snap xil_defaultlib.tb_pcie_rx_pipe xil_defaultlib.glbl > xelab.out 2>&1
  cd $B; }
build c_beh beh $FLOP; build c_net net $FLOP
for m in lose dup reorder; do build c_$m beh $B/mut/axi_fifo_flop2_$m.v; done
grep -il "^error\|ERROR:" $B/c_*/*.out && { echo "COMPILE ERROR"; exit 1; } || echo "compile OK"
go() {  # run_name compiled seed iop
  D=$B/$1; mkdir -p $D/xsim.dir; cp -r $B/$2/xsim.dir/snap $D/xsim.dir/
  python3 $H/gen_pcie_rx_pipe.py $D $3 > $D/gen.out
  ( cd $D && xsim snap -testplusarg DIR=$D -testplusarg IOP=$4 -testplusarg SEED=$3 -runall > xsim.out 2>&1 ) || echo "xsim exit $? in $1" > $D/xsim_exit.txt; }
for m in beh net; do
  go ${m}_s1_iop8.0 c_$m 1 8.0 & go ${m}_s2_iop3.1 c_$m 2 3.1 & go ${m}_s3_iop5.2 c_$m 3 5.2 &
done
wait
for m in lose dup reorder; do go neg_${m}_s1_iop8.0 c_$m 1 8.0 & done
wait
rc=0
for r in beh_s1_iop8.0 beh_s2_iop3.1 beh_s3_iop5.2 net_s1_iop8.0 net_s2_iop3.1 net_s3_iop5.2; do
  python3 $H/chk_pcie_rx_pipe.py $B/$r $B/$r/stim.json > $B/$r/verdict.txt 2>&1 || rc=1
done
for m in lose dup reorder; do
  python3 $H/chk_pcie_rx_pipe.py $B/neg_${m}_s1_iop8.0 $B/neg_${m}_s1_iop8.0/stim.json --expect-fail > $B/neg_${m}_s1_iop8.0/verdict.txt 2>&1 || rc=1
done
# ---- evidence into the tracked results folder
rm -rf $R/*; cp $B/SOURCES_MD5.txt $R/; cp -r $B/mut $R/mutations
for d in $B/beh_* $B/net_* $B/neg_*; do n=$(basename $d); mkdir -p $R/$n; cp $d/verdict.txt $d/ev.txt $d/gen.out $R/$n/; grep -h "TB_PCIE\|Behavioral models" $d/xsim.out > $R/$n/xsim_key_lines.txt || true; [ -f $d/xsim_exit.txt ] && cp $d/xsim_exit.txt $R/$n/; done
grep -h "== \|VERDICT\|NEGATIVE CONTROL\|FAIL" $B/*/verdict.txt | tee $R/SUMMARY.txt
echo "overall exit code $rc (0 = every run as required)" | tee -a $R/SUMMARY.txt
exit $rc
