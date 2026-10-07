#!/bin/bash
# Is anything holding the USRP?  Compares only argv[0]'s basename, so it can
# never match the shell that runs it -- and it is immune to the 15-character
# /proc/<pid>/comm truncation that makes `pgrep -x uhd_image_loader` a silent
# false negative (16 chars -> comm is 'uhd_image_loade').
found=0
for c in /proc/[0-9]*/cmdline; do
  a0=$(tr '\0' '\n' < "$c" 2>/dev/null | head -1)
  case "${a0##*/}" in
    uhd_image_loader|rx_channelize|rx_channelize_multi|rx_channelize_multi_v3|\
    rx_channelize_multi_v4|rx_v45_capture|antsw_host|\
    chan_regs|chan_regs4|verify_2stream.py|soak_2stream.py)
      p=${c%/cmdline}; p=${p#/proc/}
      st=$(awk '/^State:/{print $2}' /proc/$p/status 2>/dev/null)
      extra=""
      [ "$st" = "T" ] && extra="   <-- STOPPED (Ctrl-Z). Still holds its ZMQ ports."
      echo "  BUSY  pid $p  ${a0##*/}  [state $st]$extra"
      found=1 ;;
  esac
done
# ZMQ ports are a separate resource: a stopped or orphaned publisher keeps
# them bound long after its UHD claim has expired, which is why a new run can
# open the device and then fail at zmq_bind.
# 5550-5559 data (v3 and v4), 5560 v4 control (REP), 5561 v4 metadata (PUB),
# 5570 antsw_host control (REP), 5571 antsw_host events (PUB).
ZRE=":(555[0-9]|556[01]|557[01])\b"
ZP=$(ss -tanp 2>/dev/null | grep -Eo "$ZRE" | sort -u | tr '\n' ' ')
if [ -n "$ZP" ]; then
    echo "  PORTS IN USE:$ZP"
    ss -tanp 2>/dev/null | grep -E "$ZRE" | sed 's/^/    /'
    found=1
fi
[ $found -eq 0 ] && echo "  device free -- nothing holding the USRP"
exit $found
