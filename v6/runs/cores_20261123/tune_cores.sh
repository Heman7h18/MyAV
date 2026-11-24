#!/bin/bash
# Root part of the multi-core test (rev 2). HemP runs it: sudo bash tune_cores.sh <mode>
#   rps <hexmask> : RPS mask on every enp101s0 RX queue (e.g. 1ff = CPUs 0-8, away from the host-thread cores 9-15;
#                   0 = off: protocol work stays on the queue's IRQ CPU). NIC IRQs are NOT moved (queue q stays on CPU q+1).
#   rpsmap        : per-queue RPS: queue q -> CPU q+17 = the hyperthread sibling of its IRQ CPU q+1 (never a lane core
#                   10-15 / 26-31, never CPU 0 / 16). Candidate (b) of PERMFIX_PROPOSAL.md R1; 'rps 0' = candidate (a).
#   cstate <cpus> : C1E + C6 disabled on those CPUs only (e.g. 9,11,13,15), all others untouched (turbo headroom kept).
#   restore       : puts back what the first rps/cstate call of THIS boot saved. After a reboot it refuses: the reboot
#                   itself already restored the boot defaults (and tune_pc.sh must be re-run anyway).
#   show          : current state.
set -u
D=$(cd "$(dirname "$0")" && pwd); S=$D/tune_cores.saved; IF=enp101s0; BOOT=$(cat /proc/sys/kernel/random/boot_id)
[ $(id -u) = 0 ] || { echo "run with sudo"; exit 1; }
show() {
    echo "IRQ CPU (effective):"; for i in $(grep -E " $IF\$" /proc/interrupts | cut -d: -f1 | tr -d ' '); do echo -n " $i:$(cat /proc/irq/$i/effective_affinity_list)"; done; echo
    echo "RPS:"; for q in /sys/class/net/$IF/queues/rx-*; do echo -n " $(basename $q):$(cat $q/rps_cpus)"; done; echo
    echo "C1E/C6 disabled on CPUs: $(for c in /sys/devices/system/cpu/cpu[0-9]*; do for s in $c/cpuidle/state*; do n=$(cat $s/name); [ "$n" = C6 ] && [ "$(cat $s/disable)" = 1 ] && echo -n "${c##*cpu} "; done; done)"
}
save() {
    if [ -e $S ]; then
        [ "$(head -1 $S)" = "boot $BOOT" ] && return 0
        mv $S $S.old_boot_$(date +%Y%m%d_%H%M%S)          # from an earlier boot: worthless, keep it only for the record
    fi
    { echo "boot $BOOT"
      for q in /sys/class/net/$IF/queues/rx-*; do echo "rps $q $(cat $q/rps_cpus)"; done
      for s in /sys/devices/system/cpu/cpu*/cpuidle/state*; do echo "cst $s $(cat $s/disable)"; done; } > $S.tmp && mv $S.tmp $S
}
fail=0; put() { echo "$1" > "$2" || { echo "FAILED: $1 -> $2"; fail=1; }; }
case ${1:-show} in
  rps)
    [[ ${2:-} =~ ^[0-9a-fA-F]+$ ]] || { echo "usage: rps <hexmask>"; exit 1; }
    save; echo "== before"; show
    for q in /sys/class/net/$IF/queues/rx-*; do put $2 $q/rps_cpus; done
    echo "== after"; show ;;
  rpsmap)
    save; echo "== before"; show
    for q in /sys/class/net/$IF/queues/rx-*; do n=${q##*rx-}; put $(printf '%08x' $((1 << (n + 17)))) $q/rps_cpus; done
    echo "== after"; show ;;
  cstate)
    [[ ${2:-} =~ ^[0-9]+(,[0-9]+)*$ ]] || { echo "usage: cstate <cpu,cpu,...>"; exit 1; }
    save; echo "== before"; show
    for c in ${2//,/ }; do for s in /sys/devices/system/cpu/cpu$c/cpuidle/state*; do n=$(cat $s/name); [ "$n" = C1E -o "$n" = C6 ] && put 1 $s/disable; done; done
    echo "== after"; show ;;
  restore)
    [ -e $S ] || { echo "nothing saved"; exit 1; }
    [ "$(head -1 $S)" = "boot $BOOT" ] || { echo "saved state is from an earlier boot: not restoring (a reboot already reset everything)"; exit 1; }
    tail -n +2 $S | while read k p v; do case $k in rps) put $v $p/rps_cpus ;; cst) put $v $p/disable ;; esac; done
    mv $S $S.restored_$(date +%Y%m%d_%H%M%S); echo "== restored"; show ;;
  *) show ;;
esac
[ $fail = 0 ] || { echo "*** at least one write failed"; exit 1; }
