#!/bin/bash
cd /home/avgarde/MyAV
SCR=/tmp/claude-1000/-home-avgarde-MyAV/56dcc636-5da4-48c2-86bf-82d3094d087b/scratchpad
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh 2>/dev/null
run_one () {  # $1=tag $2=xci $3=BP_MODE
  tag=$1; xci=$2; bp=$3
  sed -e "s/parameter BP_MODE   = 1/parameter BP_MODE   = $bp/" \
      -e "s/parameter RUN_NS    = 600000/parameter RUN_NS    = 300000/" \
      -e "s#chan_results_stress.bin#chan_results_${tag}.bin#" \
      -e "s/module tb_stress/module tb_stress_${tag}/" $SCR/tb_stress.v > $SCR/tb_${tag}.v
  sed -e "s#^set IP .*#set IP $xci#" \
      -e "s#/home/avgarde/MyAV/pfb_1_16_sim#/home/avgarde/MyAV/pfb_sw_${tag}#" \
      -e "s#create_project -force pfb_1_16 #create_project -force pfb_sw_${tag} #" \
      -e "s#\$V/chan_top_2x_2048M_16iw_16ow_32tps_tb.v#$SCR/tb_${tag}.v#" \
      -e "s#chan_top_2x_2048M_16iw_16ow_32tps_tb \[get_filesets#tb_stress_${tag} [get_filesets#" \
      -e 's/{1200us}/{400us}/' \
      optimization_scripts/sim_throttle.tcl > $SCR/sim_${tag}.tcl
  rm -f /home/avgarde/MyAV/chan_results_${tag}.bin
  echo "### $tag (BP_MODE=$bp) ###"
  vivado -mode batch -notrace -source $SCR/sim_${tag}.tcl -log $SCR/sim_${tag}.log -journal $SCR/sim_${tag}.jou > $SCR/sim_${tag}.console 2>&1
  grep -A7 "STRESS SUMMARY" $SCR/sim_${tag}.console | head -9
  echo "  file: $(stat -c%s /home/avgarde/MyAV/chan_results_${tag}.bin 2>/dev/null || echo 0) bytes"
}
run_one ctl16bad /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/ip/xfft/xfft.xci 1
for m in 0 1 2 3 4; do run_one fix64_bp$m /tmp/claude-1000/-home-avgarde-MyAV/56dcc636-5da4-48c2-86bf-82d3094d087b/scratchpad/xfft64/mk64.srcs/sources_1/ip/xfft/xfft.xci $m; done
echo "### SWEEP COMPLETE ###"
