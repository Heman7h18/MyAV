# 1:16 Channelizer -- Full Hardware Validation Procedure (2026-09-19)

Image to flash: fpga-uhd-3.15/usrp3/top/x300/build/usrp_x310_fpga_RFNOC_HG.bin
md5 02676405e710a8643fd531eded55ffb2   (archive: bitstream_archive/usrp_x310_1_16_gated_20260918.bin)
Fallback (old 2048 core): bitstream_archive/usrp_x310_fpga_RFNOC_HG_3CE_2048core_20260907.bin
md5 b0cf2b2656874cf664e75afed95b65aa

## GOLDEN RULES
1. FLASH THE .bin -- NEVER THE .bit (correction C9).
2. Everything USRP-side runs in conda env `rfnoc3` (UHD 3.15). GNU Radio decode
   runs in `sdr_env` (UHD 4.1 / GR 3.10). NEVER activate one on top of the other.
3. DO NOT pass --taps any more. The staging ROM is now 512 words / 9-bit addr;
   the old 65536-word file would wrap 128x and destroy the baked M=16 taps.
   The core self-loads correct taps from ROM at every reset.
4. Only ONE UHD process may touch the device at a time.
5. PROOF THE NEW CORE IS LIVE: RB_NUM_TAPS 65536->512 and RB_FFT_MAX 2048->16.

## PHASE 0 -- PHYSICAL
0.1  USRP powered on, front LED steady.
0.2  CAT6 from USRP SFP+ port 0 (1GbE) to laptop enp0s25.
0.3  RX antenna on RF-A "TX/RX" (or RX2 if that is what the .grc selects).
0.4  Laptop mains powered; suspend disabled.

## PHASE 1 -- PRE-FLIGHT
1.1  ethtool enp0s25 | grep -E "Speed|Link detected"      # MUST be 1000Mb/s, yes
1.2  ping -c3 192.168.10.2
1.3  pgrep -a -x rx_channelize ; pgrep -a -x python3      # must be empty
1.4  conda activate rfnoc3 ; uhd_find_devices             # serial 326CEFE
1.5  ./chan_regs   -> record BEFORE values (expect 65536 / 2048)

## PHASE 2 -- FLASH
2.1  conda activate rfnoc3
2.2  uhd_image_loader --args="type=x300,addr=192.168.10.2,fpga=HG" \
       --fpga-path=/home/avgarde/MyAV/fpga-uhd-3.15/usrp3/top/x300/build/usrp_x310_fpga_RFNOC_HG.bin
     Wait for "Finalizing image load... successful."  DO NOT INTERRUPT.
2.3  POWER CYCLE the USRP (off, 10 s, on). Required -- the X310 only loads the
     new image at power-up.
2.4  Wait ~60 s for the link to come back; re-check 1.1 and 1.2.

## PHASE 3 -- CONFIRM THE NEW CORE
3.1  uhd_usrp_probe --args "addr=192.168.10.2" | grep -E "FPGA Version|git hash"
     (git hash is NOT a discriminator -- it is the same in both images)
3.2  ./chan_regs
     PASS CRITERIA:  RB_NUM_TAPS = 512      (was 65536)
                     RB_FFT_MAX  = 16       (was 2048)
     RB_PKT_SIZE=352 and RB_FFT_SIZE=16 are expected; chan_regs' "expect
     255/128" assertions are stale and will read FAIL -- ignore those two.
3.3  If NUM_TAPS still reads 65536, the FPGA fell back to the previous image.
     Re-check you flashed the .bin, repeat 2.2.

## PHASE 4 -- LOOPBACK (no RF, host sets the rate, overflow impossible)
4.1  ./stage3_loopback                 # feeds sig_ch6_tb.bin host->core->host
4.2  python3 validate_stage3.py        # structural: round-robin, ratio ~2.0
4.3  python3 optimization_scripts/backpressure_fix/anz.py chan_results_*.bin
     PASS: ch5/10/12 = +31.2500 kHz, ch3 = -41.5039, ch2 = +41.2598 (bin-exact)

## PHASE 5 -- LIVE RF
5.1  conda activate rfnoc3
5.2  ./rx_channelize --freq 446.10625e6 --gain 30 --rate 200e3 --secs 30 \
       --out rx_live.bin --zmq tcp://127.0.0.1:5555
     NOTE: NO --taps, NO --mask.  rate 200e3 => 12.5 kHz channels => the 16
     PMR446 channels map 1:1 onto the 16 channelizer channels.
5.3  Watch for: 0 overflows, 0 timeouts, ~400 k records/s.
5.4  Key a PMR446 walkie and step channels 1..16; energy must walk
     ch8 -> ch9 -> ... one channel per 12.5 kHz step.

## PHASE 6 -- DMR VOICE DECODE (the real end-to-end proof)
6.1  Terminal A: conda activate rfnoc3 ; ./rx_channelize ... --secs 0 --zmq ...
6.2  Terminal B: conda activate sdr_env ; gnuradio-companion chan16_voice_decoder_dsd.grc
6.3  Select the channel carrying the walkie; audio should be intelligible.
     First ~60 ms of each transmission is discarded BY DESIGN (dmr_voice.c:258).

## PHASE 7 -- NEW: BACKPRESSURE ROBUSTNESS
7.1  Read RB_OVERFLOW (addr 141) after a long run -- MUST be 0.
     A 1 means the gated output FIFO overflowed, i.e. the host could not keep up.
     This is the new sticky flag added with the gated wrapper.

## ROLLBACK
R.1  uhd_image_loader --args="type=x300,addr=192.168.10.2,fpga=HG" \
       --fpga-path=/home/avgarde/MyAV/bitstream_archive/usrp_x310_fpga_RFNOC_HG_3CE_2048core_20260907.bin
R.2  Power cycle. Confirm RB_NUM_TAPS reads 65536 again.
