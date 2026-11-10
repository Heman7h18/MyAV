# sourced by run_core.sh: build() compiles one DUT variant into build/xsim.dir/<snap>
#   build v6 <snap> ["<pfb file set>"] [fft4 file] [top file]   -> v6 core (defaults: the v6 sources)
#   build v5 <snap>                                            -> unmodified v5 1:16 core + xfft IP (quality control)
IPLIBS="-L xbip_utils_v3_0_9 -L axi_utils_v2_0_5 -L c_reg_fd_v12_0_5 -L xbip_dsp48_wrapper_v3_0_4 -L xbip_pipe_v3_0_5 \
 -L xbip_dsp48_addsub_v3_0_5 -L xbip_addsub_v3_0_5 -L c_addsub_v12_0_12 -L c_mux_bit_v12_0_5 -L c_shift_ram_v12_0_12 \
 -L xbip_bram18k_v3_0_5 -L mult_gen_v12_0_14 -L cmpy_v6_0_16 -L floating_point_v7_0_15 -L xfft_v9_1_1"
COMMON=$(grep -v '^#' $F/scripts/files_theseus.txt | sed "s#^#$R/#; s#\$#.v#" | tr '\n' ' ')
P6=$MYAV/v6/rtl/pfb/src
PFB_V6="$P6/v6_pfb_2x.v $P6/v6_mem_ctrl_pfb.v $P6/v6_tap_rom_m4.v"
build() {  # kind snap [pfbset fft top]
  local K=$1 S=$2 PFB=${3:-$PFB_V6} FFT=${4:-$MYAV/v6/rtl/fft4/src/fft4.v} TOP=${5:-$F/src/v6_chan_top.v}
  ( cd $B && rm -rf xsim.dir/$S xsim.dir/w_$S &&
    if [ $K = v6 ]; then
      xvlog --relax -work w_$S $COMMON $PFB $FFT $TOP $F/tb/tb_v6_core.v $GLBL > xvlog_$S.log 2>&1 &&
      xelab --relax --debug off -L unisims_ver -L w_$S -s $S w_$S.tb_v6_core w_$S.glbl > xelab_$S.log 2>&1
    else
      xvhdl --relax -work w_$S $T/ip/xfft/sim/xfft.vhd > xvhdl_$S.log 2>&1 &&
      xvlog --relax -d V5_CORE -work w_$S -i $R $COMMON $R/pfb_2x_2048Mmax_16iw_16ow_32tps.v $R/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v \
            $R/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v $R/chan_activity_det.v $R/chan_pkt_gate.v $R/chan_top_2x_2048M_16iw_16ow_32tps.v \
            $F/tb/tb_v6_core.v $GLBL > xvlog_$S.log 2>&1 &&
      xelab --relax --debug off $IPLIBS -L w_$S -L unisims_ver -L unimacro_ver -L secureip -L xpm -s $S w_$S.tb_v6_core w_$S.glbl > xelab_$S.log 2>&1
    fi )
}
