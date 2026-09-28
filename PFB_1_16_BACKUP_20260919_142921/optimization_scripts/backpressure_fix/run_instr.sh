#!/bin/bash
cd /home/avgarde/MyAV
SCR=/tmp/claude-1000/-home-avgarde-MyAV/56dcc636-5da4-48c2-86bf-82d3094d087b/scratchpad
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh 2>/dev/null
for tag in instrlean instrthr; do
  rm -f /home/avgarde/MyAV/stg_*.bin
  echo "### running $tag ###"
  vivado -mode batch -notrace -source $SCR/sim_$tag.tcl -log $SCR/sim_$tag.log -journal $SCR/sim_$tag.jou > $SCR/sim_$tag.console 2>&1
  echo "$tag exit=$?"
  for s in buf pfb circ fft exp down fin; do
    if [ -f /home/avgarde/MyAV/stg_$s.bin ]; then
      cp /home/avgarde/MyAV/stg_$s.bin $SCR/${tag}_$s.bin
      echo "  $s: $(stat -c%s $SCR/${tag}_$s.bin) bytes"
    else echo "  $s: MISSING"; fi
  done
  grep -icE "^ERROR" $SCR/sim_$tag.console | sed 's/^/  errors: /'
done
echo "### instrumented runs complete ###"
