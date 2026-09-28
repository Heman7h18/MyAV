#!/bin/bash
cd /home/avgarde/MyAV
SCR=/tmp/claude-1000/-home-avgarde-MyAV/56dcc636-5da4-48c2-86bf-82d3094d087b/scratchpad
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh 2>/dev/null
for bp in 1 2 3 0 4; do
  tag=buf16_bp$bp
  sed -e "s/parameter BP_MODE   = 1/parameter BP_MODE   = $bp/" \
      -e "s/parameter RUN_NS    = 600000/parameter RUN_NS    = 300000/" \
      -e "s#chan_results_stress.bin#chan_results_${tag}.bin#" \
      -e "s/module tb_stress/module tb_stress_${tag}/" $SCR/tb_stress.v > $SCR/tb_${tag}.v
  sed -e "s#^set IP .*#set IP /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/ip/xfft/xfft.xci#" \
      -e "s#/home/avgarde/MyAV/pfb_1_16_sim#/home/avgarde/MyAV/pfb_${tag}#" \
      -e "s#create_project -force pfb_1_16 #create_project -force pfb_${tag} #" \
      -e "s#\$V/chan_top_2x_2048M_16iw_16ow_32tps.v#$SCR/chan_core_inner.v#" \
      -e "s#^add_files -norecurse \$IP#add_files -norecurse [list $SCR/chan_out_buffer.v $SCR/chan_top_buffered.v]\nadd_files -norecurse \$IP#" \
      -e "s#\$V/chan_top_2x_2048M_16iw_16ow_32tps_tb.v#$SCR/tb_${tag}.v#" \
      -e "s#chan_top_2x_2048M_16iw_16ow_32tps_tb \[get_filesets#tb_stress_${tag} [get_filesets#" \
      -e 's/{1200us}/{400us}/' \
      optimization_scripts/sim_throttle.tcl > $SCR/sim_${tag}.tcl
  rm -f /home/avgarde/MyAV/chan_results_${tag}.bin
  echo "### $tag (16pt FFT + hysteresis buffer, BP_MODE=$bp) ###"
  vivado -mode batch -notrace -source $SCR/sim_${tag}.tcl -log $SCR/sim_${tag}.log -journal $SCR/sim_${tag}.jou > $SCR/sim_${tag}.console 2>&1
  grep -A7 "STRESS SUMMARY" $SCR/sim_${tag}.console | head -9
  grep -icE "^ERROR" $SCR/sim_${tag}.console | sed 's/^/  errors: /'
done
echo "### BUFFERED SWEEP COMPLETE ###"
