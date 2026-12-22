#!/bin/bash
# Live view of the two USRP 10 GbE links (2026-12-22): carrier, speed, ping, and which address answers on which card.
# Expected: enp101s0 (link A) -> 192.168.40.2 (USRP SFP+ 1); enp180s0 (link B) -> 192.168.30.2 (USRP SFP+ 0). Ctrl-C to stop.
pair() {   # card  expected-address
    local i=$1 a=$2 st sp p
    st=$(cat /sys/class/net/$i/operstate 2>/dev/null); sp=$(cat /sys/class/net/$i/speed 2>/dev/null)
    if ping -c1 -W1 -I "$i" "$a" >/dev/null 2>&1; then p="answers"; else p="NO ANSWER"; fi
    printf "  %-9s carrier %-5s %6s Mb/s   %-13s %s\n" "$i" "$st" "${sp:-?}" "$a" "$p"
}
while true; do
    clear
    echo "USRP links  $(date +%H:%M:%S)   (want: both up, 10000 Mb/s, answers)"
    pair enp101s0 192.168.40.2
    pair enp180s0 192.168.30.2
    echo
    echo "last kernel link changes:"
    journalctl -k --since "-30 min" --no-pager 2>/dev/null | grep -E 'enp101s0|enp180s0' | grep -i 'link' | tail -4 | cut -c1-110
    sleep 2
done
